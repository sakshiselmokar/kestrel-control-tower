"""Build a disposable reporting database without modifying the assessment database."""
import hashlib
import json
import sqlite3
import time
from pathlib import Path
from .metrics import local_timestamp, delay_minutes

SCHEMA_VERSION = '9'


def connect(path):
    c = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def rows(c, query, params=()):
    return [dict(r) for r in c.execute(query, params)]


def prepare(source, cache_dir):
    source = Path(source).resolve()
    stat = source.stat()
    identity = hashlib.sha256(f'{SCHEMA_VERSION}:{source}:{stat.st_size}:{stat.st_mtime_ns}'.encode()).hexdigest()[:20]
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(exist_ok=True, parents=True)
    dest = cache_dir / f'reporting-{identity}.db'
    if dest.exists():
        return dest
    temp = dest.with_suffix('.building')
    if temp.exists():
        temp.unlink()
    t = time.monotonic()
    c = sqlite3.connect(temp, uri=True)
    c.row_factory = sqlite3.Row
    c.create_function('local_ts', 1, local_timestamp, deterministic=True)
    c.create_function('actual_delay', 2, delay_minutes, deterministic=True)
    c.execute('ATTACH DATABASE ? AS src', (source.as_uri() + '?mode=ro',))
    required = {'orders','order_lines','deliveries','outlets','products','regions','warehouses','routes','returns_credit_notes','inventory_snapshots'}
    actual = {r[0] for r in c.execute("select name from src.sqlite_master where type='table'")}
    if not required <= actual:
        raise ValueError('Missing source tables: ' + ', '.join(sorted(required - actual)))
    duplicate_deliveries=c.execute('SELECT order_id FROM src.deliveries GROUP BY order_id HAVING COUNT(*)>1 LIMIT 1').fetchone()
    if duplicate_deliveries:
        raise ValueError('Multiple delivery records per order found. This version requires one delivery per order; consolidate shipment quantities and completion times before reporting OTIF.')
    c.executescript('''
    PRAGMA journal_mode=OFF;
    CREATE TABLE outlets AS SELECT outlet_id,outlet_code,outlet_name,status,is_deleted,closed_date,city,region_id,
      CASE WHEN outlet_code LIKE 'TST%' OR lower(outlet_name) LIKE '%test%' OR lower(outlet_name) LIKE '%migration%'
        OR lower(outlet_name) LIKE '%do not use%' THEN 1 ELSE 0 END AS is_test FROM src.outlets;
    CREATE UNIQUE INDEX outlet_id_idx ON outlets(outlet_id);
    CREATE TABLE duplicate_outlets AS SELECT o.outlet_id,o.outlet_code,o.outlet_name,
      DENSE_RANK() OVER (ORDER BY o.gst_number) duplicate_group
      FROM src.outlets o WHERE o.gst_number IS NOT NULL AND o.gst_number!=''
      AND o.gst_number IN (SELECT gst_number FROM src.outlets WHERE gst_number IS NOT NULL AND gst_number!='' GROUP BY gst_number HAVING COUNT(*)>1);
    CREATE TABLE regions AS SELECT region_id,region_name FROM src.regions;
    CREATE TABLE warehouses AS SELECT warehouse_id,warehouse_code,warehouse_name,region_id FROM src.warehouses;
    CREATE TABLE routes AS SELECT route_id,route_code,route_name FROM src.routes;
    CREATE TABLE products AS SELECT product_id,sku_code,product_name,brand,category,subcategory,pack_size_value,
      pack_size_uom,case_pack,mrp_inr,discontinued_date,is_chilled,storage_temp_band FROM src.products;
    CREATE UNIQUE INDEX product_id_idx ON products(product_id);
    CREATE TABLE delivery_fact AS SELECT delivery_id,order_id,local_ts(dispatch_datetime) AS dispatched_at,
      local_ts(planned_arrival) AS planned_at,local_ts(actual_arrival) AS arrived_at,
      actual_delay(planned_arrival,actual_arrival) AS delay,delay_minutes AS supplied_delay,
      temperature_excursion_flag,telematics_vendor FROM src.deliveries;
    CREATE INDEX delivery_order_idx ON delivery_fact(order_id);
    CREATE TABLE line_fact AS SELECT l.order_line_id,l.order_id,l.product_id,l.qty_uom,l.case_pack_at_order,
      l.ordered_qty,l.delivered_qty,l.short_reason_code,l.line_value_inr,l.unit_price_inr,l.line_discount_pct,
      CASE WHEN l.qty_uom IN ('CASE','EACH') AND l.case_pack_at_order>0 AND l.ordered_qty>0
        AND l.delivered_qty>=0 AND l.delivered_qty<=l.ordered_qty THEN 1 ELSE 0 END AS valid_qty,
      CASE WHEN l.qty_uom='CASE' THEN l.ordered_qty WHEN l.qty_uom='EACH' THEN l.ordered_qty*1.0/NULLIF(l.case_pack_at_order,0) END AS ordered_cases,
      CASE WHEN l.qty_uom='CASE' THEN l.delivered_qty WHEN l.qty_uom='EACH' THEN l.delivered_qty*1.0/NULLIF(l.case_pack_at_order,0) END AS delivered_cases,
      CASE WHEN l.qty_uom='EACH' THEN l.ordered_qty WHEN l.qty_uom='CASE' THEN l.ordered_qty*l.case_pack_at_order END AS ordered_eaches,
      CASE WHEN l.qty_uom='EACH' THEN l.delivered_qty WHEN l.qty_uom='CASE' THEN l.delivered_qty*l.case_pack_at_order END AS delivered_eaches,
      l.delivered_qty*l.unit_price_inr*(1-l.line_discount_pct/100.0) AS dispatch_value,
      p.category,p.is_chilled,p.discontinued_date,p.sku_code,p.product_name
      FROM src.order_lines l JOIN products p USING(product_id);
    CREATE INDEX line_order_idx ON line_fact(order_id);
    CREATE INDEX line_product_idx ON line_fact(product_id);
    CREATE TABLE order_fact AS
      WITH qty AS (SELECT order_id,COUNT(*) AS line_count,MIN(valid_qty) AS valid_qty,
        SUM(ordered_cases) AS ordered_cases,SUM(delivered_cases) AS delivered_cases,
        SUM(ordered_eaches) AS ordered_eaches,SUM(delivered_eaches) AS delivered_eaches,
        MIN(CASE WHEN delivered_qty>=ordered_qty THEN 1 ELSE 0 END) AS in_full,
        MAX(is_chilled) AS chilled,SUM(dispatch_value) AS dispatch_value,SUM(line_value_inr) AS line_value
        FROM line_fact GROUP BY order_id)
      SELECT o.order_id,o.order_number,o.order_date,o.requested_delivery_date,o.order_status,o.channel,
        o.region_id,o.warehouse_id,o.route_id,o.outlet_id,o.source_system,
        CASE WHEN x.status='ACTIVE' AND x.is_deleted=0 AND x.is_test=0 AND o.order_status!='CANCELLED' THEN 1 ELSE 0 END AS eligible,
        q.line_count,q.valid_qty,q.ordered_cases,q.delivered_cases,q.ordered_eaches,q.delivered_eaches,q.in_full,
        q.chilled,q.dispatch_value,q.line_value,o.order_value_gross_inr-q.line_value AS header_difference,
        d.delivery_id,d.dispatched_at,d.planned_at,d.arrived_at,d.delay,d.supplied_delay,d.temperature_excursion_flag,
        CASE WHEN d.arrived_at IS NOT NULL AND d.delay<=0 AND q.in_full=1 AND q.valid_qty=1 THEN 1 ELSE 0 END AS otif
      FROM src.orders o JOIN outlets x USING(outlet_id) JOIN qty q USING(order_id)
      LEFT JOIN delivery_fact d USING(order_id);
    CREATE INDEX order_date_idx ON order_fact(order_date,region_id,warehouse_id);
    CREATE UNIQUE INDEX order_pk_idx ON order_fact(order_id);
    CREATE TABLE return_fact AS SELECT r.return_id,r.order_id,r.order_line_id,r.return_date,r.return_reason_code,r.status,
      r.return_qty,r.credit_note_value_inr AS value,r.disposition,o.region_id,o.warehouse_id,o.route_id,o.outlet_id,o.channel,
      o.eligible,l.category,l.product_id,
      CASE WHEN r.qty_uom='CASE' THEN abs(r.return_qty) WHEN r.qty_uom='EACH' THEN abs(r.return_qty)*1.0/NULLIF(l.case_pack_at_order,0) END AS returned_cases
      FROM src.returns_credit_notes r JOIN order_fact o USING(order_id) JOIN line_fact l ON l.order_line_id=r.order_line_id;
    CREATE INDEX return_date_idx ON return_fact(return_date,region_id,warehouse_id);
    CREATE TABLE inventory AS SELECT i.*,MAX(0,i.available_cases-i.damaged_cases-i.blocked_cases) AS saleable_cases,p.product_name,p.sku_code,p.category,p.is_chilled,w.region_id,
      w.warehouse_name FROM src.inventory_snapshots i JOIN products p USING(product_id) JOIN warehouses w USING(warehouse_id);
    CREATE INDEX inventory_date_idx ON inventory(snapshot_date,warehouse_id);
    CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT);
    ''')
    if 'product_price_history' in actual:
        c.execute('CREATE TABLE price_history AS SELECT product_id,effective_from,effective_to,mrp_inr FROM src.product_price_history')
    else:
        c.execute('CREATE TABLE price_history(product_id INTEGER,effective_from TEXT,effective_to TEXT,mrp_inr REAL)')
    meta = {
        'as_of': c.execute('SELECT MAX(order_date) FROM order_fact').fetchone()[0],
        'data_start': c.execute('SELECT MIN(order_date) FROM order_fact').fetchone()[0],
        'source_orders': c.execute('SELECT COUNT(*) FROM src.orders').fetchone()[0],
        'source_lines': c.execute('SELECT COUNT(*) FROM src.order_lines').fetchone()[0],
        'test_outlets': c.execute('SELECT COUNT(*) FROM outlets WHERE is_test=1').fetchone()[0],
        'excluded_outlets': c.execute("SELECT COUNT(*) FROM outlets WHERE status!='ACTIVE' OR is_deleted=1 OR is_test=1").fetchone()[0],
        'negative_returns': c.execute('SELECT COUNT(*) FROM return_fact WHERE return_qty<0').fetchone()[0],
        'delay_mismatches': c.execute('SELECT COUNT(*) FROM delivery_fact WHERE ABS(delay-supplied_delay)>1').fetchone()[0],
        'invalid_timestamps': c.execute('SELECT COUNT(*) FROM delivery_fact WHERE planned_at IS NULL OR arrived_at IS NULL').fetchone()[0],
        'header_mismatches': c.execute('SELECT COUNT(*) FROM order_fact WHERE ABS(header_difference)>1').fetchone()[0],
        'duplicate_gst_groups': c.execute("SELECT COUNT(*) FROM (SELECT gst_number FROM src.outlets WHERE gst_number IS NOT NULL AND gst_number!='' GROUP BY gst_number HAVING COUNT(*)>1)").fetchone()[0],
        'invalid_quantity_lines': c.execute('SELECT COUNT(*) FROM line_fact WHERE valid_qty=0').fetchone()[0],
        'unjoined_returns': c.execute('SELECT COUNT(*) FROM src.returns_credit_notes').fetchone()[0] - c.execute('SELECT COUNT(*) FROM return_fact').fetchone()[0],
        'order_warehouse_region_mismatches': c.execute('SELECT COUNT(*) FROM order_fact o JOIN warehouses w USING(warehouse_id) WHERE o.region_id!=w.region_id').fetchone()[0],
        'reported_delivery_without_record': c.execute('SELECT COUNT(*) FROM order_fact WHERE delivery_id IS NULL AND delivered_cases>0').fetchone()[0],
        'build_seconds': round(time.monotonic()-t,2),
    }
    c.executemany('INSERT INTO metadata VALUES (?,?)', [(k,json.dumps(v)) for k,v in meta.items()])
    c.commit()
    c.close()
    temp.replace(dest)
    return dest
