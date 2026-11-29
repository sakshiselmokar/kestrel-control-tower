import hashlib
from pathlib import Path
import tempfile
import unittest
from fixture import create_fixture
from app.store import prepare,connect
from app.analytics import Analytics
from app.questions import answer


class AnalyticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.source=Path(cls.temp.name)/'source.db'
        create_fixture(cls.source)
        cls.before=hashlib.sha256(cls.source.read_bytes()).hexdigest()
        cls.report=prepare(cls.source,Path(cls.temp.name)/'cache')
        cls.a=Analytics(cls.report)
        # Source max order date is June 9; expand the fixture reporting anchor
        # to reflect extraction through June 30, independently of order arrivals.
        cls.a.meta['as_of']='2026-06-30'
        cls.a.meta['data_start']='2026-01-01'
        cls.f=cls.a.filters({'from':'2026-06-01','to':'2026-06-30'})

    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def test_fill_rate_is_weighted_not_average_of_lines(self):
        s=self.a.overview(self.f)['summary']
        # Orders 1,2,5,7: ordered cases 2+.25+1+1; delivered 1+.25+0+1.
        self.assertEqual(s['orders'],4)
        self.assertAlmostEqual(s['ordered_cases'],4.25)
        self.assertAlmostEqual(s['delivered_cases'],2.25)
        self.assertAlmostEqual(s['case_fill'],2.25/4.25)
        self.assertAlmostEqual(s['each_fill'],30/66)

    def test_otif_requires_full_and_on_time_and_missing_fails(self):
        s=self.a.overview(self.f)['summary']
        self.assertEqual(s['otif_orders'],1)
        self.assertEqual(s['otif'],.25)
        self.assertEqual(s['missing_delivery'],1)

    def test_returns_no_fanout_and_approved_only(self):
        s=self.a.overview(self.f)['summary']
        self.assertEqual(s['approved_credits'],100)
        self.assertEqual(s['pending_credits'],900)
        self.assertEqual(s['dispatch_value'],300)
        categories=self.a.returns(self.f)['categories']
        self.assertEqual(categories[0]['leading_reason'],'Cold-chain breach')
        self.assertEqual(categories[0]['value'],100)

    def test_chilled_delivery_counted_once_and_snapshot_not_summed(self):
        d=self.a.cold(self.f)
        self.assertEqual(d['monthly'][0]['deliveries'],2)
        self.assertEqual(d['monthly'][0]['excursions'],1)
        self.assertEqual(d['monthly'][0]['per_100'],50)
        self.assertEqual(d['near_expiry_totals']['cases'],5)
        self.assertEqual(d['cold_credits'],100)

    def test_source_stays_unchanged_and_reporting_is_read_only(self):
        self.assertEqual(self.before,hashlib.sha256(self.source.read_bytes()).hexdigest())
        c=connect(self.report)
        with self.assertRaises(Exception):c.execute('DELETE FROM order_fact')
        c.close()

    def test_question_scope_and_filters(self):
        d=answer(self.a,'Show case fill rate by warehouse in West',self.f)
        self.assertTrue(d['supported']);self.assertEqual(d['filters']['region'],1)
        self.assertEqual(d['rows'][0]['name'],'Test DC')
        self.assertFalse(answer(self.a,'Show freight cost by warehouse',self.f)['supported'])
        self.assertFalse(answer(self.a,'Predict next month profit',self.f)['supported'])
        self.assertFalse(answer(self.a,'Show fill rate by category',self.f)['supported'])
        self.assertFalse(answer(self.a,'DROP TABLE orders',self.f)['supported'])
        self.assertFalse(answer(self.a,'Show routes more than 30 minutes late',self.f)['supported'])
        self.assertFalse(answer(self.a,'Show routes with 20% of deliveries late',self.f)['supported'])
        self.assertFalse(answer(self.a,'Show returns and fill rate',self.f)['supported'])

    def test_fiscal_and_month_queries(self):
        d=answer(self.a,'Which five outlets had the lowest case fill rate last month?',self.f)
        self.assertEqual(d['filters']['from'],'2026-05-01')
        self.assertEqual(d['filters']['to'],'2026-05-31')
        self.assertEqual(d['rows'],[])

    def test_discontinued_filter_uses_order_date(self):
        d=self.a.discontinued(self.f)
        self.assertTrue(d)
        self.assertTrue(all(r['order_date']>r['discontinued_date'] for r in d))

    def test_bad_filter_is_rejected(self):
        for f in [{'from':'2026-07-01','to':'2026-06-30'},{'channel':'INVALID'},{'region':'999'}]:
            with self.assertRaises(ValueError):self.a.filters(f)

    def test_multiple_delivery_grain_is_rejected_before_fanout(self):
        import sqlite3
        other=Path(self.temp.name)/'bad-grain.db'
        create_fixture(other)
        with sqlite3.connect(other) as c:
            c.execute('INSERT INTO deliveries SELECT 99,order_id,dispatch_datetime,planned_arrival,actual_arrival,delay_minutes,temperature_excursion_flag,telematics_vendor FROM deliveries WHERE delivery_id=1')
        with self.assertRaisesRegex(ValueError,'Multiple delivery'):
            prepare(other,Path(self.temp.name)/'bad-cache')

    def test_named_month_and_ambiguous_region(self):
        d=answer(self.a,'Show OTIF by region for June 2026',self.f)
        self.assertEqual(d['filters']['from'],'2026-06-01')
        self.assertEqual(d['filters']['to'],'2026-06-30')
        d=answer(self.a,'Show returns for Dairy',self.f)
        self.assertEqual(d['filters']['category'],'Dairy')
        self.assertEqual(d['rows'][0]['value'],100)
