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
from app.store import prepare
from app.analytics import Analytics
from app.questions import answer, EXAMPLES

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
            if url.path=='/api/meta':return self.send(200,{**a.metadata(),'examples':EXAMPLES})
            if url.path.startswith('/api/'):
                f=a.filters(params)
                if url.path=='/api/overview':result=a.overview(f)
                elif url.path=='/api/service':result=a.service(f,params.get('dimension','region'),params.get('metric','case_fill'),1000)
                elif url.path=='/api/returns':result=a.returns(f)
                elif url.path=='/api/cold':result=a.cold(f)
                elif url.path=='/api/evidence':result=a.evidence(f,params.get('dimension',''),params.get('id',''))
                elif url.path=='/api/discontinued':result=a.discontinued(f)
                elif url.path=='/api/why':result=a.why(f)
                else:return self.send(404,{'error':'Unknown API endpoint.'})
                return self.send(200,result)
            files={'/':'index.html','/app.js':'app.js','/style.css':'style.css','/favicon.svg':'favicon.svg'}
            if url.path not in files:return self.send(404,{'error':'Not found.'})
            file=ROOT/'app/static'/files[url.path]
            return self.send(200,file.read_bytes(),mimetypes.guess_type(str(file))[0] or 'application/octet-stream')
        except (ValueError,TypeError) as e:self.send(400,{'error':str(e)})
        except Exception:
            traceback.print_exc();self.send(500,{'error':'Analysis failed. Check the local server log for details.'})

    def do_POST(self):
        if self.path!='/api/ask':return self.send(404,{'error':'Unknown endpoint.'})
        # Reject cross-origin writes; the local app does not require credentials.
        origin=self.headers.get('Origin')
        if origin and urlsplit(origin).netloc != self.headers.get('Host'):
            return self.send(403,{'error':'Cross-origin requests are not accepted.'})
        try:
            length=int(self.headers.get('Content-Length','0'))
            if length<=0 or length>8192:raise ValueError('Request body must be 1–8192 bytes.')
            body=json.loads(self.rfile.read(length))
            if not isinstance(body,dict) or not isinstance(body.get('question'),str):raise ValueError('A question string is required.')
            f=self.server.analytics.filters(body.get('filters',{}))
            self.send(200,answer(self.server.analytics,body['question'],f))
        except (ValueError,TypeError) as e:self.send(400,{'error':str(e)})
        except Exception:
            traceback.print_exc();self.send(500,{'error':'Question analysis failed. Check the server log.'})


def main():
    parser=argparse.ArgumentParser(description='Kestrel local control tower. No external dependencies.')
    parser.add_argument('--db',required=True,type=Path,help='Path to supplied kestrel_ops.db (read-only)')
    parser.add_argument('--port',type=int,default=8787)
    parser.add_argument('--host',default='127.0.0.1',help='Loopback by default; not a production authenticated service')
    parser.add_argument('--cache-dir',type=Path,default=ROOT/'.cache')
    args=parser.parse_args()
    if not args.db.is_file():parser.error(f'Database not found: {args.db}. Supply the assignment database with --db.')
    try:
        print('Preparing read-only source and reporting cache…',flush=True)
        reporting=prepare(args.db,args.cache_dir)
        a=Analytics(reporting)
        server=ThreadingHTTPServer((args.host,args.port),Handler)
        server.analytics=a
        print(f'Kestrel is ready: http://{args.host}:{args.port} | Data through {a.meta["as_of"]}',flush=True)
        server.serve_forever()
    except KeyboardInterrupt:print('\nStopped.')
    except (OSError,ValueError,sqlite3.Error) as e:
        print(f'Cannot start: {e}',file=sys.stderr);sys.exit(1)


if __name__=='__main__':main()
