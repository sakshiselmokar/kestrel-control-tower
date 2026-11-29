import io
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError
from app.external import fetch_invoices,parse_listings,crawl_snapshot
from app.commercial import identity,pack_key,match_listing


def invoice(i='FI-1'):
    return {'invoice_id':i,'warehouse_code':'WH01','route_code':'RT0001','carrier_id':'CR1','carrier_name':'Carrier',
        'invoice_date':'2026-06-11','service_date':'2026-06-10','amount':10000,'status':'PAID','currency':'INR',
        'created_at_utc':'2026-06-10T20:00:00Z'}


class IngestionTests(unittest.TestCase):
    def test_retries_and_complete_pagination(self):
        events=[HTTPError('http://local',429,'retry',{'Retry-After':'2'},None),
            {'data':[invoice()],'next_cursor':'cur_1'},
            HTTPError('http://local',503,'unavailable',{},None),
            {'data':[invoice('FI-2')],'next_cursor':None}]
        sleeps=[];urls=[]
        def opener(req,timeout):
            urls.append(req.full_url);item=events.pop(0)
            if isinstance(item,Exception):raise item
            return io.BytesIO(json.dumps(item).encode())
        result=fetch_invoices('http://127.0.0.1:8088','synthetic-test',opener=opener,sleep=sleeps.append)
        self.assertTrue(result['complete']);self.assertEqual(len(result['records']),2)
        self.assertEqual(result['pages'],2);self.assertEqual(result['retries'],2)
        self.assertEqual(sleeps,[2,1]);self.assertIn('cursor=cur_1',urls[-1])
        self.assertEqual(result['records'][0]['created_at_ist'],'2026-06-11 01:30:00')

    def test_repeated_cursor_rejected(self):
        def opener(req,timeout):return io.BytesIO(json.dumps({'data':[invoice()],'next_cursor':'cur_1'}).encode())
        with self.assertRaisesRegex(ValueError,'cursor'):
            fetch_invoices('http://127.0.0.1:8088','test',opener=opener)

    def test_no_external_scrape_or_api_destination(self):
        with self.assertRaises(ValueError):fetch_invoices('https://example.com','test')

    def test_four_city_price_formats(self):
        for price in ['<span class="price">₹123.45</span>','<div class="amt"><em>Rs.</em>123.45<small>incl. taxes</small></div>',
            '<span class="pricing-block" data-price-paise="12345">Price on card</span>','<b class="sellingPrice">INR 123.45</b>']:
            html='<div class="card product-item" data-listing-id="1"><a href="/product/1.html"><strong>Brand Juice 200ml</strong></a><div class="muted">Retailer · 200 ml · Beverages</div>'+price+'<div class="muted">MRP ₹150 · In stock</div><div class="muted">Last seen: 2026-06-28</div></div>'
            records,_=parse_listings(html,'Mumbai','/city/mumbai/page/1.html')
            self.assertEqual(records[0]['price'],123.45);self.assertTrue(records[0]['in_stock'])

    def test_exact_matching_and_ambiguous_pack_exclusion(self):
        p={'category':'Beverages','product_id':1}
        index={(identity('Kestrel Select Juice 200ml'),pack_key(200,'ML')):[p]}
        row={'title':'Pack of 1 Kestrel Sel. Juice 200ML (New)','pack':'200 ml','category':'Beverages'}
        self.assertEqual(match_listing(row,index)[0],p)
        self.assertIsNone(match_listing({**row,'title':'Combo Kestrel Sel. Juice 200ML'},index)[0])
        self.assertIsNone(match_listing({**row,'pack':'200 g'},index)[0])
        self.assertEqual(pack_key(.5,'KG'),pack_key(500,'G'))

    def test_snapshot_export_pagination_and_robots(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);city=root/'city/bengaluru';city.mkdir(parents=True)
            (root/'robots.txt').write_text('User-agent: *\nDisallow: /city/private/\nAllow: /')
            (root/'methodology.html').write_text('Last seen records observation date')
            (root/'sitemap.txt').write_text('/city/bengaluru/index.html\n/city/private/index.html')
            (city/'PAGINATION.txt').write_text('Pages after 1 are served at index_p{N}.html')
            card='<div data-listing-id="%s"><a href="/product/%s.html">Juice 200ml</a><span class="price">₹10</span><div class="muted">Retailer · 200 ml · Beverages</div><div class="muted">MRP ₹20 · In stock</div><div class="muted">Last seen: 2026-06-28</div></div>'
            (city/'index.html').write_text(card%('1','1')+'<a href="/city/bengaluru/index.html?p=2">2</a>')
            (city/'index_p2.html').write_text(card%('2','2'))
            result=crawl_snapshot(root)
            self.assertEqual(len(result['records']),2)
            self.assertEqual(result['blocked_paths'],['/city/private/index.html'])
