"""Invoice and pricing analytics with explicit grain and matching constraints."""
from contextlib import closing
from datetime import date
from collections import defaultdict
import re
from .store import connect, rows
from .metrics import ratio


def freight_report(a,external,f,evidence_limit=100):
    snapshot=external.get('freight') if external else None
    result={'available':bool(snapshot),'source':external.metadata()['freight'] if external else {'state':'not_loaded'},
            'warehouses':[],'carriers':[],'invoices':[],
            'method':'Non-disputed billed amount in paise / 100, by service date. Divide warehouse totals by eligible delivered cases dispatched in the same period. No shipment-level invoice join exists.',
            'caveat':'Warehouse unit cost is a period aggregate proxy, not a matched shipment rate. Carrier-level delivered cases and return attribution are unavailable. Amount is used as the billed total; surcharge and detention are not added again.'}
    if not snapshot:return result
    if any(f.get(k) for k in ('channel','outlet','category')):
        result.update(available=False,scope_error='Invoices have no channel, outlet or product category attribution. Remove those filters for a warehouse/carrier report.')
        return result
    with closing(connect(a.path)) as c:
        warehouses=rows(c,'SELECT * FROM warehouses')
        by_code={w['warehouse_code']:w for w in warehouses}
        route=None
        if f.get('route'):route=c.execute('SELECT route_code FROM routes WHERE route_id=?',(f['route'],)).fetchone()[0]
        # Freight geography is warehouse-region, on BOTH sides of the ratio.
        base={k:v for k,v in f.items() if k!='region'}
        wh,p=a.where(base,field='dispatched_at',service=False)
        wh=wh.replace('o.dispatched_at BETWEEN','substr(o.dispatched_at,1,10) BETWEEN')
        if f.get('region'):wh+=' AND w.region_id=?';p.append(f['region'])
        delivered={r['warehouse_id']:r['cases'] for r in rows(c,f'''SELECT o.warehouse_id,SUM(o.delivered_cases) cases
            FROM order_fact o JOIN warehouses w USING(warehouse_id)
            WHERE {wh} AND o.valid_qty=1 GROUP BY o.warehouse_id''',p)}
    bins={};carriers={};invoice_rows=[];unmatched=0;total=0;disputed=0;currency_bad=0
    for inv in snapshot['records']:
        if not f['from']<=inv['service_date']<=f['to']:continue
        w=by_code.get(inv['warehouse_code'])
        if not w:unmatched+=1;continue
        if f.get('region') and w['region_id']!=f['region']:continue
        if f.get('warehouse') and w['warehouse_id']!=f['warehouse']:continue
        if route and inv.get('route_code')!=route:continue
        amount=inv['amount']/100
        dispute=inv['status']=='DISPUTED'
        if inv['status'] not in ('PAID','PENDING','DISPUTED'):currency_bad+=1;continue
        total+=0 if dispute else amount;disputed+=amount if dispute else 0
        d=bins.setdefault(w['warehouse_id'],{'id':w['warehouse_id'],'name':w['warehouse_name'],'warehouse_code':w['warehouse_code'],'billed_inr':0,'disputed_inr':0,'invoice_count':0})
        d['billed_inr']+=0 if dispute else amount;d['disputed_inr']+=amount if dispute else 0;d['invoice_count']+=1
        carrier=carriers.setdefault(inv['carrier_id'],{'name':inv['carrier_name'],'carrier_id':inv['carrier_id'],'billed_inr':0,'disputed_inr':0,'invoice_count':0})
        carrier['billed_inr']+=0 if dispute else amount;carrier['disputed_inr']+=amount if dispute else 0;carrier['invoice_count']+=1
        invoice_rows.append({**inv,'amount_inr':amount})
    # Include warehouses with deliveries but no invoice, preserving 0 vs unavailable.
    for w in warehouses:
        if f.get('region') and w['region_id']!=f['region']:continue
        if f.get('warehouse') and w['warehouse_id']!=f['warehouse']:continue
        if w['warehouse_id'] in delivered:
            bins.setdefault(w['warehouse_id'],{'id':w['warehouse_id'],'name':w['warehouse_name'],'warehouse_code':w['warehouse_code'],'billed_inr':0,'disputed_inr':0,'invoice_count':0})
    for d in bins.values():
        d['billed_inr']=round(d['billed_inr'],2);d['disputed_inr']=round(d['disputed_inr'],2)
        d['delivered_cases']=delivered.get(d['id'],0)
        d['cost_per_case']=ratio(d['billed_inr'],d['delivered_cases']) if d['invoice_count'] else None
    for d in carriers.values():
        d['billed_inr']=round(d['billed_inr'],2);d['disputed_inr']=round(d['disputed_inr'],2)
    total=round(total,2);disputed=round(disputed,2)
    total_cases=sum(delivered.values())
    result.update(warehouses=sorted(bins.values(),key=lambda r:r['cost_per_case'] or 0,reverse=True),
        carriers=sorted(carriers.values(),key=lambda r:r['billed_inr'],reverse=True),
        invoices=sorted(invoice_rows,key=lambda r:(r['service_date'],r['invoice_id']),reverse=True)[:evidence_limit],
        summary={'billed_inr':total,'disputed_inr':disputed,'delivered_cases':total_cases,
            'cost_per_case':ratio(total,total_cases) if invoice_rows else None,'invoice_count':len(invoice_rows),
            'unmatched_warehouse_invoices':unmatched,'unknown_status_invoices':currency_bad},
        coverage={'from':f['from'],'to':f['to'],'date_basis':'service_date','denominator':'operational dispatch_date',
            'region_basis':'warehouse region','invoice_statuses':['PAID','PENDING'],'snapshot_complete':snapshot['complete']})
    return result


def pack_key(value,uom):
    value=float(value);uom=uom.upper()
    if uom in ('G','GM','GRAM','GRAMS'):return ('mass',round(value,4))
    if uom in ('KG','KGS'):return ('mass',round(value*1000,4))
    if uom=='ML':return ('volume',round(value,4))
    if uom in ('L','LTR'):return ('volume',round(value*1000,4))
    return None


def listing_pack(listing):
    text=listing.get('pack') or listing['title']
    match=re.search(r'(\d+(?:\.\d+)?)\s*(kg|kgs|g|gm|ml|ltr|l)\b',text,re.I)
    return pack_key(*match.groups()) if match else None


def identity(title):
    t=title.lower().replace('amritvalley','amrit valley')
    t=re.sub(r'\bsel\.', 'select',t)
    t=re.sub(r'\binst\.', 'instant',t)
    t=re.sub(r'\bfrzn\b','frozen',t)
    t=re.sub(r'\bpack of 1\b','',t)
    t=t.split('|')[0]
    t=re.sub(r'\(new\)|- family pack','',t)
    t=re.sub(r'\d+(?:\.\d+)?\s*(?:kg|kgs|g|gm|ml|ltr|l)\b','',t)
    return ' '.join(re.findall(r'[a-z]+',t))


def match_listing(listing,index):
    if re.search(r'\bcombo\b|pack of\s+(?!1\b)\d+',listing['title'],re.I):
        return None,'Ambiguous multipack/combo'
    pack=listing_pack(listing)
    if pack is None:return None,'Missing or unrecognized pack size'
    candidates=index.get((identity(listing['title']),pack),[])
    if len(candidates)!=1:return None,'Ambiguous SKU identity' if candidates else 'No exact normalized product + pack match'
    product=candidates[0]
    if product['category'].lower()!=listing.get('category','').lower():return None,'Category mismatch'
    return product,'Exact normalized product name, category and pack'


def pricing_report(a,external,f,city='Mumbai',max_age=14,limit=20):
    if city not in ('Mumbai','Delhi NCR','Bengaluru','Chennai'):raise ValueError('Unknown price city.')
    max_age=int(max_age);limit=int(limit)
    if not 0<=max_age<=90 or not 1<=limit<=100:raise ValueError('Invalid freshness window or result limit.')
    snapshot=external.get('prices') if external else None
    result={'available':bool(snapshot),'source':external.metadata()['prices'] if external else {'state':'not_loaded'},
            'city':city,'as_of':f['to'],'max_age_days':max_age,'comparisons':[], 'excluded':[],
            'method':'Top SKUs ranked by delivered line value in the selected order-date cohort. Exact normalized product/category/pack matching only; in-stock observations no older than the chosen freshness window. Lowest qualifying retailer price per SKU.',
            'caveat':'Observed retailer prices are not necessarily current shelf prices. Brand/pack matched listings compare the same product, not cross-brand substitutes. Missing matches are unknown, not zero price gaps. Regional sales filters rank SKUs; the chosen city selects price observations.'}
    if not snapshot:return result
    with closing(connect(a.path)) as c:
        products=rows(c,'SELECT * FROM products');index=defaultdict(list)
        for p in products:index[(identity(p['product_name']),pack_key(p['pack_size_value'],p['pack_size_uom']))].append(p)
        # Category filters apply at line level for this analysis.
        scope={k:v for k,v in f.items() if k!='category'}
        wh,params=a.where(scope,service=False)
        if f.get('category'):wh+=' AND l.category=?';params.append(f['category'])
        ranked=rows(c,f'''SELECT l.product_id,SUM(l.dispatch_value) sales_value_inr
            FROM line_fact l JOIN order_fact o USING(order_id) WHERE {wh} AND l.valid_qty=1
            GROUP BY l.product_id ORDER BY sales_value_inr DESC LIMIT ?''',params+[limit])
        has_history=c.execute("SELECT 1 FROM sqlite_master WHERE name='price_history'").fetchone()
        mrps={}
        if has_history:
            for h in rows(c,'''SELECT product_id,mrp_inr FROM price_history WHERE effective_from<=?
                AND (effective_to IS NULL OR effective_to>=?)''',(f['to'],f['to'])):
                if h['product_id'] in mrps:mrps[h['product_id']]=None
                else:mrps[h['product_id']]=h['mrp_inr']
    by_sku=defaultdict(list);rejected=[];stats=defaultdict(int);city_count=0
    for listing in snapshot['records']:
        if listing['city']!=city:continue
        city_count+=1
        product,reason=match_listing(listing,index)
        if not product:
            stats['unmatched']+=1;rejected.append({**listing,'exclusion':reason});continue
        if not listing['in_stock']:
            stats['out_of_stock']+=1;rejected.append({**listing,'exclusion':'Out of stock'});continue
        try:age=(date.fromisoformat(f['to'])-date.fromisoformat(listing['last_seen'])).days
        except (ValueError,TypeError):age=None
        if age is None or age<0 or age>max_age:
            stats['stale_or_future']+=1;rejected.append({**listing,'exclusion':'Outside observation freshness window'});continue
        if listing['price']<=0:stats['invalid_price']+=1;continue
        stats['qualified']+=1;by_sku[product['product_id']].append({**listing,'age_days':age,'match_reason':reason})
    product_map={p['product_id']:p for p in products}
    compared=[]
    for rank,item in enumerate(ranked,1):
        p=product_map[item['product_id']];choices=by_sku.get(p['product_id'],[])
        low=min(choices,key=lambda x:x['price']) if choices else None
        mrp=mrps.get(p['product_id'])
        compared.append({'rank':rank,'sku_code':p['sku_code'],'product_name':p['product_name'],'category':p['category'],
            'sales_value_inr':item['sales_value_inr'],'mrp_inr':mrp,'lowest_price_inr':low['price'] if low else None,
            'gap_pct':ratio(mrp-low['price'],low['price']) if low and mrp else None,
            'retailer':low['retailer'] if low else None,'last_seen':low['last_seen'] if low else None,
            'age_days':low['age_days'] if low else None,'qualified_listings':len(choices),
            'match_status':'Exact match' if low and mrp else 'MRP history unavailable' if low else 'No qualifying listing',
            'source_path':low['path'] if low else None})
    qualified=[r for r in compared if r['gap_pct'] is not None]
    result.update(comparisons=compared,excluded=rejected[:100],
        summary={'city_listings':city_count,'qualified_listings':stats['qualified'],
            'unmatched':stats['unmatched'],'out_of_stock':stats['out_of_stock'],
            'stale_or_future':stats['stale_or_future'],'ranked_skus':len(compared),
            'matched_skus':len(qualified),'above_observed':sum(r['gap_pct']>0 for r in qualified)},
        categories=[{'category':cat,'matched_skus':len(group),
            'average_gap_pct':sum(r['gap_pct'] for r in group)/len(group)}
            for cat in sorted({r['category'] for r in qualified})
            for group in [[r for r in qualified if r['category']==cat]]],
        missing_pages=snapshot.get('missing_pages',[]),historical_mrp=True)
    return result
