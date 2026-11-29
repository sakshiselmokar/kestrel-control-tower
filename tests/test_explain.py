from pathlib import Path
import tempfile
import unittest
import test_commercial as commercial
from test_commercial import Snapshot
from test_external import invoice
from app.explain import metric_detail
from app.source_pages import source_page


class ExplanationTests(unittest.TestCase):
    def setUp(self):commercial.CommercialTests.setUp(self)

    def test_service_explanation_uses_the_same_full_selection(self):
        d=metric_detail(self.a,None,self.f,{'metric':'case_fill'})
        self.assertAlmostEqual(d['value'],2.25/4.25)
        self.assertEqual([o['value'] for o in d['operands']],[2.25,4.25])
        self.assertEqual(d['sections'][0]['total'],4)
        self.assertEqual(len(d['sections'][0]['rows']),4)
        self.assertIn('orders',d['source_tables'])

    def test_order_trace_preserves_mixed_uom(self):
        d=metric_detail(self.a,None,self.f,{'metric':'order','order':1})
        self.assertEqual(d['value'],.5)
        lines=d['sections'][0]['rows']
        self.assertEqual([r['case_pack_at_order'] for r in lines],[12,24])
        self.assertEqual(lines[0]['delivered_eaches'],12)
        checks={r['check']:r['value'] for r in d['sections'][1]['rows']}
        self.assertEqual(checks['Passes strict OTIF'],'No')

    def test_credit_ratio_and_status_evidence(self):
        d=metric_detail(self.a,None,self.f,{'metric':'credit_ratio'})
        self.assertAlmostEqual(d['value'],100/300)
        self.assertEqual([r['value'] for r in d['operands']],[100,300])
        self.assertEqual(d['sections'][0]['total'],1)
        self.assertEqual(d['sections'][0]['rows'][0]['return_qty'],-1)
        pending=metric_detail(self.a,None,self.f,{'metric':'pending_credits'})
        self.assertEqual(pending['value'],900)

    def test_batch_arithmetic_and_unknown_snapshot(self):
        d=metric_detail(self.a,None,self.f,{'metric':'inventory_batch','snapshot':1})
        self.assertEqual(d['value'],5)
        r=d['sections'][0]['rows'][0]
        self.assertEqual(r['raw_available_cases']-r['damaged_cases']-r['blocked_cases'],5)
        early={'from':'2026-01-01','to':'2026-01-01'}
        self.assertIsNone(self.a.cold(early)['near_expiry_totals']['cases'])
        self.assertIsNone(metric_detail(self.a,None,early,{'metric':'near_expiry'})['value'])
        with self.assertRaises(ValueError):metric_detail(self.a,None,self.f,{'metric':'inventory_batch','snapshot':9999})

    def test_chilled_rate_is_not_a_rate_per_order_line(self):
        d=metric_detail(self.a,None,self.f,{'metric':'excursions_per_100'})
        self.assertEqual(d['value'],50)
        self.assertEqual([o['value'] for o in d['operands']],[1,2])

    def test_freight_trace_has_original_paise_and_the_denominator(self):
        ext=Snapshot(freight={'records':[invoice()],'complete':True})
        d=metric_detail(self.a,ext,self.f,{'metric':'freight_per_case'})
        self.assertAlmostEqual(d['value'],100/2.25)
        self.assertEqual([r['value'] for r in d['operands']],[100,2.25])
        self.assertEqual(d['sections'][1]['total'],3)
        raw=metric_detail(self.a,ext,self.f,{'metric':'invoice','invoice':'FI-1'})
        self.assertEqual(raw['value'],100)
        self.assertEqual(raw['operands'][0]['value'],10000)

    def test_price_gap_has_historical_mrp_and_candidate_offers(self):
        row={'listing_id':'1','title':'Juice 200ml','pack':'200 ml','category':'Beverages','city':'Mumbai',
            'retailer':'Shop','price':80,'in_stock':True,'last_seen':'2026-06-28','path':'/product/1.html'}
        ext=Snapshot(prices={'records':[row],'complete':True})
        d=metric_detail(self.a,ext,self.f,{'metric':'price_gap','sku':'SKU1'})
        self.assertEqual(d['value'],.125)
        self.assertEqual([r['value'] for r in d['operands']],[90,80,1])
        self.assertEqual(d['sections'][0]['rows'][0]['selection'],'Eligible')

    def test_month_trace_preserves_original_due_cutoff(self):
        d=metric_detail(self.a,None,self.f,{'metric':'case_fill','dimension':'month','id':'2026-06'})
        self.assertAlmostEqual(d['value'],2.25/4.25)
        self.assertIn('cutoff remains 2026-06-30',d['basis'])
        self.assertNotIn('comparison',d)

    def test_quality_scope_is_entire_extract_not_selected_period(self):
        d=metric_detail(self.a,None,self.f,{'metric':'quality','kind':'negative_returns'})
        self.assertEqual(d['value'],1)
        self.assertEqual(d['sections'][0]['rows'][0]['return_qty'],-1)
        self.assertEqual(d['filters']['from'],'2026-01-01')


class SourcePageTests(unittest.TestCase):
    def test_missing_detail_is_honest_fallback_with_original_card(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);page=root/'city/bengaluru';page.mkdir(parents=True)
            (page/'PAGINATION.txt').write_text('Pages after 1 are served at index_p{N}.html')
            (page/'index_p2.html').write_text('<div data-listing-id="1"><span data-price-paise="8000">Price on card</span></div>')
            row={'listing_id':'1','title':'Juice','retailer':'Shop','city':'Bengaluru','pack':'200 ml',
                'last_seen':'2026-06-28','price':80,'in_stock':True,'page':'/city/bengaluru/index.html?p=2'}
            text=source_page(root,'product/1.html','',{'records':[row]})
            self.assertIn('missing this product',text)
            self.assertIn('₹80.00',text)
            self.assertIn('8000',text)
            self.assertIn('index.html?p=2#listing-1',text)
            original=source_page(root,'city/bengaluru/index.html','p=2',{'records':[row]})
            self.assertIn('id="listing-1"',original)
            with self.assertRaises(ValueError):source_page(root,'../private.html','',{'records':[]})
            with self.assertRaises(ValueError):source_page(root,'internal/private.html','',{'records':[]})
