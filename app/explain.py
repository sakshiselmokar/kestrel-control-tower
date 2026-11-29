"""Click-through metric explanations: exact operands, scope and source evidence."""
from contextlib import closing
from datetime import date
import re
from .store import connect,rows
from .commercial import freight_report,pricing_report,match_listing,identity,pack_key
from .metrics import previous_period


def section(title,records,columns,total=None):
    return {'title':title,'rows':records[:100],'columns':columns,'total':len(records) if total is None else total}


def operand(label,value,fmt='number'):
    return {'label':label,'value':value,'format':fmt}


def metric_detail(a,external,selected,params):
    metric=params.get('metric','case_fill')
    f=dict(selected);dimension=params.get('dimension');identifier=params.get('id')
    service_month=None
    if dimension=='month':
        if not re.fullmatch(r'\d{4}-\d{2}',str(identifier)):raise ValueError('Invalid order month.')
        service_month=identifier
    elif dimension:
        if dimension not in ('region','warehouse','route','outlet'):raise ValueError('Unknown explanation grouping.')
        f[dimension]=int(identifier)
    f=a.filters(f)
    if service_month:f['_order_month']=service_month
    units={'short_cases':'cases','ordered_cases':'cases','delivered_cases':'cases','orders':'orders','excursions':'deliveries','chilled_deliveries':'deliveries','excursions_per_100':'per 100 chilled deliveries','near_expiry':'saleable cases','inventory_batch':'saleable cases','near_expiry_batches':'batches','freight_per_case':'per delivered case','freight_invoices':'invoices','price_matches':'SKUs','price_above':'SKUs','price_listings':'listings','price_stale':'listings','quality':'records'}
    out={'unit':units.get(metric,''),'metric':metric,'filters':f,'sections':[],'operands':[],'warnings':[],
         'rounding':'Cards and summary tables are rounded for readability. This view shows up to eight decimal places; CSV exports retain the raw numeric values. Totals use the entire selection, never only the first 100 preview rows.'}
    service_metrics={'case_fill','each_fill','otif','short_cases','ordered_cases','delivered_cases','orders'}
    with closing(connect(a.path)) as c:
        if dimension and dimension!='month':
            label_columns={'outlet':('outlet_code','outlet_name'),'warehouse':('warehouse_code','warehouse_name'),'route':('route_code','route_name'),'region':('region_name','region_name')}
            code_col,name_col=label_columns[dimension]
            entity=c.execute(f'SELECT {code_col},{name_col} FROM {dimension}s WHERE {dimension}_id=?',(int(identifier),)).fetchone()
            out['scope_label']=' · '.join(dict.fromkeys(str(v) for v in entity)) if entity else ''
        if metric=='quality':
            kind=params.get('kind')
            specs={
                'delay_mismatches':('Derived / supplied delay disagreements','SELECT COUNT(*) FROM delivery_fact WHERE ABS(delay-supplied_delay)>1',
                    'SELECT o.order_id,o.order_number,d.planned_at,d.arrived_at,d.delay,d.supplied_delay FROM delivery_fact d JOIN order_fact o USING(order_id) WHERE ABS(d.delay-d.supplied_delay)>1 ORDER BY o.order_id LIMIT 100',
                    ['order_number','planned_at','arrived_at','delay','supplied_delay'],'Count delivery records where normalized timestamp-derived lateness differs from the supplied delay by more than one minute.'),
                'test_outlets':('Recognizable test outlets','SELECT COUNT(*) FROM outlets WHERE is_test=1','SELECT outlet_code,outlet_name,status FROM outlets WHERE is_test=1',['outlet_code','outlet_name','status'],'TST code or a test/migration/do-not-use name.'),
                'excluded_outlets':('Outlet records excluded from the operational view',"SELECT COUNT(*) FROM outlets WHERE status!='ACTIVE' OR is_deleted=1 OR is_test=1", "SELECT outlet_code,outlet_name,status,is_deleted,is_test FROM outlets WHERE status!='ACTIVE' OR is_deleted=1 OR is_test=1",['outlet_code','outlet_name','status','is_deleted','is_test'],'Count each closed, deleted or test outlet once; overlapping flags are not added together.'),
                'negative_returns':('Negative return quantities','SELECT COUNT(*) FROM return_fact WHERE return_qty<0','SELECT return_id,return_date,status,return_qty,value FROM return_fact WHERE return_qty<0 ORDER BY return_id LIMIT 100',['return_id','return_date','status','return_qty','value'],'Count supplied credit-note lines whose returned quantity is negative. Value and status are preserved; quantities use absolute magnitude only for unit analysis.'),
                'duplicate_gst_groups':('Suspected duplicate outlet identity groups','SELECT COUNT(DISTINCT duplicate_group) FROM duplicate_outlets','SELECT duplicate_group,outlet_code,outlet_name FROM duplicate_outlets ORDER BY duplicate_group',['duplicate_group','outlet_code','outlet_name'],'Count GST groups with more than one outlet record. This is a group count, not an outlet count. Original IDs are retained.'),
                'header_mismatches':('Order-header / line-value mismatches','SELECT COUNT(*) FROM order_fact WHERE ABS(header_difference)>1','SELECT order_id,order_number,line_value,header_difference FROM order_fact WHERE ABS(header_difference)>1 LIMIT 100',['order_number','line_value','header_difference'],'Absolute difference between header gross value and summed extended line values exceeds ₹1. A zero count means this particular test passed, not that every accounting field is reconciled.'),
                'order_warehouse_region_mismatches':('Order sales-region / warehouse-region disagreements','SELECT COUNT(*) FROM order_fact o JOIN warehouses w USING(warehouse_id) WHERE o.region_id!=w.region_id',
                    'SELECT o.order_id,o.order_number,r.region_name AS sales_region,w.warehouse_name,r2.region_name AS warehouse_region FROM order_fact o JOIN warehouses w USING(warehouse_id) JOIN regions r ON r.region_id=o.region_id JOIN regions r2 ON r2.region_id=w.region_id WHERE o.region_id!=w.region_id ORDER BY o.order_id LIMIT 100',
                    ['order_number','sales_region','warehouse_name','warehouse_region'],'Compare each order’s stored region with its warehouse master’s region. Service uses the order region; freight and inventory use warehouse geography. No reassignment is silently made.'),
                'reported_delivery_without_record':('Reported delivered quantities without a delivery record','SELECT COUNT(*) FROM order_fact WHERE delivery_id IS NULL AND delivered_cases>0','SELECT order_id,order_number,order_status,ordered_cases,delivered_cases FROM order_fact WHERE delivery_id IS NULL AND delivered_cases>0 ORDER BY order_id LIMIT 100',['order_number','order_status','ordered_cases','delivered_cases'],'The source line quantities say some units were delivered, but no delivery record can be joined. Those quantities remain in fill-rate calculations; the missing delivery cannot pass OTIF.')}
            if kind not in specs:raise ValueError('Unknown data-quality check.')
            title,count_sql,evidence_sql,columns,explanation=specs[kind]
            count=c.execute(count_sql).fetchone()[0];records=rows(c,evidence_sql)
            out.update(unit='groups' if kind=='duplicate_gst_groups' else 'records',title=title,value=count,format='number',formula=explanation,explanation='This check covers the entire source extract, independently of the dashboard’s current filters.',
                filters={'from':a.meta['data_start'],'to':a.meta['as_of']},basis='Full supplied extract; not filtered by region, warehouse or channel.',
                source_tables=['Operational SQLite source / read-only reporting facts'],operands=[operand('Matching groups' if kind=='duplicate_gst_groups' else 'Matching records',count)],
                sections=[section('Records behind the source-quality finding',records,columns,len(records) if kind=='duplicate_gst_groups' else count)])
            out['warnings'].append('This is a source-data finding, not an automatic correction. The observed mismatch does not prove which upstream field is correct.')
            return out
        if metric in service_metrics:
            summary=a.summary(c,f)
            configs={
                'case_fill':('Case fill rate','Delivered cases ÷ ordered cases × 100','case_fill','percent','delivered_cases','ordered_cases'),
                'each_fill':('Each fill rate','Delivered eaches ÷ ordered eaches × 100','each_fill','percent','delivered_eaches','ordered_eaches'),
                'otif':('On time, in full','Orders with every line in full AND arrival on/before planned time ÷ eligible due orders × 100','otif','percent','otif_orders','orders'),
                'short_cases':('Cases short','Ordered cases − delivered cases','short_cases','number','ordered_cases','delivered_cases'),
                'ordered_cases':('Ordered cases','Sum of CASE quantities + EACH quantities ÷ their order-time case pack','ordered_cases','number','ordered_cases','orders'),
                'delivered_cases':('Delivered cases','Sum of delivered CASE quantities + delivered EACH quantities ÷ their order-time case pack','delivered_cases','number','delivered_cases','orders'),
                'orders':('Eligible due orders','Count of eligible orders placed in the period and due by period end','orders','number','orders','missing_delivery'),
            }
            title,formula,key,fmt,num,den=configs[metric]
            out.update(title=title,value=summary[key],format=fmt,formula=formula,
                explanation='Order-date cohort. Line quantities use the case pack recorded on each order, not today’s SKU master. OPEN orders are included once due; their reported delivered quantities are used for fill rate, but missing delivery timestamps cannot pass OTIF.',
                basis='Orders placed in the selected dates; requested delivery date no later than period end.',
                source_tables=['orders','order_lines','deliveries','outlets'],
                operands=[operand(num.replace('_',' ').capitalize(),summary[num]),operand(den.replace('_',' ').capitalize(),summary[den])])
            wh,p=a.where(f)
            records=rows(c,f'''SELECT o.order_id,o.order_number,o.order_date,o.requested_delivery_date,x.outlet_name,
                o.order_status,o.ordered_cases,o.delivered_cases,o.ordered_eaches,o.delivered_eaches,o.in_full,
                o.otif,o.delay,o.planned_at,o.arrived_at FROM order_fact o JOIN outlets x USING(outlet_id)
                WHERE {wh} ORDER BY o.ordered_cases-o.delivered_cases DESC,o.order_id LIMIT 100''',p)
            out['sections'].append(section('Orders behind this number · click an order to inspect its lines',records,
                ['order_number','order_date','outlet_name','order_status','ordered_cases','delivered_cases','otif','delay'],summary['orders']))
            base,pbase=a.where(f,service=False)
            exclusions=dict(c.execute(f'''SELECT COUNT(*) candidate_orders,
                COALESCE(SUM(valid_qty!=1),0) invalid_quantity_orders,
                COALESCE(SUM(requested_delivery_date>? OR requested_delivery_date IS NULL),0) not_yet_due_orders
                FROM order_fact o WHERE {base}''',[f['to']]+pbase).fetchone())
            out['sections'].append(section('Eligibility and OTIF checks',[
                {'check':'Eligible due orders included','count':summary['orders']},
                {'check':'Not yet due / no due date','count':exclusions['not_yet_due_orders']},
                {'check':'Invalid quantity orders excluded','count':exclusions['invalid_quantity_orders']},
                {'check':'Orders with every line in full','count':summary['full_orders']},
                {'check':'Orders missing a delivery record','count':summary['missing_delivery']},
                {'check':'Orders arriving late','count':summary['late_orders']}],['check','count']))
            out['warnings'].append('Closed, deleted, test/migration outlets and cancelled orders are outside this operational view. Current outlet status is not a reconstruction of historical status.')
            if metric=='otif' and summary['full_orders']==0 and summary['orders']:
                out['warnings'].append('0% is a result of the source quantities: not one eligible order has every line fully delivered. A source status of DELIVERED alone does not qualify an order as in full.')
            if service_month:
                out['basis']+=' Chart subset: orders placed in '+service_month+'. The due-date cutoff remains '+f['to']+', so this matches the chart’s original cohort.'
            else:
                before=a.overview(f)
                out['comparison']={'period':before['previous_period'],'value':before['previous'].get(key) if before['previous'] else None,
                    'change_pp':(summary[key]-before['previous'][key])*100 if fmt=='percent' and summary[key] is not None and before['previous'] and before['previous'][key] is not None else None,
                    'note':'Comparison badges use an equal-length adjacent period, not necessarily the preceding calendar quarter.'}
            return out
        if metric=='order':
            oid=int(params.get('order','0'))
            row=c.execute('SELECT o.*,x.outlet_name FROM order_fact o JOIN outlets x USING(outlet_id) WHERE o.order_id=?',(oid,)).fetchone()
            if row is None:raise ValueError('Order not found.')
            row=dict(row)
            lines=rows(c,'''SELECT order_line_id,sku_code,product_name,qty_uom,case_pack_at_order,ordered_qty,delivered_qty,
                ordered_cases,delivered_cases,ordered_eaches,delivered_eaches,unit_price_inr,line_discount_pct,dispatch_value,short_reason_code
                FROM line_fact WHERE order_id=? ORDER BY order_line_id''',(oid,))
            out.update(title=row['order_number']+' · line-by-line evidence',value=row['delivered_cases']/row['ordered_cases'] if row['ordered_cases'] else None,
                format='percent',formula='Sum of this order’s delivered cases ÷ sum of its ordered cases × 100',
                explanation='CASE: cases = reported quantity; eaches = quantity × case pack. EACH: eaches = reported quantity; cases = quantity ÷ case pack. A partial case is preserved; it is not rounded before aggregation.',
                basis='One source order. Order date '+row['order_date']+'; requested delivery '+str(row['requested_delivery_date'])+'.',
                operands=[operand('Delivered cases',row['delivered_cases']),operand('Ordered cases',row['ordered_cases'])],
                source_tables=['orders','order_lines','deliveries'],
                sections=[section('Order lines · original quantities and conversion',lines,['sku_code','product_name','qty_uom','case_pack_at_order','ordered_qty','delivered_qty','ordered_cases','delivered_cases','short_reason_code']),
                    section('Delivery and source-status checks',[{'check':label,'value':value} for label,value in [
                        ('Outlet',row['outlet_name']),('Source order status',row['order_status']),('Every line in full','Yes' if row['in_full'] else 'No'),
                        ('Planned arrival (IST)',row['planned_at'] or 'Missing'),('Actual arrival (IST)',row['arrived_at'] or 'Missing'),
                        ('Derived lateness (minutes)',row['delay']),('Supplied delay_minutes',row['supplied_delay']),
                        ('Passes strict OTIF','Yes' if row['otif'] else 'No')]],['check','value'])])
            if row['order_status']=='DELIVERED' and not row['in_full']:out['warnings'].append('The source labels this order DELIVERED, but its line quantities contain a shortage. The dashboard uses quantities, not this status flag, for in-full.')
            if row['delivery_id'] is None and row['delivered_cases']>0:out['warnings'].append('The source reports delivered line quantities without a matching delivery record. These quantities contribute to fill rate; this order cannot pass OTIF.')
            return out
        if metric in ('credit_total','approved_credits','pending_credits','rejected_credits','credit_ratio','cold_credits'):
            status=params.get('status') or {'pending_credits':'PENDING','rejected_credits':'REJECTED'}.get(metric,'APPROVED')
            if status not in ('APPROVED','PENDING','REJECTED'):raise ValueError('Invalid credit status.')
            wh,p=a.where(f,'r','return_date',False);wh+=' AND r.status=?';p.append(status)
            if params.get('credit_category'):
                wh+=' AND r.category=?';p.append(params['credit_category'])
            reason='RT06' if metric=='cold_credits' else params.get('reason')
            if reason:
                if not re.fullmatch(r'RT0[1-6](?:_[A-Z_]+)?',reason):raise ValueError('Invalid credit reason.')
                wh+=' AND r.return_reason_code LIKE ?';p.append(reason+'%')
            total=c.execute(f'SELECT COUNT(*),COALESCE(SUM(value),0) FROM return_fact r WHERE {wh}',p).fetchone()
            records=rows(c,f'''SELECT r.return_id,o.order_id,o.order_number,r.return_date,r.category,r.status,r.return_reason_code,
                r.return_qty,r.returned_cases,r.value,r.disposition FROM return_fact r JOIN order_fact o USING(order_id)
                WHERE {wh} ORDER BY r.value DESC,r.return_id LIMIT 100''',p)
            ratio_data=a.summary(c,{k:v for k,v in f.items() if k!='category'}) if metric=='credit_ratio' else None
            out.update(title='Approved credit / dispatch ratio' if ratio_data else status.title()+' credit-note value',
                value=ratio_data['credit_ratio'] if ratio_data else total[1],format='percent' if ratio_data else 'currency',
                formula='Approved credit value by return date ÷ delivered transaction value by dispatch date × 100' if ratio_data else 'Sum of supplied credit-note monetary values with status '+status,
                explanation='Credit quantities keep their original sign in the evidence. Absolute quantity is used only for unit analysis; monetary credit values are not flipped or multiplied by quantities.',
                basis='Credit notes with return_date in the selected reporting period.',source_tables=['returns_credit_notes','orders','order_lines'],
                operands=[operand('Credit value',total[1],'currency'),operand('Credit-note lines',total[0])],
                sections=[section('Credit-note lines behind this value',records,['return_id','order_number','return_date','category','status','return_reason_code','return_qty','returned_cases','value'],total[0])])
            if ratio_data:
                out['operands']=[operand('Approved credits',ratio_data['approved_credits'],'currency'),operand('Dispatch value, excluding tax',ratio_data['dispatch_value'],'currency')]
                out['warnings'].append('Numerator and denominator are activity in the same period, not the same shipment cohort. Credit value does not necessarily equal final economic loss.')
            out['warnings'].append('Pending and rejected credits are shown separately. The amount here includes only '+status+' records.')
            return out
        if metric in ('excursions','excursions_per_100','chilled_deliveries'):
            wh,p=a.where(f,service=False);wh=wh.replace('o.order_date BETWEEN','substr(o.dispatched_at,1,10) BETWEEN')
            wh+=' AND o.chilled=1 AND o.delivery_id IS NOT NULL'
            if params.get('month'):
                if not re.fullmatch(r'\d{4}-\d{2}',params['month']):raise ValueError('Invalid dispatch month.')
                wh+=' AND substr(o.dispatched_at,1,7)=?';p.append(params['month'])
            count,exc=c.execute(f'SELECT COUNT(*),COALESCE(SUM(temperature_excursion_flag=1),0) FROM order_fact o WHERE {wh}',p).fetchone()
            records=rows(c,f'''SELECT o.order_id,o.order_number,o.delivery_id,o.dispatched_at,o.temperature_excursion_flag,
                o.warehouse_id,o.outlet_id FROM order_fact o WHERE {wh}
                ORDER BY o.temperature_excursion_flag DESC,o.dispatched_at DESC LIMIT 100''',p)
            out.update(title='Temperature excursions per 100 chilled deliveries' if metric=='excursions_per_100' else 'Chilled deliveries' if metric=='chilled_deliveries' else 'Chilled delivery excursions',
                value=(100*exc/count if count else None) if metric=='excursions_per_100' else count if metric=='chilled_deliveries' else exc,
                format='number',formula='Flagged chilled deliveries ÷ all chilled deliveries × 100' if metric=='excursions_per_100' else 'Count deliveries containing an explicitly chilled product'+(' with excursion_flag=1' if metric=='excursions' else ''),
                explanation='A mixed order containing multiple chilled lines is counted once, not once per SKU. Only products explicitly marked is_chilled=1 qualify.',
                basis='Actual dispatch date in the reporting period.',source_tables=['deliveries','orders','order_lines','products'],
                operands=[operand('Deliveries with an excursion',exc),operand('Chilled deliveries',count)],
                sections=[section('Chilled delivery evidence · flagged deliveries first',records,['order_number','delivery_id','dispatched_at','temperature_excursion_flag'],count)])
            out['warnings'].append('The source does not flag every Frozen SKU as chilled. This is chilled-flag coverage, not a claim that all cold-chain shipments are monitored.')
            return out
        if metric in ('near_expiry','inventory_batch','near_expiry_batches'):
            cold=a.cold(f);snap=cold['snapshot_date'];conds=['snapshot_date=?'];values=[snap]
            if snap is None:
                out.update(title='Inventory snapshot unavailable',value=None,format='number',formula='A stock calculation requires a snapshot on or before period end.',explanation='No such snapshot exists. Reporting zero would incorrectly imply there is no at-risk stock.',basis='No stock observation available for this period.',source_tables=['inventory_snapshots'])
                return out
            for key in ('region','warehouse'):
                if f.get(key):conds.append(key+'_id=?');values.append(f[key])
            if metric=='inventory_batch':conds.append('snapshot_id=?');values.append(int(params.get('snapshot','0')))
            conds += ['saleable_cases>0','julianday(expiry_date)-julianday(snapshot_date) BETWEEN 0 AND 30']
            clause=' AND '.join(conds)
            count,total=c.execute(f'SELECT COUNT(*),COALESCE(SUM(saleable_cases),0) FROM inventory WHERE {clause}',values).fetchone()
            if metric=='inventory_batch' and not count:raise ValueError('This batch is not part of the selected near-expiry stock snapshot.')
            data=rows(c,f'''SELECT snapshot_id,warehouse_name,sku_code,product_name,batch_id,snapshot_date,expiry_date,
                on_hand_cases,allocated_cases,available_cases AS raw_available_cases,damaged_cases,blocked_cases,saleable_cases,
                CAST(julianday(expiry_date)-julianday(snapshot_date) AS INTEGER) days_left
                FROM inventory WHERE {clause} ORDER BY expiry_date,sku_code LIMIT 100''',values)
            out.update(title=(data[0]['sku_code']+' · batch '+data[0]['batch_id']) if metric=='inventory_batch' else 'Near-expiry saleable stock',value=count if metric=='near_expiry_batches' else total,format='number',
                formula='Count qualifying warehouse/SKU/batch rows' if metric=='near_expiry_batches' else 'Sum max(0, available cases − damaged cases − blocked cases), for batches expiring in 0–30 days',
                explanation='Available cases already subtract allocations. Damaged and blocked cases are subtracted next. Weekly snapshots are never added together.',
                basis='Latest snapshot on/before period end: '+str(snap),source_tables=['inventory_snapshots','products','warehouses'],
                operands=[operand('Qualifying batches',count),operand('Saleable cases',total)],
                sections=[section('Stock arithmetic, batch by batch',data,['snapshot_id','warehouse_name','sku_code','batch_id','raw_available_cases','damaged_cases','blocked_cases','saleable_cases','expiry_date','days_left'],count)])
            out['warnings'].append('Sales channel does not apply to inventory. Region here follows warehouse geography. Already expired stock and zero-saleable batches are excluded.')
            return out
    if metric in ('freight_per_case','billed_freight','disputed_freight','freight_invoices','carrier_freight','invoice'):
        if f.get('channel'):out['warnings'].append('Invoice data has no channel attribution. This number covers all channels, as labeled on its card.')
        f={k:v for k,v in f.items() if k not in ('channel','category','outlet')};out['filters']=f
        data=freight_report(a,external,f,evidence_limit=1000000)
        if not data['available']:raise ValueError('Load the freight snapshot before opening its explanation.')
        s=data['summary'];invoices=data['invoices'];carrier=params.get('carrier')
        if carrier:
            grouped=next((r for r in data['carriers'] if r['carrier_id']==carrier),None)
            if not grouped:raise ValueError('Carrier not found in this selection.')
            invoices=[r for r in invoices if r['carrier_id']==carrier]
            s={**s,**grouped};s['cost_per_case']=None
        if metric=='invoice':
            inv=next((r for r in invoices if r['invoice_id']==params.get('invoice')),None)
            if not inv:raise ValueError('Invoice not found in the selected period/scope.')
            out.update(title=inv['invoice_id']+' · original billing evidence',value=inv['amount_inr'],format='currency',
                formula='Original amount in paise ÷ 100',explanation='Amount is the supplied billed amount. The fuel surcharge percentage and detention field are not added again without an invoice reconciliation contract.',
                basis='Service date '+inv['service_date']+'; invoice date '+inv['invoice_date'],source_tables=['Partner API /v1/freight_invoices'],
                operands=[operand('Original amount (paise)',inv['amount']),operand('Paise per rupee',100)],
                sections=[section('Original invoice fields',[{'field':k,'value':v} for k,v in inv.items()],['field','value'])])
            out['warnings'].append('DISPUTED invoices are not included in the default billed-freight numerator. PAID and PENDING invoices are included.')
            return out
        key={'freight_per_case':'cost_per_case','billed_freight':'billed_inr','disputed_freight':'disputed_inr','freight_invoices':'invoice_count','carrier_freight':'billed_inr'}[metric]
        out.update(title=(s.get('name','Carrier')+' · billed freight') if carrier else {'freight_per_case':'Freight cost per delivered case','billed_freight':'Non-disputed billed freight','disputed_freight':'Disputed freight exposure','freight_invoices':'Invoice count','carrier_freight':'Carrier billed freight'}[metric],
            value=s[key],format='number' if metric=='freight_invoices' else 'currency',
            formula='Non-disputed billed INR ÷ delivered cases dispatched in the period' if metric=='freight_per_case' else 'Count all invoice statuses in the selected service-date period' if metric=='freight_invoices' else 'Sum '+('DISPUTED' if metric=='disputed_freight' else 'PAID + PENDING')+' invoice amounts in paise ÷ 100',
            explanation=data['method'],basis='Invoice service date versus operational dispatch date; warehouse-region geography.',
            operands=[operand('Billed, excluding disputes',s['billed_inr'],'currency'),operand('Disputed, shown separately',s['disputed_inr'],'currency'),operand('Invoices, all statuses',s['invoice_count'])],
            source_tables=['Partner API /v1/freight_invoices','orders','order_lines','deliveries'],
            sections=[section('Invoice evidence · click an invoice for original paise amount',invoices,['invoice_id','carrier_name','warehouse_code','service_date','status','amount_inr'])])
        if metric=='freight_per_case':
            out['operands']=[operand('Billed freight, PAID + PENDING',s['billed_inr'],'currency'),operand('Delivered cases by dispatch date',s['delivered_cases'])]
            with closing(connect(a.path)) as c:
                base={k:v for k,v in f.items() if k!='region'};wh,p=a.where(base,field='dispatched_at',service=False)
                wh=wh.replace('o.dispatched_at BETWEEN','substr(o.dispatched_at,1,10) BETWEEN')+' AND o.valid_qty=1'
                if f.get('region'):wh+=' AND w.region_id=?';p.append(f['region'])
                orders=rows(c,f'''SELECT o.order_id,o.order_number,o.dispatched_at,o.delivered_cases,w.warehouse_name
                    FROM order_fact o JOIN warehouses w USING(warehouse_id) WHERE {wh} ORDER BY o.dispatched_at DESC LIMIT 100''',p)
                count=c.execute(f'SELECT COUNT(*) FROM order_fact o JOIN warehouses w USING(warehouse_id) WHERE {wh}',p).fetchone()[0]
            out['sections'].append(section('Delivered cases behind the denominator',orders,['order_number','warehouse_name','dispatched_at','delivered_cases'],count))
            out['warnings'].append('Service fill rate groups by order date. This denominator groups by dispatch date, so delivered-case totals can differ legitimately.')
        out['warnings'].append(data['caveat'])
        return out
    if metric in ('price_gap','price_matches','price_above','price_listings','price_stale','price_category'):
        city=params.get('city','Mumbai');age=int(params.get('max_age','14'));data=pricing_report(a,external,f,city,age)
        if not data['available']:raise ValueError('Load the price snapshot before opening its explanation.')
        sku=params.get('sku');category=params.get('price_category');s=data['summary']
        comparisons=data['comparisons']
        if category:comparisons=[r for r in comparisons if r['category']==category]
        if metric=='price_gap':
            r=next((r for r in comparisons if r['sku_code']==sku),None)
            if not r:raise ValueError('SKU not present in the current top-20 price selection.')
            with closing(connect(a.path)) as c:
                product=dict(c.execute('SELECT * FROM products WHERE sku_code=?',(sku,)).fetchone())
                windows=rows(c,'SELECT effective_from,effective_to,mrp_inr FROM price_history WHERE product_id=? ORDER BY effective_from',(product['product_id'],))
            from collections import defaultdict
            index=defaultdict(list)
            with closing(connect(a.path)) as c:
                for candidate in rows(c,'SELECT * FROM products'):
                    index[(identity(candidate['product_name']),pack_key(candidate['pack_size_value'],candidate['pack_size_uom']))].append(candidate)
            offers=[]
            for offer in external.get('prices')['records']:
                if offer['city']!=city:continue
                matched,reason=match_listing(offer,index)
                if not matched or matched['product_id']!=product['product_id']:continue
                days=(date.fromisoformat(f['to'])-date.fromisoformat(offer['last_seen'])).days if offer.get('last_seen') else None
                eligibility='Eligible' if offer['in_stock'] and days is not None and 0<=days<=age else 'Out of stock' if not offer['in_stock'] else 'Outside freshness window'
                offers.append({**offer,'age_days':days,'selection':eligibility,'source_path':offer['path']})
            out.update(title=r['product_name']+' · price comparison',value=r['gap_pct'],format='percent',formula='(Historical MRP − lowest qualifying observed price) ÷ lowest qualifying observed price × 100',
                explanation='Compare the same product, category and pack. Select the lowest in-stock observation no older than '+str(age)+' days as of '+f['to']+'. Missing qualifying listings or ambiguous MRP windows produce unknown, not a zero gap.',
                basis=city+' observations; MRP validity at '+f['to'],source_tables=['product_price_history','products','BazaarPulse HTML snapshot'],
                operands=[operand('Historical MRP',r['mrp_inr'],'currency'),operand('Lowest qualifying shelf price',r['lowest_price_inr'],'currency'),operand('Qualifying listings for this SKU',r['qualified_listings'])],
                sections=[section('Candidate retailer observations for this exact product and pack',offers,['title','retailer','pack','price','last_seen','age_days','selection','source_path']),
                    section('MRP validity windows',windows,['effective_from','effective_to','mrp_inr'])])
            out['warnings'].append('The listing is an observed retailer price, not a live quote or proof of today’s shelf price. Where the supplied export lacks a detail page, the original city listing card is provided as clearly labeled fallback evidence.')
        else:
            config={'price_matches':('Top SKUs with a qualifying price match','matched_skus'),
                'price_above':('Top SKUs whose MRP is above the observed price','above_observed'),
                'price_listings':('Qualifying city listings across the catalogue','qualified_listings'),
                'price_stale':('Exact, in-stock listings outside freshness','stale_or_future')}
            if metric=='price_category':
                matched=[r for r in comparisons if r['gap_pct'] is not None]
                value=sum(r['gap_pct'] for r in matched)/len(matched) if matched else None
                out.update(title=(category or 'Selected category')+' · mean price gap',value=value,format='percent',formula='Sum of matched top-SKU percentage gaps ÷ matched SKUs in this category')
            else:
                title,key=config[metric];out.update(title=title,value=s[key],format='number',formula='Count records after the matching, stock and freshness rules below')
            out.update(explanation=data['method'],basis=city+' · observation age ≤ '+str(age)+' days as of '+f['to'],source_tables=['orders','order_lines','products','product_price_history','BazaarPulse HTML snapshot'],
                operands=[operand('Top SKUs ranked by delivered value',s['ranked_skus']),operand('Top SKUs with a comparison',s['matched_skus']),operand('City listings across the full catalogue',s['city_listings'])],
                sections=[section('Matching funnel · mutually exclusive city listing counts',[
                    {'check':'All listings in this city','count':s['city_listings']},
                    {'check':'No exact/unique product-and-pack match','count':s['unmatched']},
                    {'check':'Exact match but out of stock','count':s['out_of_stock']},
                    {'check':'Exact and in stock but outside freshness','count':s['stale_or_future']},
                    {'check':'Exact, in stock and fresh','count':s['qualified_listings']}],['check','count']),
                    section('Top-SKU comparison evidence · click a SKU for the arithmetic',comparisons,['sku_code','product_name','sales_value_inr','mrp_inr','lowest_price_inr','gap_pct','qualified_listings','match_status'])])
            out['warnings'].append('Qualifying city-listing counts cover all catalogue SKUs. Matched-SKU counts cover only the top 20 by delivered value. Category gap is a simple mean of matched top SKUs, not a market-wide or sales-weighted index.')
            out['warnings'].append(data['caveat'])
        return out
    raise ValueError('Unknown metric explanation.')
