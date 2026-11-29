import unittest
from app.metrics import quantities,local_timestamp,delay_minutes,question_period,ratio


class MetricTests(unittest.TestCase):
    def test_cases_and_eaches_answer_different_questions(self):
        self.assertEqual(quantities(1,'CASE',12),(1,12))
        self.assertEqual(quantities(1,'CASE',24),(1,24))
        self.assertAlmostEqual(1/2,.5)
        self.assertAlmostEqual(12/36,1/3)

    def test_mixed_uom_uses_historical_pack(self):
        self.assertEqual(quantities(6,'EACH',24),(.25,6))
        self.assertEqual(quantities(1,'CASE',0),(None,None))
        self.assertEqual(quantities(1,'PALLET',12),(None,None))
        self.assertIsNone(ratio(0,0))

    def test_vendor_formats_and_timezone(self):
        self.assertEqual(local_timestamp('10-Jun-2026 10:00 AM'),'2026-06-10 10:00:00')
        self.assertEqual(local_timestamp('2026-06-09T20:00:00Z'),'2026-06-10 01:30:00')
        self.assertEqual(delay_minutes('2026-06-10 09:00:00','10-Jun-2026 10:00 AM'),60)
        self.assertIsNone(local_timestamp('not-a-date'))

    def test_fiscal_q1_and_relative_periods(self):
        fallback=('2026-04-01','2026-06-30')
        for text,expected in [('Q1',fallback),('last complete quarter',fallback),
                ('last month',('2026-05-01','2026-05-31')),
                ('last week',('2026-06-22','2026-06-28')),
                ('2026-05-02 to 2026-05-05',('2026-05-02','2026-05-05'))]:
            self.assertEqual(question_period(text,'2026-06-30',fallback),expected)
        self.assertEqual(question_period('last quarter','2026-06-15',fallback),('2026-01-01','2026-03-31'))
