"""Read permitted source pages, with honest fallback for absent export details."""
from html import escape
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
import re


def source_page(root,relative,query,snapshot):
    root=Path(root).resolve();file=(root/relative).resolve()
    if not file.is_relative_to(root) or file.suffix!='.html':raise ValueError('Source page not permitted.')
    if file.relative_to(root).parts[0] in ('internal','admin'):raise ValueError('This source path is disallowed by robots.txt.')
    params=parse_qs(query)
    if params.get('p'):
        page=params['p'][0];note=file.parent/'PAGINATION.txt'
        if not page.isdigit() or not note.exists() or 'index_p{N}.html' not in note.read_text():raise ValueError('Unknown exported page.')
        if int(page)>1:file=file.with_name('index_p'+str(int(page))+'.html')
    if file.exists():
        text=file.read_text().replace('href="/','href="/sources/pricing/')
        return re.sub(r'data-listing-id="(\d+)"',r'id="listing-\1" data-listing-id="\1"',text)
    match=re.fullmatch(r'product/(\d+)\.html',relative)
    listing=next((r for r in (snapshot or {}).get('records',[]) if match and r['listing_id']==match[1]),None)
    if not listing:raise ValueError('Source page not found in the supplied export.')
    page=listing['page'];parts=urlsplit(page);original=(root/parts.path.lstrip('/')).resolve()
    export_page=parse_qs(parts.query).get('p',['1'])[0]
    if int(export_page)>1:original=original.with_name('index_p'+export_page+'.html')
    raw=original.read_text();start=raw.find('data-listing-id="'+listing['listing_id']+'"')
    end=raw.find('data-listing-id=',start+20)
    fragment=raw[start:end] if end>=0 else raw[start:]
    citation='/sources/pricing'+page+'#listing-'+listing['listing_id']
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Original listing evidence | BazaarPulse</title><style>body{{font:16px/1.8 system-ui;color:#263b56;background:#f4f7fb;margin:0;padding:40px}}main{{max-width:850px;margin:auto;background:white;border:1px solid #dae4f2;border-radius:12px;padding:32px}}.notice{{background:#fff7e7;padding:16px;border-radius:6px}}dt{{color:#798ba3}}dd{{margin:0 0 15px;font-weight:550}}pre{{white-space:pre-wrap;word-break:break-word;background:#f3f6fa;padding:20px;font-size:13px}}a{{color:#4268e7}}</style><main>
    <p>BAZAARPULSE / SOURCE EVIDENCE</p><h1>{escape(listing['title'])}</h1>
    <p class="notice">The supplied export is missing this product’s detail page. This is a clearly labeled fallback from the original city listing card; the price has not been invented or substituted.</p>
    <dl><dt>Observed retailer price</dt><dd>₹{listing['price']:.2f}</dd><dt>Retailer / city / pack</dt><dd>{escape(listing['retailer'])} / {escape(listing['city'])} / {escape(listing['pack'])}</dd><dt>Last observed / stock status</dt><dd>{escape(str(listing['last_seen']))} / {'In stock' if listing['in_stock'] else 'Out of stock'}</dd></dl>
    <p><a href="{escape(citation,quote=True)}">Open the original city listing card</a></p>
    <details><summary>Inspect original exported HTML</summary><pre>{escape(fragment)}</pre></details></main></html>'''
