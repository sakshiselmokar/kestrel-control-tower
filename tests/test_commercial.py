import sqlite3
import tempfile
from pathlib import Path
import unittest
from fixture import create_fixture
from app.analytics import Analytics
from app.store import prepare
from app.commercial import freight_report,pricing_report
from test_external import invoice


class Snapshot:
    def __init__(self,**snapshots):self.snapshots=snapshots
    def get(self,name):return self.snapshots.get(name)
    def metadata(self):return {key:{'state':'ready'} for key in self.snapshots}


class CommercialTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        source=Path(self.temp.name)/'source.db';create_fixture(source)
        with sqlite3.connect(source) as c:
            c.execute('CREATE TABLE product_price_history(product_id,effective_from,effective_to,mrp_inr)')
            c.execute("INSERT INTO product_price_history VALUES(1,'2026-01-01',NULL,90)")
        self.a=Analytics(prepare(source,Path(self.temp.name)/'cache'))
        self.a.meta.update(as_of='2026-06-30',data_start='2026-01-01')
        self.f=self.a.filters({'from':'2026-06-01','to':'2026-06-30'})

    def test_freight_paise_status_date_and_no_invoice_fanout(self):
        data=[invoice(),{**invoice('FI2'),'amount':20000,'status':'PENDING'},
              {**invoice('FI3'),'amount':5000,'status':'DISPUTED'},
              {**invoice('FI4'),'service_date':'2026-05-31','amount':999999}]
        d=freight_report(self.a,Snapshot(freight={'records':data,'complete':True}),self.f)
        self.assertEqual(d['summary']['billed_inr'],300)
        self.assertEqual(d['summary']['disputed_inr'],50)
        self.assertAlmostEqual(d['summary']['delivered_cases'],2.25)
        self.assertAlmostEqual(d['summary']['cost_per_case'],300/2.25)
        self.assertNotIn('cost_per_case',d['carriers'][0])
        self.assertFalse(freight_report(self.a,Snapshot(freight={'records':data,'complete':True}),{**self.f,'channel':'MT'})['available'])

    def test_price_matching_freshness_stock_and_historical_mrp(self):
        base={'listing_id':'1','title':'Juice 200ml','pack':'200 ml','category':'Beverages','city':'Mumbai',
            'retailer':'Retailer','price':80,'in_stock':True,'last_seen':'2026-06-28','path':'/product/1.html'}
        data=[base,{**base,'listing_id':'2','price':60,'in_stock':False},
            {**base,'listing_id':'3','price':50,'last_seen':'2026-05-01'},
            {**base,'listing_id':'4','price':40,'title':'Combo Juice 200ml'}]
        d=pricing_report(self.a,Snapshot(prices={'records':data,'complete':True}),self.f)
        matched=next(r for r in d['comparisons'] if r['sku_code']=='SKU1')
        self.assertEqual(matched['mrp_inr'],90)
        self.assertEqual(matched['lowest_price_inr'],80)
        self.assertAlmostEqual(matched['gap_pct'],.125)
        self.assertEqual(d['summary']['out_of_stock'],1)
        self.assertEqual(d['summary']['stale_or_future'],1)
        self.assertEqual(d['summary']['unmatched'],1)
        self.assertIsNone(next(r for r in d['comparisons'] if r['sku_code']=='SKU2')['lowest_price_inr'])
