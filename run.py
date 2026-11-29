#!/usr/bin/env python3
"""Account-free local application. Standard library only."""
import argparse
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import json
import mimetypes
import sqlite3
import sys
import traceback
import os
import subprocess
import time
from urllib.request import urlopen
from app.store import prepare
from app.analytics import Analytics
from app.questions import answer, EXAMPLES
from app.external import ExternalData
from app.commercial import freight_report,pricing_report
from app.assistant import Assistant
from app.explain import metric_detail
from app.source_pages import source_page

ROOT=Path(__file__).resolve().parent


class Handler(BaseHTTPRequestHandler):
    server_version='KestrelLocal/1.0'

    def send(self,status,body,ctype='application/json; charset=utf-8'):
        if not isinstance(body,bytes):body=json.dumps(body,allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'")
        self.end_headers();self.wfile.write(body)

    def do_GET(self):
        try:
            url=urlsplit(self.path)
            params={k:v[-1] for k,v in parse_qs(url.query).items()}
            a=self.server.analytics
            if url.path=='/api/health':return self.send(200,{'status':'ok','as_of':a.meta['as_of']})
            if url.path=='/api/meta':return self.send(200,{**a.metadata(),'examples':EXAMPLES+[
                'Freight cost per delivered case by warehouse last quarter',
                'Compare our top twenty SKUs with observed retailer prices in Mumbai'],
                'sources':self.server.external.metadata(),'assistant':self.server.assistant.status()})
            if url.path=='/api/sources':return self.send(200,{'sources':self.server.external.metadata(),'assistant':self.server.assistant.status()})
            if url.path.startswith('/api/'):
                f=a.filters(params)
                if url.path=='/api/overview':result=a.overview(f)
                elif url.path=='/api/service':result=a.service(f,params.get('dimension','region'),params.get('metric','case_fill'),1000)
                elif url.path=='/api/returns':result=a.returns(f)
                elif url.path=='/api/cold':result=a.cold(f)
                elif url.path=='/api/evidence':result=a.evidence(f,params.get('dimension',''),params.get('id',''))
                elif url.path=='/api/discontinued':result=a.discontinued(f)
                elif url.path=='/api/why':result=a.why(f)
                elif url.path=='/api/freight':result=freight_report(a,self.server.external,f)
                elif url.path=='/api/pricing':result=pricing_report(a,self.server.external,f,params.get('city','Mumbai'),params.get('max_age','14'),params.get('limit','20'))
                elif url.path=='/api/metric-detail':result=metric_detail(a,self.server.external,f,params)
                else:return self.send(404,{'error':'Unknown API endpoint.'})
                return self.send(200,result)
            if url.path.startswith('/sources/pricing/') and self.server.external.pack:
                relative=url.path[len('/sources/pricing/'):]
                root=(self.server.external.pack/'bazaarpulse_site').resolve()
                try:content=source_page(root,relative,url.query,self.server.external.get('prices')).encode()
                except ValueError as err:return self.send(404,{'error':str(err)})
                return self.send(200,content,'text/html; charset=utf-8')
            files={'/':'index.html','/app.js':'app.js','/style.css':'style.css','/favicon.svg':'favicon.svg'}
            if url.path not in files:return self.send(404,{'error':'Not found.'})
            file=ROOT/'app/static'/files[url.path]
            return self.send(200,file.read_bytes(),mimetypes.guess_type(str(file))[0] or 'application/octet-stream')
        except (ValueError,TypeError) as e:self.send(400,{'error':str(e)})
        except Exception:
            traceback.print_exc();self.send(500,{'error':'Analysis failed. Check the local server log for details.'})

    def do_POST(self):
        if self.path not in ('/api/ask','/api/refresh'):return self.send(404,{'error':'Unknown endpoint.'})
        # Reject cross-origin writes; the local app does not require credentials.
        origin=self.headers.get('Origin')
        if origin and urlsplit(origin).netloc != self.headers.get('Host'):
            return self.send(403,{'error':'Cross-origin requests are not accepted.'})
        try:
            length=int(self.headers.get('Content-Length','0'))
            if length<=0 or length>16384:raise ValueError('Request body must be 1–16384 bytes.')
            body=json.loads(self.rfile.read(length))
            if self.path=='/api/refresh':
                if not isinstance(body,dict):raise ValueError('Invalid refresh request.')
                started=self.server.external.refresh(body.get('source'))
                return self.send(202,{'started':started,'sources':self.server.external.metadata()})
            if not isinstance(body,dict) or not isinstance(body.get('question'),str):raise ValueError('A question string is required.')
            f=self.server.analytics.filters(body.get('filters',{}))
            self.send(200,self.server.assistant.ask(body['question'],f,body.get('mode','llm'),body.get('previous_plan')))
        except (ValueError,TypeError) as e:self.send(400,{'error':str(e)})
        except Exception:
            traceback.print_exc();self.send(500,{'error':'Question analysis failed. Check the server log.'})


def main():
    parser=argparse.ArgumentParser(description='Kestrel local control tower. No external dependencies.')
    parser.add_argument('--db',type=Path,help='Path to supplied kestrel_ops.db (read-only)')
    parser.add_argument('--pack',type=Path,help='Root of the supplied assignment pack; enables price snapshot and mock freight API')
    parser.add_argument('--partner-url',default='http://127.0.0.1:8088')
    parser.add_argument('--port',type=int,default=8787)
    parser.add_argument('--host',default='127.0.0.1',help='Loopback by default; not a production authenticated service')
    parser.add_argument('--cache-dir',type=Path,default=ROOT/'.cache')
    args=parser.parse_args()
    if not args.db and args.pack:args.db=args.pack/'data/kestrel_ops.db'
    if not args.db or not args.db.is_file():parser.error('Supply --pack /path/to/assignment-pack or --db /path/to/kestrel_ops.db.')
    if not args.pack:
        candidate=args.db.resolve().parent.parent
        if (candidate/'bazaarpulse_site').is_dir():args.pack=candidate
    child=None;log=None
    try:
        print('Preparing read-only source and reporting cache…',flush=True)
        reporting=prepare(args.db,args.cache_dir)
        a=Analytics(reporting)
        server=ThreadingHTTPServer((args.host,args.port),Handler)
        server.analytics=a
        # The supplied mock API key is assessment data, not a production secret.
        api_key=os.environ.get('PARTNER_API_KEY','')
        if args.pack and (args.pack/'partner_api/server.py').is_file():
            import ast
            tree=ast.parse((args.pack/'partner_api/server.py').read_text())
            if not api_key:
                api_key=next((ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='API_KEY' for t in n.targets)), '')
            try:
                with urlopen(args.partner_url+'/v1/health',timeout=2) as response:
                    if json.load(response).get('status')!='ok':raise OSError('Unexpected partner service')
            except Exception:
                if args.partner_url=='http://127.0.0.1:8088':
                    executable=ROOT/'.venv/bin/python'
                    python=str(executable) if executable.exists() else sys.executable
                    log=(args.cache_dir/'partner.log').open('a')
                    child=subprocess.Popen([python,'-m','uvicorn','server:app','--host','127.0.0.1','--port','8088','--log-level','warning'],cwd=args.pack/'partner_api',stdout=log,stderr=log)
        external=ExternalData(args.cache_dir,args.pack,args.partner_url,api_key)
        server.external=external
        server.assistant=Assistant(a,external,ROOT/'.env')
        if args.pack and not external.get('prices'):external.refresh('prices')
        if args.pack and not external.get('freight'):external.refresh('freight')
        print(f'Kestrel is ready: http://{args.host}:{args.port} | Data through {a.meta["as_of"]}',flush=True)
        server.serve_forever()
    except KeyboardInterrupt:print('\nStopped.')
    except (OSError,ValueError,sqlite3.Error) as e:
        print(f'Cannot start: {e}',file=sys.stderr);sys.exit(1)
    finally:
        if child:
            child.terminate()
            try:child.wait(timeout=5)
            except subprocess.TimeoutExpired:child.kill()
        if log:log.close()


if __name__=='__main__':main()
