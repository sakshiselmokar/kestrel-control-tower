"""Resilient ingestion of the supplied mock API and permitted price-site snapshot."""
from collections import deque
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urljoin
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.robotparser import RobotFileParser
import json
import re
import threading
import time


def atomic_json(path, value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value),encoding='utf-8')
    temporary.replace(path)


def fetch_invoices(base_url, api_key, progress=lambda **kw:None, opener=urlopen, sleep=time.sleep):
    """Full cursor walk. Nothing is published until the walk terminates successfully."""
    if urlsplit(base_url).hostname not in ('127.0.0.1','localhost','::1'):
        raise ValueError('The assignment partner API must be a local service.')
    invoices={};cursor=None;seen=set();pages=0;retries=0
    while True:
        query='?limit=200'+('&cursor='+cursor if cursor else '')
        request=Request(base_url.rstrip('/')+'/v1/freight_invoices'+query,headers={'X-API-Key':api_key})
        for attempt in range(6):
            try:
                with opener(request,timeout=15) as response:
                    payload=json.load(response)
                break
            except HTTPError as err:
                if err.code not in (429,500,502,503,504) or attempt==5:
                    raise RuntimeError(f'Freight API returned HTTP {err.code}; refresh was not published.') from None
                try:delay=float(err.headers.get('Retry-After',2**attempt))
                except (ValueError,TypeError):delay=2**attempt
                retries+=1;sleep(min(max(delay,0),16))
            except (URLError,TimeoutError,OSError):
                if attempt==5:raise RuntimeError('Freight API could not be reached; refresh was not published.') from None
                retries+=1;sleep(min(2**attempt,8))
        if not isinstance(payload,dict) or not isinstance(payload.get('data'),list):
            raise ValueError('Unexpected freight page shape.')
        for inv in payload['data']:
            required={'invoice_id','warehouse_code','carrier_id','carrier_name','invoice_date','service_date','amount','status'}
            if not isinstance(inv,dict) or not required<=inv.keys() or inv.get('currency')!='INR':
                raise ValueError('Invalid freight invoice; previous snapshot preserved.')
            if isinstance(inv['amount'],bool) or not isinstance(inv['amount'],(int,float)) or inv['amount']<0:
                raise ValueError('Invalid freight amount.')
            clean={k:inv.get(k) for k in required|{'currency','route_code','created_at_utc','detention_charge','fuel_surcharge_pct'}}
            if clean['created_at_utc']:
                from .metrics import local_timestamp
                clean['created_at_ist']=local_timestamp(clean['created_at_utc'])
            if clean['invoice_id'] in invoices and invoices[clean['invoice_id']]!=clean:
                raise ValueError('Conflicting duplicate invoice ID.')
            invoices[clean['invoice_id']]=clean
        pages+=1;progress(pages=pages,records=len(invoices),retries=retries)
        nxt=payload.get('next_cursor')
        if nxt is None:break
        if not isinstance(nxt,str) or not re.fullmatch(r'cur_\d+',nxt) or nxt in seen or nxt==cursor:
            raise ValueError('Freight API repeated or invalid cursor; refresh aborted.')
        seen.add(nxt);cursor=nxt
        if pages>1000:raise ValueError('Freight cursor walk exceeded its page limit.')
    return {'records':list(invoices.values()),'pages':pages,'retries':retries,
            'refreshed_at':datetime.now(timezone.utc).isoformat(),'complete':True}


class Element:
    def __init__(self,tag='',attrs=()):self.tag=tag;self.attrs=dict(attrs);self.children=[]
    def text(self):return ' '.join(x if isinstance(x,str) else x.text() for x in self.children).strip()
    def find(self,predicate):
        result=[]
        for child in self.children:
            if isinstance(child,Element):
                if predicate(child):result.append(child)
                result.extend(child.find(predicate))
        return result


class Document(HTMLParser):
    def __init__(self,text):
        super().__init__(convert_charrefs=True);self.root=Element();self.stack=[self.root];self.feed(text)
    def handle_starttag(self,tag,attrs):
        el=Element(tag,attrs);self.stack[-1].children.append(el)
        if tag not in ('meta','link','img','br','hr','input','source'):self.stack.append(el)
    def handle_endtag(self,tag):
        for i in range(len(self.stack)-1,0,-1):
            if self.stack[i].tag==tag:self.stack=self.stack[:i];break
    def handle_data(self,data):
        if data.strip():self.stack[-1].children.append(data.strip())


def parse_listings(html,city,source_path):
    doc=Document(html);result=[]
    cards=doc.root.find(lambda x:'data-listing-id' in x.attrs)
    for card in cards:
        links=card.find(lambda x:x.tag=='a' and x.attrs.get('href','').startswith('/product/'))
        muted=card.find(lambda x:'muted' in x.attrs.get('class','').split())
        prices=card.find(lambda x:any(k in x.attrs.get('class','').split() for k in ('price','amt','sellingPrice','pricing-block')))
        if not links or not prices:continue
        node=prices[0]
        if 'data-price-paise' in node.attrs:
            amount=float(node.attrs['data-price-paise'])/100
        else:
            match=re.search(r'(\d[\d,]*(?:\.\d+)?)',node.text())
            if not match:continue
            amount=float(match.group(1).replace(',',''))
        snippets=[el.text() for el in muted]
        descriptive=next((s for s in snippets if '·' in s and not s.startswith('MRP')),'')
        pieces=[s.strip() for s in descriptive.split('·')]
        last=next((re.search(r'\d{4}-\d{2}-\d{2}',s).group(0) for s in snippets if 'Last seen:' in s and re.search(r'\d{4}-\d{2}-\d{2}',s)),None)
        stock=next((s for s in snippets if s.startswith('MRP')),'')
        result.append({'listing_id':card.attrs['data-listing-id'],'title':links[0].text(),
            'city':city,'retailer':pieces[0] if pieces else '', 'pack':pieces[1] if len(pieces)>1 else '',
            'category':pieces[2] if len(pieces)>2 else '', 'price':amount,'last_seen':last,
            'in_stock':'In stock' in stock,'path':links[0].attrs['href'],'page':source_path})
    links=[x.attrs['href'] for x in doc.root.find(lambda x:x.tag=='a' and 'href' in x.attrs)]
    return result,links


def crawl_snapshot(root,progress=lambda **kw:None):
    """Parse the supplied offline export; never contacts an external price website.

    Offline reads impose no HTTP load. robots disallows are still enforced. The
    export's PAGINATION.txt explicitly maps ?p=N to index_pN.html.
    """
    root=Path(root).resolve()
    policy=RobotFileParser();policy.parse((root/'robots.txt').read_text().splitlines())
    methodology=(root/'methodology.html').read_text()
    if 'Last seen' not in methodology:raise ValueError('Unrecognized price-source methodology.')
    queue=deque(line.strip() for line in (root/'sitemap.txt').read_text().splitlines() if line.strip().startswith('/city/'))
    seen=set();items={};missing=[];blocked=[];pages=0
    cities={'mumbai':'Mumbai','delhi':'Delhi NCR','bengaluru':'Bengaluru','chennai':'Chennai'}
    while queue:
        url=queue.popleft()
        if url in seen:continue
        seen.add(url)
        parts=urlsplit(url)
        if parts.netloc or not parts.path.startswith('/city/'):continue
        if not policy.can_fetch('KestrelAssessment',url):blocked.append(url);continue
        file=(root/parts.path.lstrip('/')).resolve()
        if not file.is_relative_to(root):raise ValueError('Price path escaped the supplied snapshot.')
        params=parse_qs(parts.query)
        if params.get('p'):
            note=file.parent/'PAGINATION.txt'
            page=params['p'][0]
            if not page.isdigit() or not note.exists() or 'index_p{N}.html' not in note.read_text():
                missing.append(url);continue
            if int(page)>1:file=file.with_name(f'index_p{int(page)}.html')
        if not file.is_file():missing.append(url);continue
        text=file.read_text()
        city=cities.get(parts.path.split('/')[2],parts.path.split('/')[2])
        records,links=parse_listings(text,city,url)
        if not records:missing.append(url)
        for item in records:items[item['listing_id']]=item
        for href in links:
            if href.startswith('/city/'):queue.append(href)
        pages+=1;progress(pages=pages,records=len(items))
        if pages>300:raise ValueError('Price crawler exceeded its page limit.')
    if not items:raise ValueError('No price listings found in supplied snapshot.')
    return {'records':list(items.values()),'pages':pages,'missing_pages':missing,'blocked_paths':blocked,
            'complete':not missing,'refreshed_at':datetime.now(timezone.utc).isoformat(),
            'source':'Provided BazaarPulse HTML snapshot','policy':'robots.txt enforced; documented offline pagination adapter'}


class ExternalData:
    def __init__(self,cache_dir,pack=None,partner_url='http://127.0.0.1:8088',api_key=''):
        self.cache=Path(cache_dir);self.pack=Path(pack).resolve() if pack else None
        self.partner_url=partner_url;self.api_key=api_key
        self.lock=threading.RLock();self.snapshots={};self.status={}
        for name in ('freight','prices'):
            file=self.cache/(name+'.json')
            if file.exists():
                try:self.snapshots[name]=json.loads(file.read_text())
                except (ValueError,OSError):pass
            self.status[name]={'state':'ready' if name in self.snapshots else 'not_loaded'}

    def metadata(self):
        with self.lock:
            return {name:{**self.status[name],'records':len(self.snapshots.get(name,{}).get('records',[])),
                'refreshed_at':self.snapshots.get(name,{}).get('refreshed_at'),
                'complete':self.snapshots.get(name,{}).get('complete',False)} for name in self.status}

    def get(self,name):
        with self.lock:return self.snapshots.get(name)

    def refresh(self,name):
        if name not in self.status:raise ValueError('Unknown source.')
        with self.lock:
            if self.status[name]['state']=='loading':return False
            self.status[name]={'state':'loading','pages':0,'records':0}
        def worker():
            def progress(**kwargs):
                with self.lock:self.status[name].update(kwargs)
            try:
                if name=='freight':snapshot=fetch_invoices(self.partner_url,self.api_key,progress)
                else:
                    if not self.pack:raise ValueError('Provide --pack to load the supplied price-site snapshot.')
                    snapshot=crawl_snapshot(self.pack/'bazaarpulse_site',progress)
                atomic_json(self.cache/(name+'.json'),snapshot)
                with self.lock:
                    self.snapshots[name]=snapshot;self.status[name]={'state':'ready','pages':snapshot['pages'],'retries':snapshot.get('retries',0)}
            except Exception as err:
                with self.lock:self.status[name]={'state':'error','error':str(err),'has_previous':name in self.snapshots}
        threading.Thread(target=worker,name=f'kestrel-{name}-refresh',daemon=True).start()
        return True
