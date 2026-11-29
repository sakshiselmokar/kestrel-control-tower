"""Independent source reconciliation, not a second call to the app's metric functions.

Decimal/Fraction references come directly from original operational rows. The
app is imported only as the system under audit. Optional mock-API generation is
used to verify ingested invoice records, not to supply dashboard data.
"""
import argparse
from functools import lru_cache
from collections import defaultdict,Counter
from contextlib import closing
from datetime import datetime,date,timedelta
from decimal import Decimal
from fractions import Fraction
from html import unescape
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sqlite3
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.analytics import Analytics
from app.store import prepare
from app.external import ExternalData
from app.commercial import freight_report,pricing_report

D=lambda x:Decimal(str(x))
F=lambda x:Fraction(str(x))

@lru_cache(maxsize=None)
def timestamp(x):
    if not x:return None
    for fmt in ('%Y-%m-%d %H:%M:%S','%d-%b-%Y %I:%M %p'):
        try:return datetime.strptime(x,fmt)
        except ValueError:pass
    raise ValueError('Unexpected source timestamp: '+x)


def clean_name(x):
    x=x.lower().replace('amritvalley','amrit valley').replace('sel.','select').replace('inst.','instant').replace('frzn','frozen')
    x=x.split('|')[0].replace('(new)','').replace('- family pack','')
    x=re.sub(r'pack of 1\b','',x)
    x=re.sub(r'\d+(?:\.\d+)?\s*(kg|kgs|g|gm|ml|ltr|l)\b','',x)
    return ' '.join(re.findall('[a-z]+',x))


def pack(v,u):
    if u.upper() in ('G','GM'):return ('mass',D(v))
    if u.upper()=='KG':return ('mass',D(v)*1000)
    if u.upper()=='ML':return ('volume',D(v))
    if u.upper() in ('L','LTR'):return ('volume',D(v)*1000)
    return None


def run(pack_path,cache_dir,out):
    db=pack_path/'data/kestrel_ops.db'
    checksum=hashlib.sha256(db.read_bytes()).hexdigest()
    c=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row
    def source(table,cols='*'):return [dict(r) for r in c.execute(f'SELECT {cols} FROM {table}')]
    outlets={r['outlet_id']:r for r in source('outlets','outlet_id,outlet_code,outlet_name,status,is_deleted,gst_number')}
    products={r['product_id']:r for r in source('products')}
    warehouses={r['warehouse_id']:r for r in source('warehouses','warehouse_id,warehouse_code,warehouse_name,region_id')}
    orders={r['order_id']:r for r in source('orders')}
    deliveries={r['order_id']:r for r in source('deliveries')}
    credits=source('returns_credit_notes');inventory=source('inventory_snapshots');history=source('product_price_history')
    quantities={k:{'oc':Fraction(0),'dc':Fraction(0),'oe':Fraction(0),'de':Fraction(0),'full':True,'valid':True,'chilled':False,'line_value':D(0),'value':D(0),'sku':defaultdict(Decimal)} for k in orders}
    for line in c.execute('SELECT * FROM order_lines'):
        d=quantities[line['order_id']];q=line['ordered_qty'];v=line['delivered_qty'];p=line['case_pack_at_order'];u=line['qty_uom']
        valid=u in ('CASE','EACH') and p and p>0 and q>0 and 0<=v<=q
        d['valid'] &= bool(valid);d['full'] &= v>=q;d['line_value']+=D(line['line_value_inr'])
        if valid:
            d['oc']+=F(q) if u=='CASE' else F(q)/p;d['dc']+=F(v) if u=='CASE' else F(v)/p
            d['oe']+=F(q)*p if u=='CASE' else F(q);d['de']+=F(v)*p if u=='CASE' else F(v)
        value=D(v)*D(line['unit_price_inr'])*(1-D(line['line_discount_pct'])/100)
        d['value']+=value;d['sku'][line['product_id']]+=value
        d['chilled'] |= products[line['product_id']]['is_chilled']==1
    def eligible(o):
        x=outlets[o['outlet_id']];name=x['outlet_name'].lower()
        return x['status']=='ACTIVE' and not x['is_deleted'] and not x['outlet_code'].upper().startswith('TST') and not any(t in name for t in ('test','migration','do not use')) and o['order_status']!='CANCELLED'
    def matches(o,f,warehouse_geography=False):
        return all(not f.get(k) or (warehouses[o['warehouse_id']]['region_id'] if k=='region' and warehouse_geography else o[k+'_id'] if k!='channel' else o['channel'])==f[k] for k in ('region','warehouse','channel','route','outlet'))
    a=Analytics(prepare(db,cache_dir));external=ExternalData(cache_dir,pack_path)
    if not external.get('freight') or not external.get('prices'):raise ValueError('First run the dashboard with --pack and wait for complete freight and price source snapshots.')
    checks=[]
    def check(label,expected,actual,tolerance=1e-7):
        if expected is None:ok=actual is None
        elif isinstance(expected,(int,float,Decimal,Fraction)):
            ok=actual is not None and abs(float(expected)-float(actual))<=tolerance
        else:ok=expected==actual
        checks.append({'check':label,'passed':ok,'expected':str(expected),'actual':actual})
    metadata=a.meta
    quality={
        'source_orders':len(orders),
        'source_lines':c.execute('SELECT COUNT(*) FROM order_lines').fetchone()[0],
        'test_outlets':sum(x['outlet_code'].upper().startswith('TST') or any(t in x['outlet_name'].lower() for t in ('test','migration','do not use')) for x in outlets.values()),
        'excluded_outlets':sum(x['status']!='ACTIVE' or bool(x['is_deleted']) or x['outlet_code'].upper().startswith('TST') or any(t in x['outlet_name'].lower() for t in ('test','migration','do not use')) for x in outlets.values()),
        'negative_returns':sum(r['return_qty']<0 for r in credits),
        'duplicate_gst_groups':sum(count>1 for key,count in Counter(x['gst_number'] for x in outlets.values() if x['gst_number']).items()),
        'delay_mismatches':sum(abs((timestamp(d['actual_arrival'])-timestamp(d['planned_arrival'])).total_seconds()/60-d['delay_minutes'])>1 for d in deliveries.values()),
        'header_mismatches':sum(abs(D(o['order_value_gross_inr'])-quantities[oid]['line_value'])>1 for oid,o in orders.items()),
        'order_warehouse_region_mismatches':sum(o['region_id']!=warehouses[o['warehouse_id']]['region_id'] for o in orders.values()),
        'reported_delivery_without_record':sum(oid not in deliveries and quantities[oid]['dc']>0 for oid in orders),
    }
    for key,value in quality.items():check('Full-source quality / '+key,value,metadata[key])
    scopes=[{'from':'2026-04-01','to':'2026-06-30'}, {'from':'2026-05-01','to':'2026-05-31'},
        {'from':'2026-06-01','to':'2026-06-30'},{'from':'2025-01-01','to':'2026-06-30'},
        {'from':'2025-01-01','to':'2025-01-01'}]
    root=scopes[0]
    scopes += [{**root,'region':k} for k in range(1,6)]+[{**root,'warehouse':k} for k in warehouses]
    scopes += [{**root,'channel':ch} for ch in ('GT','MT','HORECA','ECOM_DARKSTORE')]
    sku_roots={}
    headline={}
    for f in scopes:
        tag=json.dumps(f,sort_keys=True);selected=[];dispatch_value=D(0);dispatch_cases=Fraction(0);chilled=defaultdict(lambda:[0,0]);sku=defaultdict(Decimal)
        for oid,o in orders.items():
            if not eligible(o) or not matches(o,f):continue
            d=quantities[oid];delivery=deliveries.get(oid)
            if f['from']<=o['order_date']<=f['to']:
                for pid,v in d['sku'].items():sku[pid]+=v
                if d['valid'] and o['requested_delivery_date'] and o['requested_delivery_date']<=f['to']:selected.append((o,d,delivery))
            if delivery:
                dispatched=timestamp(delivery['dispatch_datetime']).date().isoformat()
                if f['from']<=dispatched<=f['to']:
                    if d['valid']:dispatch_value+=d['value'];dispatch_cases+=d['dc']
                    if d['chilled']:
                        chilled[dispatched[:7]][0]+=1;chilled[dispatched[:7]][1]+=int(delivery['temperature_excursion_flag']==1)
        expected={k:sum((d[short] for o,d,delivery in selected),Fraction(0)) for k,short in [('ordered_cases','oc'),('delivered_cases','dc'),('ordered_eaches','oe'),('delivered_eaches','de')]}
        expected['orders']=len(selected);expected['full_orders']=sum(d['full'] for o,d,delivery in selected)
        expected['missing_delivery']=sum(delivery is None for o,d,delivery in selected)
        expected['otif_orders']=sum(bool(d['full'] and delivery and timestamp(delivery['actual_arrival'])<=timestamp(delivery['planned_arrival'])) for o,d,delivery in selected)
        expected['case_fill']=expected['delivered_cases']/expected['ordered_cases'] if expected['ordered_cases'] else None
        expected['each_fill']=expected['delivered_eaches']/expected['ordered_eaches'] if expected['ordered_eaches'] else None
        expected['otif']=F(expected['otif_orders'])/expected['orders'] if selected else None
        expected['short_cases']=expected['ordered_cases']-expected['delivered_cases'];expected['dispatch_value']=dispatch_value
        statuses=defaultdict(Decimal);category=defaultdict(Decimal);reasons=defaultdict(lambda:defaultdict(Decimal))
        for r in credits:
            o=orders[r['order_id']]
            if eligible(o) and matches(o,f) and f['from']<=r['return_date']<=f['to']:
                statuses[r['status']]+=D(r['credit_note_value_inr'])
                if r['status']=='APPROVED':
                    cat=products[r['product_id']]['category'];category[cat]+=D(r['credit_note_value_inr']);reasons[cat][r['return_reason_code'][:4]]+=D(r['credit_note_value_inr'])
        expected['approved_credits']=statuses['APPROVED'];expected['pending_credits']=statuses['PENDING']
        expected['credit_ratio']=statuses['APPROVED']/dispatch_value if dispatch_value else None
        actual=a.overview(f)['summary']
        for key,value in expected.items():check(tag+' / '+key,value,actual[key],.005 if key in ('dispatch_value','approved_credits','pending_credits') else 1e-7)
        for dimension in ('region','warehouse','route','outlet','month'):
            groups=defaultdict(list)
            for row in selected:
                groups[row[0]['order_date'][:7] if dimension=='month' else row[0][dimension+'_id']].append(row)
            got={r['id']:r for r in a.service(f,dimension,limit=1000)}
            check(tag+' / '+dimension+' groups',len(groups),len(got))
            for identity,group in groups.items():
                r=got.get(identity,{})
                for key,short in [('ordered_cases','oc'),('delivered_cases','dc'),('ordered_eaches','oe'),('delivered_eaches','de')]:
                    check(tag+f' / {dimension} {identity} / {key}',sum((d[short] for o,d,de in group),Fraction(0)),r.get(key))
                check(tag+f' / {dimension} {identity} / case_fill',sum(d['dc'] for o,d,de in group)/sum(d['oc'] for o,d,de in group),r.get('case_fill'))
                check(tag+f' / {dimension} {identity} / otif',sum(bool(d['full'] and de and timestamp(de['actual_arrival'])<=timestamp(de['planned_arrival'])) for o,d,de in group)/len(group),r.get('otif'))
        got=a.returns(f)
        for r in got['categories']:check(tag+' / return category '+r['name'],category[r['name']],r['value'],.005)
        got=a.cold(f)
        for r in got['monthly']:
            count,exc=chilled[r['month']];check(tag+' / chilled count '+r['month'],count,r['deliveries']);check(tag+' / excursions '+r['month'],exc,r['excursions']);check(tag+' / excursion rate '+r['month'],100*exc/count,r['per_100'])
        snap=max((r['snapshot_date'] for r in inventory if r['snapshot_date']<=f['to']),default=None)
        stock=[]
        for r in inventory:
            if r['snapshot_date']!=snap or (f.get('warehouse') and r['warehouse_id']!=f['warehouse']) or (f.get('region') and warehouses[r['warehouse_id']]['region_id']!=f['region']):continue
            days=(date.fromisoformat(r['expiry_date'])-date.fromisoformat(snap)).days
            saleable=max(0,r['available_cases']-r['damaged_cases']-r['blocked_cases'])
            if 0<=days<=30 and saleable>0:stock.append((r,saleable))
        check(tag+' / near expiry batches',len(stock) if snap else None,got['near_expiry_totals']['batches']);check(tag+' / near expiry cases',sum(v for r,v in stock) if snap else None,got['near_expiry_totals']['cases'])
        cold_credit=sum(D(r['credit_note_value_inr']) for r in credits if r['status']=='APPROVED' and r['return_reason_code'].startswith('RT06') and eligible(orders[r['order_id']]) and matches(orders[r['order_id']],f) and f['from']<=r['return_date']<=f['to'])
        check(tag+' / cold credit',cold_credit,got['cold_credits'],.005)
        if not f.get('channel'):
            invs=[r for r in external.get('freight')['records'] if f['from']<=r['service_date']<=f['to'] and (not f.get('warehouse') or r['warehouse_code']==warehouses[f['warehouse']]['warehouse_code']) and (not f.get('region') or any(w['warehouse_code']==r['warehouse_code'] and w['region_id']==f['region'] for w in warehouses.values()))]
            numerator=sum(r['amount'] for r in invs if r['status'] in ('PAID','PENDING'))
            denominator=Fraction(0)
            for oid,o in orders.items():
                de=deliveries.get(oid)
                if de and eligible(o) and matches(o,f,True) and quantities[oid]['valid'] and f['from']<=timestamp(de['dispatch_datetime']).date().isoformat()<=f['to']:denominator+=quantities[oid]['dc']
            freight=freight_report(a,external,f)
            check(tag+' / freight invoice count',len(invs),freight['summary']['invoice_count'])
            check(tag+' / freight INR',D(numerator)/100,freight['summary']['billed_inr'],.005)
            check(tag+' / freight cases',denominator,freight['summary']['delivered_cases'])
            check(tag+' / freight per case',float(D(numerator)/100)/float(denominator) if denominator and invs else None,freight['summary']['cost_per_case'])
            for group,key in [('warehouses','warehouse_code'),('carriers','carrier_id')]:
                for r in freight[group]:
                    subset=[inv for inv in invs if inv[key]==r[key]]
                    check(tag+f' / {group} {r[key]} / billed',D(sum(v['amount'] for v in subset if v['status']!='DISPUTED'))/100,r['billed_inr'],.005)
                    check(tag+f' / {group} {r[key]} / disputed',D(sum(v['amount'] for v in subset if v['status']=='DISPUTED'))/100,r['disputed_inr'],.005)
        if f==root:headline={k:str(v) for k,v in expected.items()};sku_roots=sku
    # Verify each extracted current price against its ORIGINAL detail HTML,
    # independently of the app's HTML parser.
    listing_records=external.get('prices')['records']
    missing_detail_pages=[]
    for r in listing_records:
        detail=pack_path/'bazaarpulse_site'/r['path'].lstrip('/')
        if detail.exists():
            html=detail.read_text()
        else:
            missing_detail_pages.append(r['listing_id'])
            from urllib.parse import urlsplit,parse_qs
            loc=urlsplit(r['page']);file=pack_path/'bazaarpulse_site'/loc.path.lstrip('/')
            page=parse_qs(loc.query).get('p',['1'])[0]
            if int(page)>1:file=file.with_name('index_p'+page+'.html')
            text=file.read_text();start=text.find('data-listing-id="'+r['listing_id']+'"')
            if start<0:raise ValueError('Listing absent from claimed source page')
            following=text.find('data-listing-id=',start+20)
            html=text[start:following] if following>=0 else text[start:]
        if 'data-price-paise=' in html:
            price=D(re.search(r'data-price-paise="(\d+)"',html)[1])/100
        else:
            text=unescape(re.sub('<[^>]+>',' ',html))
            m=re.search(r'(?:Current price:\s*)?(?:₹|Rs\.|INR)\s*([\d,.]+)',text)
            if not m:raise ValueError('Original detail price not found for '+r['listing_id'])
            price=D(m[1].replace(',',''))
        check('Original price listing '+r['listing_id'],price,r['price'],.000001)
        from urllib.parse import urlsplit,parse_qs
        loc=urlsplit(r['page']);page_file=pack_path/'bazaarpulse_site'/loc.path.lstrip('/')
        page_number=parse_qs(loc.query).get('p',['1'])[0]
        if int(page_number)>1:page_file=page_file.with_name('index_p'+page_number+'.html')
        source_card=page_file.read_text();begin=source_card.find('data-listing-id="'+r['listing_id']+'"');finish=source_card.find('data-listing-id=',begin+20)
        source_card=source_card[begin:finish] if finish>=0 else source_card[begin:]
        visible=unescape(re.sub('<[^>]+>',' ',source_card))
        seen=re.search(r'Last seen:\s*(\d{4}-\d{2}-\d{2})',visible)[1]
        description=unescape(re.search(r'<div class="muted">([^<]+)</div>',source_card)[1]).split('·')
        check('Original date '+r['listing_id'],seen,r['last_seen'])
        check('Original stock '+r['listing_id'],bool(re.search(r'\bIn stock\b',visible)),r['in_stock'])
        check('Original retailer '+r['listing_id'],description[0].strip(),r['retailer'])
        check('Original pack '+r['listing_id'],description[1].strip(),r['pack'])
        check('Original city '+r['listing_id'],{'mumbai':'Mumbai','delhi':'Delhi NCR','bengaluru':'Bengaluru','chennai':'Chennai'}[loc.path.split('/')[2]],r['city'])
    # Independent exact-match price selection and historical MRP for all cities.
    by_identity=defaultdict(list)
    for pid,p in products.items():by_identity[(clean_name(p['product_name']),pack(p['pack_size_value'],p['pack_size_uom']))].append(pid)
    top=[pid for pid,value in sorted(sku_roots.items(),key=lambda kv:kv[1],reverse=True)[:20]]
    for city in ('Mumbai','Delhi NCR','Bengaluru','Chennai'):
        for age in (7,14,30):
            report=pricing_report(a,external,root,city,age)
            check(f'{city}/{age} / rank order',top,[next(pid for pid,p in products.items() if p['sku_code']==r['sku_code']) for r in report['comparisons']])
            candidates=defaultdict(list);counts=Counter()
            for r in listing_records:
                if r['city']!=city:continue
                counts['city_listings']+=1
                if 'combo' in r['title'].lower() or re.search(r'pack of\s+(?!1\b)\d+',r['title'],re.I):counts['unmatched']+=1;continue
                m=re.search(r'(\d+(?:\.\d+)?)\s*(kg|kgs|g|gm|ml|ltr|l)\b',r['pack'] or r['title'],re.I)
                if not m:counts['unmatched']+=1;continue
                ids=by_identity[(clean_name(r['title']),pack(m[1],m[2]))]
                if len(ids)!=1 or products[ids[0]]['category'].lower()!=r['category'].lower():counts['unmatched']+=1;continue
                if not r['in_stock']:counts['out_of_stock']+=1;continue
                if not 0<=(date(2026,6,30)-date.fromisoformat(r['last_seen'])).days<=age:counts['stale_or_future']+=1;continue
                counts['qualified_listings']+=1;candidates[ids[0]].append(r)
            for key in ('city_listings','unmatched','out_of_stock','stale_or_future','qualified_listings'):
                check(f'{city}/{age}/summary {key}',counts[key],report['summary'][key])
            for pid,r in zip(top,report['comparisons']):
                current=[h['mrp_inr'] for h in history if h['product_id']==pid and h['effective_from']<='2026-06-30' and (h['effective_to'] is None or h['effective_to']>='2026-06-30')]
                mrp=current[0] if len(current)==1 else None
                low=min((x['price'] for x in candidates[pid]),default=None)
                check(f'{city}/{age}/{pid} MRP',mrp,r['mrp_inr']);check(f'{city}/{age}/{pid} lowest',low,r['lowest_price_inr'])
                check(f'{city}/{age}/{pid} gap',(D(mrp)-D(low))/D(low) if mrp is not None and low else None,r['gap_pct'])
    # Validate ingested API fields against the deterministic supplied mock source.
    spec=importlib.util.spec_from_file_location('audit_partner',pack_path/'partner_api/server.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    check('Invoice coverage',module.TOTAL_INVOICES,len(external.get('freight')['records']))
    mismatches=[]
    for inv in external.get('freight')['records']:
        expected=module._invoice(int(inv['invoice_id'].split('-')[1]))
        if any(inv.get(k)!=expected[k] for k in expected if k in inv):mismatches.append(inv['invoice_id'])
    check('Ingested invoice records differ from original mock source',0,len(mismatches))
    check('Original SQLite unchanged',checksum,hashlib.sha256(db.read_bytes()).hexdigest())
    failed=[r for r in checks if not r['passed']]
    report={'checks':len(checks),'passed':len(checks)-len(failed),'failed':len(failed),'scope_count':len(scopes),
        'source_sha256':checksum,'missing_product_detail_pages':missing_detail_pages,'headline_exact':headline,'failures':failed,'results':checks,
        'note':'Reconciles selected definitions to source data; source anomalies and business assumptions are not certified as true.'}
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k not in ('results',)},indent=2)[:7000])
    c.close()
    return not failed

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--pack',type=Path,required=True);p.add_argument('--cache-dir',type=Path,default=Path('.cache'));p.add_argument('--out',type=Path,default=Path('.cache/audit-report.json'));args=p.parse_args()
    sys.exit(0 if run(args.pack.resolve(),args.cache_dir,args.out) else 1)
