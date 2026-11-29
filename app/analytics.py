from contextlib import closing
from datetime import date, timedelta
from functools import lru_cache
import json
from .store import connect, rows
from .metrics import ratio, previous_period, REASONS

DIMENSIONS = {
    'region': ('o.region_id', 'r.region_name', 'JOIN regions r USING(region_id)'),
    'warehouse': ('o.warehouse_id', 'w.warehouse_name', 'JOIN warehouses w USING(warehouse_id)'),
    'route': ('o.route_id', 'r.route_code', 'JOIN routes r USING(route_id)'),
    'outlet': ('o.outlet_id', 'x.outlet_name', 'JOIN outlets x USING(outlet_id)'),
    'month': ("substr(o.order_date,1,7)", "substr(o.order_date,1,7)", ''),
}

CONTRACT = [
    ('Reporting period', 'Order data ends on 30 June 2026. Default is fiscal Q1: 1 Apr–30 Jun 2026 (FY 2026–27). Relative questions use the dataset date, not your computer clock.'),
    ('Eligible orders', 'Currently ACTIVE, non-deleted, non-test outlets; cancelled orders excluded. Open orders remain included once due. Historical closed outlets are excluded conservatively; current master state is not historical truth.'),
    ('Fill rate', 'Sum delivered / sum ordered after converting every line with case_pack_at_order. CASE converts to eaches by multiplication; EACH to cases by division. Service cohorts use order date and must be due by period end. Invalid quantity orders are excluded and counted.'),
    ('OTIF', 'Percentage of eligible due orders with every line delivered in full AND actual arrival no later than planned arrival. No grace period. Missing delivery/arrival fails OTIF; missing timestamps are surfaced. Derived lateness uses normalized Asia/Kolkata timestamps, not delay_minutes.'),
    ('Credit / dispatch ratio', 'Approved credit-note value by return date / delivered quantity × order-line unit price × (1 − discount) by actual dispatch date. Excludes GST. This is period activity, not a matched shipment-cohort return rate. Credits are not automatically final economic loss.'),
    ('Cold chain', 'Excursions are counted once per delivery containing an is_chilled=1 line. Not every Frozen SKU is flagged chilled in the source. Near-expiry stock is max(0, available_cases − damaged_cases − blocked_cases) with expiry within the next 30 days, at the latest snapshot on/before period end; it is not a live stock feed.'),
    ('Data quality', 'TST codes and test/migration/do-not-use names identify test outlets. Duplicate GST groups are flagged, not merged. Return quantities use absolute magnitude for unit analysis; monetary credits keep their supplied value and status.'),
    ('Freight', 'Non-disputed PAID/PENDING invoice amount is converted from paise to INR and selected by service date. Warehouse unit cost divides this period total by eligible cases dispatched in the same period, with region based on warehouse geography. This is a period proxy, not matched shipment cost. Carrier billed/disputed totals are available; carrier delivered cases and return attribution are not.'),
    ('Price position', 'Top SKUs are ranked by delivered line value in the selected order-date cohort. Historical MRP comes from the price validity window at period end. Compare against the lowest in-stock retailer price with an exact normalized product/category/pack match and a visible observation freshness limit. Gap=(MRP−observed)/observed. Unmatched or stale observations are not treated as zero prices.'),
    ('AI & boundaries', 'OpenRouter interprets the question and selects up to three allowlisted analytics tools. Python validates the plan and computes all numbers; no generated SQL is executed. Only question, filters, definitions and entity references are sent to the model. Contact records and raw operational rows stay local. Local metrics is an explicit keyless alternative. Region filters are views, not access control; no causal weather claims.'),
]


class Analytics:
    def __init__(self, path):
        self.path = path
        with closing(connect(path)) as c:
            self.meta = {r['key']:json.loads(r['value']) for r in c.execute('SELECT * FROM metadata')}

    def filters(self, params):
        end = params.get('to') or self.meta['as_of']
        end_date=date.fromisoformat(end)
        start = params.get('from') or f'{end_date.year if end_date.month>=4 else end_date.year-1}-04-01'
        if date.fromisoformat(start) > date.fromisoformat(end):
            raise ValueError('Start date must be before the end date.')
        if start < self.meta['data_start'] or end > self.meta['as_of']:
            raise ValueError(f"Choose dates within {self.meta['data_start']} to {self.meta['as_of']}.")
        result = {'from':start, 'to':end}
        for key in ('region','warehouse','route','outlet'):
            if params.get(key):
                result[key] = int(params[key])
                with closing(connect(self.path)) as c:
                    table = key+'s'
                    if not c.execute(f'SELECT 1 FROM {table} WHERE {key}_id=?',(result[key],)).fetchone():
                        raise ValueError(f'Unknown {key}.')
        if params.get('channel'):
            if params['channel'] not in ('GT','MT','HORECA','ECOM_DARKSTORE'):
                raise ValueError('Unknown channel.')
            result['channel'] = params['channel']
        if params.get('category'):
            with closing(connect(self.path)) as c:
                if not c.execute('SELECT 1 FROM products WHERE category=?',(params['category'],)).fetchone():raise ValueError('Unknown category.')
            result['category']=params['category']
        return result

    @staticmethod
    def where(f, alias='o', field='order_date', service=True):
        clauses = [f'{alias}.eligible=1', f'{alias}.{field} BETWEEN ? AND ?']
        vals = [f['from'],f['to']]
        if f.get('_order_month') and alias=='o' and field=='order_date':
            clauses.append('substr(o.order_date,1,7)=?');vals.append(f['_order_month'])
        if service:
            clauses += [f'{alias}.valid_qty=1', f'{alias}.requested_delivery_date<=?']
            vals.append(f['to'])
        for key in ('region','warehouse','route','outlet','channel'):
            if key in f:
                col = key if key=='channel' else key+'_id'
                clauses.append(f'{alias}.{col}=?'); vals.append(f[key])
        if f.get('category'):
            if alias=='r':
                clauses.append('r.category=?');vals.append(f['category'])
            else:
                raise ValueError('Category filtering is supported for returns only, not order-level service.')
        return ' AND '.join(clauses), vals

    def metadata(self):
        with closing(connect(self.path)) as c:
            return {**self.meta,'regions':rows(c,'SELECT * FROM regions'),
                    'warehouses':rows(c,'SELECT * FROM warehouses'),
                    'categories':[r[0] for r in c.execute('SELECT DISTINCT category FROM products')], 'definitions':CONTRACT}

    def summary(self, c, f):
        wh,p = self.where(f)
        r = dict(c.execute(f'''SELECT COUNT(*) orders,COALESCE(SUM(ordered_cases),0) ordered_cases,
          COALESCE(SUM(delivered_cases),0) delivered_cases,COALESCE(SUM(ordered_eaches),0) ordered_eaches,
          COALESCE(SUM(delivered_eaches),0) delivered_eaches,COALESCE(SUM(otif),0) otif_orders,
          COALESCE(SUM(CASE WHEN delivery_id IS NULL THEN 1 ELSE 0 END),0) missing_delivery,
          COALESCE(SUM(CASE WHEN delay>0 THEN 1 ELSE 0 END),0) late_orders,
          COALESCE(SUM(CASE WHEN delay>120 THEN 1 ELSE 0 END),0) very_late_orders,COALESCE(SUM(in_full),0) full_orders
          FROM order_fact o WHERE {wh}''', p).fetchone())
        r['case_fill'] = ratio(r['delivered_cases'],r['ordered_cases'])
        r['each_fill'] = ratio(r['delivered_eaches'],r['ordered_eaches'])
        r['otif'] = ratio(r['otif_orders'],r['orders'])
        r['short_cases'] = r['ordered_cases'] - r['delivered_cases']
        wr,pr = self.where(f,alias='r',field='return_date',service=False)
        credit = c.execute(f"SELECT COALESCE(SUM(CASE WHEN status='APPROVED' THEN value ELSE 0 END),0), COALESCE(SUM(CASE WHEN status='PENDING' THEN value ELSE 0 END),0) FROM return_fact r WHERE {wr}",pr).fetchone()
        wd,pd = self.where(f,field='dispatched_at',service=False)
        # Date portion only; an inclusive ISO date range would drop the last day's timestamps.
        wd = wd.replace('o.dispatched_at BETWEEN', 'substr(o.dispatched_at,1,10) BETWEEN')
        dispatch = c.execute(f'SELECT COALESCE(SUM(dispatch_value),0) FROM order_fact o WHERE {wd} AND valid_qty=1',pd).fetchone()[0]
        r.update(approved_credits=credit[0],pending_credits=credit[1],dispatch_value=dispatch,
                 credit_ratio=ratio(credit[0],dispatch))
        return r

    def service(self, f, dimension='region', metric='case_fill', limit=100):
        if dimension not in DIMENSIONS or metric not in ('case_fill','each_fill','otif','short_cases'):
            raise ValueError('Unsupported dimension or metric.')
        key,label,join = DIMENSIONS[dimension]
        business_key={'outlet':'x.outlet_code','warehouse':'w.warehouse_code','route':'r.route_code'}.get(dimension,'NULL')
        wh,p = self.where(f)
        with closing(connect(self.path)) as c:
            result = rows(c,f'''SELECT {key} id,{label} name,{business_key} code,COUNT(*) orders,
                SUM(ordered_cases) ordered_cases,SUM(delivered_cases) delivered_cases,
                SUM(ordered_eaches) ordered_eaches,SUM(delivered_eaches) delivered_eaches,
                SUM(otif) otif_orders,SUM(CASE WHEN delay>120 THEN 1 ELSE 0 END) very_late,
                COUNT(delivery_id) deliveries
                FROM order_fact o {join} WHERE {wh} GROUP BY {key},{label}''',p)
        for r in result:
            r.update(case_fill=ratio(r['delivered_cases'],r['ordered_cases']),
                     each_fill=ratio(r['delivered_eaches'],r['ordered_eaches']),
                     otif=ratio(r['otif_orders'],r['orders']),
                     short_cases=r['ordered_cases']-r['delivered_cases'],
                     late_rate=ratio(r['very_late'],r['deliveries']))
        result.sort(key=lambda x: x[metric] if x[metric] is not None else -1,reverse=metric=='short_cases')
        return result[:limit]

    @lru_cache(maxsize=64)
    def overview_cached(self, key):
        f=json.loads(key)
        with closing(connect(self.path)) as c:
            current=self.summary(c,f)
            a,b=previous_period(f['from'],f['to'])
            previous=self.summary(c,{**f,'from':a,'to':b}) if a>=self.meta['data_start'] else None
            wh,p=self.where(f)
            excluded=rows(c,'''SELECT order_status,COUNT(*) orders FROM order_fact o
                WHERE order_date BETWEEN ? AND ? AND eligible=0 GROUP BY order_status''',(f['from'],f['to']))
            # Report invalid/due exclusions within the selected regional/channel scope.
            wbase,pbase=self.where(f,service=False)
            exclusions=dict(c.execute(f'''SELECT COALESCE(SUM(valid_qty!=1),0) invalid_orders,
                COALESCE(SUM(requested_delivery_date>? OR requested_delivery_date IS NULL),0) not_due_orders
                FROM order_fact o WHERE {wbase}''',[f['to']]+pbase).fetchone())
        return {'filters':f,'summary':current,'previous':previous,'previous_period':{'from':a,'to':b},
                'regions':self.service(f),'trend':sorted(self.service(f,'month'),key=lambda x:x['id']),
                'worst_outlets':self.service(f,'outlet',limit=5),
                'largest_shortfalls':self.service(f,'warehouse','short_cases',5),
                'exclusions':exclusions,'excluded_orders_all_regions':excluded}

    def overview(self,f):
        return self.overview_cached(json.dumps(f,sort_keys=True))

    def returns(self,f):
        wh,p=self.where(f,'r','return_date',False)
        with closing(connect(self.path)) as c:
            groups=rows(c,f'''SELECT category,status,return_reason_code,COUNT(*) credits,SUM(value) value,
              SUM(returned_cases) returned_cases FROM return_fact r WHERE {wh}
              GROUP BY category,status,return_reason_code ORDER BY value DESC''',p)
            statuses=rows(c,f'SELECT status,COUNT(*) credits,SUM(value) value FROM return_fact r WHERE {wh} GROUP BY status',p)
        categories={}
        for r in groups:
            r['reason']=REASONS.get(r['return_reason_code'][:4],r['return_reason_code'])
            if r['status']!='APPROVED': continue
            d=categories.setdefault(r['category'],{'name':r['category'],'value':0,'credits':0,'reasons':{}})
            d['value']+=r['value'];d['credits']+=r['credits'];d['reasons'][r['reason']]=r['value']
        out=sorted(categories.values(),key=lambda x:x['value'],reverse=True)
        for d in out: d['leading_reason']=max(d['reasons'],key=d['reasons'].get)
        return {'categories':out,'statuses':statuses,'details':groups}

    def cold(self,f):
        wh,p=self.where(f,service=False)
        with closing(connect(self.path)) as c:
            monthly=rows(c,f'''SELECT substr(dispatched_at,1,7) month,COUNT(*) deliveries,
              SUM(temperature_excursion_flag=1) excursions FROM order_fact o WHERE {wh.replace('o.order_date BETWEEN','substr(o.dispatched_at,1,10) BETWEEN')}
              AND chilled=1 AND delivery_id IS NOT NULL GROUP BY month ORDER BY month''',p)
            snap=c.execute('SELECT MAX(snapshot_date) FROM inventory WHERE snapshot_date<=?',(f['to'],)).fetchone()[0]
            cond=['snapshot_date=?'];pr=[snap]
            for k in ('region','warehouse'):
                if k in f: cond.append(f'{k}_id=?');pr.append(f[k])
            clause=' AND '.join(cond)
            inventory=rows(c,f'''SELECT snapshot_id,snapshot_date,warehouse_id,product_id,warehouse_name,sku_code,product_name,category,batch_id,expiry_date,
                saleable_cases AS available_cases,CAST(julianday(expiry_date)-julianday(snapshot_date) AS INTEGER) days_left
                FROM inventory WHERE {clause} AND saleable_cases>0
                AND julianday(expiry_date)-julianday(snapshot_date) BETWEEN 0 AND 30
                ORDER BY days_left,available_cases DESC LIMIT 100''',pr)
            totals=dict(c.execute(f'''SELECT COUNT(*) batches,COALESCE(SUM(saleable_cases),0) cases
                FROM inventory WHERE {clause} AND saleable_cases>0
                AND julianday(expiry_date)-julianday(snapshot_date) BETWEEN 0 AND 30''',pr).fetchone())
        if snap is None:totals={'batches':None,'cases':None}
        for r in monthly:r['per_100']=100*r['excursions']/r['deliveries']
        credits=[r for r in self.returns(f)['details'] if r['return_reason_code'].startswith('RT06') and r['status']=='APPROVED']
        return {'monthly':monthly,'snapshot_date':snap,'near_expiry':inventory,'near_expiry_totals':totals,
                'cold_credits':sum(r['value'] for r in credits),'inventory_channel_filter_applies':False,'inventory_available':snap is not None}

    def evidence(self,f,dimension,identifier):
        if dimension not in ('region','warehouse','route','outlet'):raise ValueError('Invalid drill-down.')
        wh,p=self.where(f);p.append(int(identifier))
        with closing(connect(self.path)) as c:
            return rows(c,f'''SELECT o.order_id,order_number,order_date,requested_delivery_date,
                x.outlet_name,order_status,ordered_cases,delivered_cases,otif,delay,planned_at,arrived_at
                FROM order_fact o JOIN outlets x USING(outlet_id)
                WHERE {wh} AND o.{dimension}_id=? ORDER BY ordered_cases-delivered_cases DESC LIMIT 100''',p)

    def discontinued(self,f):
        wh,p=self.where(f,service=False)
        with closing(connect(self.path)) as c:
            return rows(c,f'''SELECT o.order_number,o.order_date,x.outlet_name,l.sku_code,l.product_name,
                l.discontinued_date,l.ordered_cases FROM line_fact l JOIN order_fact o USING(order_id)
                JOIN outlets x USING(outlet_id) WHERE {wh} AND l.discontinued_date IS NOT NULL
                AND o.order_date>l.discontinued_date ORDER BY o.order_date DESC LIMIT 100''',p)

    def why(self,f,dimension='warehouse'):
        a,b=previous_period(f['from'],f['to'])
        now=self.overview(f)['summary']
        before={**f,'from':a,'to':b}
        with closing(connect(self.path)) as c:
            prior=self.summary(c,before)
            wh,p=self.where(f)
            reasons=rows(c,f'''SELECT COALESCE(l.short_reason_code,'Unrecorded') reason,
                SUM(l.ordered_cases-l.delivered_cases) short_cases FROM line_fact l
                JOIN order_fact o USING(order_id) WHERE {wh} AND l.ordered_cases>l.delivered_cases
                GROUP BY reason ORDER BY short_cases DESC''',p)
        current=self.service(f,dimension,'short_cases')
        prev={r['id']:r for r in self.service(before,dimension,'short_cases')}
        for r in current:
            old=prev.get(r['id'],{})
            r['previous_short_cases']=old.get('short_cases',0)
            r['shortfall_change']=r['short_cases']-r['previous_short_cases']
            r['previous_case_fill']=old.get('case_fill')
            r['previous_ordered_cases']=old.get('ordered_cases',0)
        current.sort(key=lambda x:x['shortfall_change'],reverse=True)
        return {'current':now,'previous':prior,'previous_period':{'from':a,'to':b},
                'contributors':current,'reasons':reasons,
                'caveat':'Changes in shortage volume are investigation leads, not a causal decomposition of fill rate. Demand and product mix can also change the rate.'}
