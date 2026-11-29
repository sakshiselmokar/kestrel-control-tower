"""A deliberately bounded, account-free natural-language query planner.

No generated SQL is executed. Plans select existing, tested analytics functions.
"""
import re
from contextlib import closing
from .store import connect
from .metrics import question_period

EXAMPLES = [
    'Which five outlets had the lowest case fill rate last month?',
    'What was OTIF by region for the last complete quarter?',
    'Which categories drive the largest value of returns?',
    'Temperature excursions per hundred chilled deliveries by month',
    'Which routes are more than two hours late on more than one delivery in ten?',
    'Why did fill rate drop in the West last week?',
    'Which outlets ordered a discontinued SKU after its discontinuation date?',
    'Show near-expiry stock by warehouse',
]


def pct(x):
    return 'unavailable' if x is None else f'{x*100:.1f}%'


def answer(analytics, question, selected):
    q=question.strip().lower()
    if not q or len(q)>1000:
        raise ValueError('Enter a question between 1 and 1,000 characters.')
    f=dict(selected)
    start,end=question_period(q,analytics.meta['as_of'],(f['from'],f['to']))
    f.update({'from':start,'to':end})
    meta=analytics.metadata()
    region_matches=[r for r in meta['regions'] if re.search(r'\b'+re.escape(r['region_name'].lower())+r'\b',q)]
    for r in meta['regions']:
        if re.search(r'\b'+re.escape(r['region_name'].lower())+r'\b',q):
            f['region']=r['region_id']
    for w in meta['warehouses']:
        if w['warehouse_code'].lower() in q or w['warehouse_name'].lower() in q:
            f['warehouse']=w['warehouse_id']
    for term,ch in [('modern trade','MT'),('general trade','GT'),('horeca','HORECA'),('dark store','ECOM_DARKSTORE')]:
        if term in q:f['channel']=ch
    base={'question':question,'filters':f,'anchor':analytics.meta['as_of'],
          'engine':'Local bounded interpreter · no LLM or generated SQL',
          'caveat':'Current outlet eligibility filters apply. All figures are synthetic assessment data.'}
    def unsupported(message):
        return {**base,'supported':False,'text':message,'rows':[],'examples':EXAMPLES}
    if len(region_matches)>1:
        return unsupported('Multiple named regions were found. Select one region, or ask for all regions using “by region”; pairwise regional comparisons are not implemented.')
    if re.search(r'\b(fill|otif|shortfall)\b',q) and re.search(r'\b(returns?|credits?|excursions?|inventory)\b',q):
        return unsupported('This combines different metric families. Please ask service performance and returns/cold-chain questions separately so their different time and quantity definitions stay clear.')
    for entity,prefix in [('route','RT'),('outlet','OUT')]:
        codes=re.findall(r'\b'+prefix+r'\d+\b',question,re.I)
        if len(codes)>1:return unsupported(f'Please ask for one specific {entity}, or group by {entity} to compare all of them.')
        if codes:
            with closing(connect(analytics.path)) as c:
                row=c.execute(f'SELECT {entity}_id FROM {entity}s WHERE {entity}_code=?',(codes[0].upper(),)).fetchone()
            if row is None:return unsupported(f'Unknown {entity} code {codes[0]}.')
            f[entity]=row[0]
    if re.search(r'\b(weather|holiday|forecast|predict|profit|margin|revenue forecast)\b',q):
        return unsupported('This request needs data or a model outside the implemented scope. I can report service, returns, chilled excursions, near-expiry inventory and discontinued-SKU orders. I cannot infer profit or predict outcomes from these metrics.')
    if re.search(r'\b(freight|carrier|invoice|transport cost|fuel)\b',q):
        return unsupported('Actual freight requires the partner billing API and a reconciled period/warehouse denominator. That integration is deliberately deferred. The driver-entered fuel_cost_inr field is not a substitute, and carrier-level return attribution is not established by the supplied operational data.')
    if re.search(r'\b(price|prices|mrp|competitor|pricing)\b',q):
        return unsupported('Competitor pricing is deliberately deferred: listings need product/pack matching, in-stock checks and observation-date checks. Current MRP versus old or unmatched listings would be misleading. No price gap has been fabricated.')
    try:f=analytics.filters(f)
    except ValueError as e:return unsupported(str(e))
    base['filters']=f
    count=re.search(r'\b(?:top|bottom|worst|lowest|first)\s+(\d+)\b',q) or re.search(r'\b(?:which|show)\s+(\d+)\b',q)
    limit=min(max(int(count.group(1)),1),100) if count else 5 if 'five' in q else 20
    if 'discontinued' in q:
        data=analytics.discontinued(f)
        return {**base,'supported':True,'text':f'{len(data)} matching lines shown (maximum 100), ordered strictly after the SKU discontinuation date.',
                'method':'Join order lines to order-date and product discontinuation date; order_date > discontinued_date.', 'rows':data}
    if 'near-expiry' in q or 'near expiry' in q or 'expiring' in q:
        if f.get('route') or f.get('outlet'):
            return unsupported('Inventory snapshots have a warehouse/SKU/batch grain, not an outlet or route grain. Use a warehouse or region selection for near-expiry stock.')
        d=analytics.cold(f)
        if d['snapshot_date'] is None:return unsupported('No inventory snapshot exists on or before this period end. Stock is unknown, not zero.')
        return {**base,'supported':True,'text':f"{d['near_expiry_totals']['batches']} batches have stock expiring within 30 days of the {d['snapshot_date']} snapshot. Saleable stock: {d['near_expiry_totals']['cases']:,.0f} cases after excluding damaged and blocked stock. Inventory has no channel dimension; any channel selection does not apply to this result.",
                'method':'Latest inventory snapshot on/before period end; saleable stock = max(0, available_cases − damaged_cases − blocked_cases); expiry is 0–30 days after snapshot. Up to 100 batches shown.',
                'rows':d['near_expiry'],'caveat':'This is warehouse stock at a weekly snapshot, not live inventory and not filtered by sales channel.'}
    if 'temperature' in q or 'excursion' in q:
        d=analytics.cold(f)
        return {**base,'supported':True,'text':'Monthly temperature excursions per 100 deliveries containing a chilled product. Each delivery is counted once.',
                'method':'100 × flagged chilled deliveries / all chilled deliveries, grouped by dispatch month. Chilled means is_chilled=1.', 'rows':d['monthly']}
    if 'return' in q or 'credit' in q or 'cold chain failure' in q or 'cold-chain failure' in q:
        category_matches=[cat for cat in meta['categories'] if re.search(r'\b'+re.escape(cat.lower())+r'\b',q)]
        if len(category_matches)>1:return unsupported('Ask for one category or ask for returns by category to compare all categories.')
        if category_matches:f['category']=category_matches[0]
        d=analytics.returns(f)
        data=d['categories']
        if 'cold' in q:
            data=[r for r in d['details'] if r['return_reason_code'].startswith('RT06') and r['status']=='APPROVED']
        total=sum(r['value'] for r in data)
        for r in data:
            if 'reasons' in r:r.pop('reasons')
        return {**base,'supported':True,'text':f'Approved credit-note value is ₹{total:,.2f} for this selection. Pending and rejected credits are not included. Leading reasons are ranked by approved credit value.',
                'method':'Credit-note return_date in period, status=APPROVED; sum supplied credit_note_value_inr independently of delivery joins.', 'rows':data[:limit]}
    if ('late' in q or 'delay' in q) and ('route' in q):
        wordnums={'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'ten':10,'twelve':12}
        threshold=re.search(r'\b(\d+(?:\.\d+)?|one|two|three|four|five|six|ten|twelve)\s*(hours?|minutes?)\b',q)
        if threshold:
            v=wordnums.get(threshold.group(1)) or float(threshold.group(1))
            minutes=v*(60 if threshold.group(2).startswith('hour') else 1)
            if minutes!=120:return unsupported('This version supports the >120-minute late-route analysis. Custom lateness thresholds are not implemented; I will not substitute two hours for your requested threshold.')
        percentage=re.search(r'(\d+(?:\.\d+)?)\s*%',q)
        if percentage and float(percentage.group(1))!=10:
            return unsupported('This version supports routes with more than 10% of deliveries over two hours late. Custom percentage thresholds are not implemented.')
        one_in=re.search(r'one(?:\s+delivery)?\s+in\s+(\d+|one|two|three|four|five|six|ten|twelve)\b',q)
        if one_in and (wordnums.get(one_in.group(1)) or float(one_in.group(1)))!=10:
            return unsupported('This version supports the more-than-one-in-ten late-route threshold. Other proportions are not implemented.')
        data=[r for r in analytics.service(f,'route',limit=200) if r['late_rate'] is not None and r['late_rate']>0.1]
        data.sort(key=lambda r:r['late_rate'],reverse=True)
        return {**base,'supported':True,'text':f'{len(data)} routes have more than 10% of recorded deliveries arriving over 120 minutes late in the eligible due-order cohort.',
                'method':'Derived actual-arrival minus planned-arrival > 120 minutes; count / recorded deliveries > 0.10. Rates are fractions (0.12 = 12%).', 'rows':data[:limit]}
    if 'fill' in q or 'otif' in q or 'on time in full' in q or 'on-time-in-full' in q or 'shortfall' in q:
        if 'category' in q or 'categories' in q or re.search(r'\bsku',q):
            return unsupported('Service grouping currently supports region, warehouse, route, outlet and month. Category/SKU service grouping is not implemented; I will not silently substitute another grouping.')
        dimension=next((d for d in ['outlet','route','warehouse','region','month'] if re.search(r'\b'+d+r's?\b',q)), 'region')
        metric='otif' if ('otif' in q or 'in full' in q or 'in-full' in q) else 'each_fill' if ('each' in q or 'unit' in q) else 'short_cases' if 'shortfall' in q else 'case_fill'
        if ('why' in q or 'explain' in q) and 'fill' in q:
            if metric=='each_fill':return unsupported('The implemented fill-rate explanation uses cases. Each fill-rate reporting is available, but its period-comparison explanation is not yet implemented.')
            d=analytics.why(f)
            curr,prev=d['current']['case_fill'],d['previous']['case_fill']
            direction='decreased' if curr is not None and prev is not None and curr<prev else 'increased' if curr is not None and prev is not None and curr>prev else 'was unchanged'
            text=f"Case fill rate {direction}: {pct(prev)} in {d['previous_period']['from']}–{d['previous_period']['to']} versus {pct(curr)} in {f['from']}–{f['to']}."
            if curr is None or prev is None:text='There are not enough eligible ordered quantities in both periods to explain a change.'
            return {**base,'supported':True,'text':text+' The warehouse table ranks increases in shortage volume; recorded shortage reasons are shown separately.',
                    'method':'Compare equal-length adjacent periods; report observed change without assuming that a decline occurred.',
                    'rows':d['contributors'][:limit],'reasons':d['reasons'],'caveat':d['caveat']}
        data=analytics.service(f,dimension,metric,1000)
        if re.search(r'\b(best|highest|top)\b',q) and metric!='short_cases':data.reverse()
        return {**base,'supported':True,'dimension':dimension,'text':f'{metric.replace("_"," ").capitalize()} by {dimension}. Showing {min(limit,len(data))} of {len(data)} groups. Rates are fractions (0.80 = 80%).',
                'method':'Shared dashboard metric definitions. Sum normalized quantities before division; OTIF counts fully delivered orders arriving no later than planned.', 'rows':data[:limit]}
    return unsupported('I could not confidently map this question to a supported metric. Please specify fill rate/OTIF by region, warehouse, route or outlet; returns by category; chilled excursions; near-expiry stock; or discontinued-SKU orders. Multiple unrelated analyses should be asked separately.')
