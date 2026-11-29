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
# Exact explanation values must reconcile with the endpoints used by cards.
from urllib.parse import urlencode
metrics={
 'case_fill':summary['case_fill'],'each_fill':summary['each_fill'],'otif':summary['otif'],
 'approved_credits':summary['approved_credits'],'credit_ratio':summary['credit_ratio'],
 'freight_per_case':f['summary']['cost_per_case'],'billed_freight':f['summary']['billed_inr'],
 'disputed_freight':f['summary']['disputed_inr'],'freight_invoices':f['summary']['invoice_count']}
for metric,expected in metrics.items():
 d=get('/api/metric-detail?'+urlencode({'metric':metric}))
 assert abs(d['value']-expected)<1e-7,(metric,d['value'],expected)
 assert d['formula'] and d['operands'] and d['source_tables']
 print('PASS calculation click',metric,flush=True)
for key in ('delay_mismatches','test_outlets','excluded_outlets','negative_returns','duplicate_gst_groups','header_mismatches','order_warehouse_region_mismatches','reported_delivery_without_record'):
 d=get('/api/metric-detail?'+urlencode({'metric':'quality','kind':key}))
 assert d['value']==meta[key]
 print('PASS source-quality click',key,flush=True)
# The chart keeps its original quarter-wide due cutoff when drilling into May.
trend=next(r for r in get('/api/overview')['trend'] if r['id']=='2026-05')
d=get('/api/metric-detail?metric=case_fill&dimension=month&id=2026-05')
assert abs(d['value']-trend['case_fill'])<1e-12
for listing_id in ('387','458','777'):
 with urlopen(args.url+'/sources/pricing/product/'+listing_id+'.html',timeout=10) as response:
  assert 'missing this product' in response.read().decode()
print('PASS chart cohort and three missing-detail fallbacks',flush=True)
