"""Small hand-checkable source; no assessment data required for tests."""
import sqlite3

SCHEMA = '''
CREATE TABLE regions(region_id INTEGER,region_name TEXT);
CREATE TABLE warehouses(warehouse_id INTEGER,warehouse_code TEXT,warehouse_name TEXT,region_id INTEGER);
CREATE TABLE routes(route_id INTEGER,route_code TEXT,route_name TEXT);
CREATE TABLE outlets(outlet_id INTEGER,outlet_code TEXT,outlet_name TEXT,status TEXT,is_deleted INTEGER,closed_date TEXT,city TEXT,region_id INTEGER,gst_number TEXT);
CREATE TABLE products(product_id INTEGER,sku_code TEXT,product_name TEXT,brand TEXT,category TEXT,subcategory TEXT,pack_size_value REAL,pack_size_uom TEXT,case_pack INTEGER,mrp_inr REAL,discontinued_date TEXT,is_chilled INTEGER,storage_temp_band TEXT);
CREATE TABLE orders(order_id INTEGER,order_number TEXT,order_date TEXT,requested_delivery_date TEXT,order_status TEXT,channel TEXT,region_id INTEGER,warehouse_id INTEGER,route_id INTEGER,outlet_id INTEGER,source_system TEXT,order_value_gross_inr REAL);
CREATE TABLE order_lines(order_line_id INTEGER,order_id INTEGER,product_id INTEGER,qty_uom TEXT,case_pack_at_order INTEGER,ordered_qty REAL,delivered_qty REAL,short_reason_code TEXT,line_value_inr REAL,unit_price_inr REAL,line_discount_pct REAL);
CREATE TABLE deliveries(delivery_id INTEGER,order_id INTEGER,dispatch_datetime TEXT,planned_arrival TEXT,actual_arrival TEXT,delay_minutes INTEGER,temperature_excursion_flag INTEGER,telematics_vendor TEXT);
CREATE TABLE returns_credit_notes(return_id INTEGER,order_id INTEGER,order_line_id INTEGER,return_date TEXT,return_reason_code TEXT,status TEXT,return_qty REAL,credit_note_value_inr REAL,disposition TEXT,qty_uom TEXT);
CREATE TABLE inventory_snapshots(snapshot_id INTEGER,snapshot_date TEXT,warehouse_id INTEGER,product_id INTEGER,batch_id TEXT,on_hand_cases REAL,on_hand_eaches REAL,allocated_cases REAL,available_cases REAL,days_of_cover REAL,expiry_date TEXT,ageing_bucket TEXT,damaged_cases REAL,blocked_cases REAL,storage_temp_celsius REAL);
'''


def create_fixture(path):
    c=sqlite3.connect(path)
    c.executescript(SCHEMA)
    c.execute("INSERT INTO regions VALUES(1,'West')")
    c.execute("INSERT INTO warehouses VALUES(1,'WH01','Test DC',1)")
    c.execute("INSERT INTO routes VALUES(1,'RT0001','Route 1')")
    c.executemany('INSERT INTO outlets VALUES(?,?,?,?,?,?,?,?,?)',[
        (1,'OUT00001','Real Store','ACTIVE',0,None,'Mumbai',1,'GST-A'),
        (2,'TST00001','ZZ_TEST_OUTLET','ACTIVE',0,None,'Mumbai',1,'GST-B'),
        (3,'OUT00003','Closed Store','CLOSED',0,'2026-01-01','Mumbai',1,'GST-C')])
    c.executemany('INSERT INTO products VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',[
        (1,'SKU1','Juice','Brand','Beverages','Juice',200,'ML',99,100,None,0,'AMBIENT'),
        (2,'SKU2','Yogurt','Brand','Dairy','Yogurt',100,'G',99,100,'2026-05-01',1,'CHILLED')])
    # One mixed-pack partially filled order; one late fully filled order;
    # test/cancelled/closed exclusions; open due; future due; one on-time full order.
    specs=[(1,1,'PARTIAL','2026-06-10'),(2,1,'DELIVERED','2026-06-10'),
           (3,2,'DELIVERED','2026-06-10'),(4,1,'CANCELLED','2026-06-10'),
           (5,1,'OPEN','2026-06-10'),(6,1,'OPEN','2026-07-02'),
           (7,1,'DELIVERED','2026-06-10'),(8,3,'DELIVERED','2026-06-10')]
    for order,outlet,status,due in specs:
        c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            (order,f'SO-{order}','2026-06-09',due,status,'MT',1,1,1,outlet,'ERP_WEB',100))
    lines=[(1,1,1,'CASE',12,1,1,None,120,120,0),
           (2,1,2,'CASE',24,1,0,'SH01_STOCKOUT',240,240,0),
           (3,2,2,'EACH',24,6,6,None,60,10,0)]
    for i in range(3,9):
        lines.append((i+1,i,1,'CASE',12,1,0 if i in (4,5,6) else 1,'SH01_STOCKOUT',120,120,0))
    c.executemany('INSERT INTO order_lines VALUES(?,?,?,?,?,?,?,?,?,?,?)',lines)
    for i in (1,2,3,7,8):
        c.execute('INSERT INTO deliveries VALUES(?,?,?,?,?,?,?,?)',
            (i,i,'2026-06-10 08:00:00','2026-06-10 09:00:00',
             '10-Jun-2026 10:00 AM' if i==2 else '2026-06-10 08:50:00',-20,1 if i==1 else 0,'B' if i==2 else 'A'))
    c.executemany('INSERT INTO returns_credit_notes VALUES(?,?,?,?,?,?,?,?,?,?)',[
        (1,1,2,'2026-06-15','RT06_COLD_CHAIN_BREACH','APPROVED',-1,100,'SCRAP','CASE'),
        (2,1,2,'2026-06-15','RT01_NEAR_EXPIRY','PENDING',1,900,'SCRAP','CASE'),
        (3,1,2,'2026-06-15','RT01_NEAR_EXPIRY','REJECTED',1,800,'SCRAP','CASE')])
    c.executemany('INSERT INTO inventory_snapshots VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',[
        (1,'2026-06-29',1,2,'B1',10,240,2,8,5,'2026-07-10','0-30',1,2,4),
        (2,'2026-06-29',1,2,'B2',10,240,2,8,5,'2026-06-20','0-30',0,0,4),
        (3,'2026-06-22',1,2,'B3',100,2400,0,100,5,'2026-07-10','0-30',0,0,4)])
    c.commit();c.close()
