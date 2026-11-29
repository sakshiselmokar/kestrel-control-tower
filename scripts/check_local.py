"""Read-only checks of a running local server. Use --llm for a real provider call."""
import argparse
import json
from urllib.request import Request,urlopen
from urllib.parse import urlsplit

p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8787');p.add_argument('--llm',action='store_true');args=p.parse_args()
if urlsplit(args.url).hostname not in ('127.0.0.1','localhost'):p.error('Use a local Kestrel URL.')
def get(path):
    with urlopen(args.url+path,timeout=15) as r:return json.load(r)
def ask(question,mode='local',previous=None):
    req=Request(args.url+'/api/ask',data=json.dumps({'question':question,'filters':{},'mode':mode,'previous_plan':previous}).encode(),headers={'Content-Type':'application/json'})
    with urlopen(req,timeout=45) as r:return json.load(r)
meta=get('/api/meta');assert meta['as_of']=='2026-06-30'
summary=get('/api/overview')['summary']
assert 0<=summary['case_fill']<=1
f=get('/api/freight');assert f['available'];assert len(f['carriers'])==5
assert f['summary']['billed_inr']>0 and f['summary']['cost_per_case']>0
for city in ('Mumbai','Delhi%20NCR','Bengaluru','Chennai'):
    d=get('/api/pricing?city='+city);assert d['available'];assert len(d['comparisons'])==20
    assert d['summary']['matched_skus']>0
    print('PASS price view',city,flush=True)
for question in ('Freight cost per delivered case by warehouse last quarter','Compare our top twenty SKUs with observed retailer prices in Mumbai','Why did fill rate drop in the West last week?'):
    d=ask(question);assert d['supported'];assert not d['llm_called'];print('PASS local question',question,flush=True)
print('PASS dashboard, freight and four-city price endpoints',flush=True)
print('OpenRouter key configured:',meta['assistant']['configured'],flush=True)
if args.llm:
    if not meta['assistant']['configured']:raise SystemExit('OpenRouter key missing; live provider test not run.')
    d=ask('Show the five outlets with the lowest case fill rate in West for May 2026.','llm')
    assert d['llm_called'] and d['supported'] and len(d['analyses'][0]['rows'])==5
    assert d['analyses'][0]['filters']['region']==1 and d['analyses'][0]['filters']['from']=='2026-05-01'
    print('PASS live OpenRouter question',flush=True)
    follow=ask('And for South in the same month?','llm',d['plan'])
    assert follow['llm_called'] and follow['supported']
    assert follow['analyses'][0]['filters']['region']==2 and follow['analyses'][0]['filters']['from']=='2026-05-01'
    print('PASS live OpenRouter follow-up',flush=True)
