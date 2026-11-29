# Numerical reconciliation and click-through review

Verified against the supplied v1.1 pack. This checks implementation against documented definitions; it does not certify conflicting source records or business assumptions as true.

## Independent source audit

**45,428 checks passed, zero failed**, across 22 reporting selections: Q1, May, June, all history, an empty due-order day, five regions, eight warehouses and four channels. The reference uses original SQLite rows with Decimal/Fraction arithmetic and independently parsed timestamps; it does not reuse the app's quantity or lateness calculations. It checks all four service dimensions and monthly aggregates, credits, cold chain, stock, freight and price comparisons.

Each of 1,137 extracted prices was checked against original product HTML, or its original city listing card when the detail was absent. Ingested invoice fields and coverage were checked against the supplied deterministic mock generator for all 41,500 records. Stock status, observation date, pack, retailer and city were independently checked against each original listing card. Matching and historical MRP were independently checked for all four cities at 7/14/30-day freshness. The original operational database hash was unchanged:

`23f1e55b8f992ece7bc777e1227bc9bdd5c27d24661fd23f2639d9775b44de17`

Run after the dashboard has completed both source ingestions:

```bash
.venv/bin/python scripts/audit_source.py --pack /path/to/FDE_Assignment_Pack_Kestrel_v1.1
```

Full expected/actual comparisons are written to ignored `.cache/audit-report.json`. Quantity/rate reconciliation uses an absolute tolerance of 1e-7; currency totals use half a paise (₹0.005). This accommodates binary representation at a tolerance stricter than headline display rounding. Repeating case fractions and binary floating-point values are not exact decimal accounts; the detailed view states its display precision. Individual observed prices use tighter 1e-6 tolerance. Source anomalies remain visible.

## Default Q1 reference values

| Number | Source-reconciled value |
|---|---:|
| Eligible due orders | 11,169 |
| Ordered cases | 973,004.016666… |
| Delivered cases, order-date cohort | 835,682.391666… |
| Case fill rate | 85.8868388364…% |
| Each fill rate | 85.6430688283…% |
| Cases short | 137,321.625 |
| Strict order-level OTIF | 0 / 11,169 = 0% |
| Missing delivery records in the service cohort | 235 |
| Approved credit value | ₹613,647.89 |
| Pending credit value | ₹349,701.06 |
| Rejected credit value | ₹385,454.74 |
| Dispatch value, excluding tax | ₹2,293,412,966.21275 |
| Approved credits / dispatch value | 0.02675697308075…% |
| Chilled excursions | 253 / 8,702 deliveries |
| Excursions per 100 chilled deliveries | 2.9073776143… |
| Near-expiry saleable cases | 85,831 across 242 batches |
| Inventory snapshot | 29 June 2026 |
| Non-disputed billed freight | ₹259,338,081.97 |
| Disputed freight | ₹65,041,915.48 |
| Freight denominator, dispatch-date cases | 836,062.183333… |
| Freight per dispatched case, period proxy | ₹310.1899441690… |
| Invoices selected by service date | 6,991, including disputed |
| Mumbai top-SKU price matches, age ≤14 days | 6 of 20 |
| Mumbai qualifying city listings, all catalogue SKUs | 146 of 296 |

## Findings corrected or made explicit

- Empty due-order selections returned null counters instead of zero. Counters now show zero while undefined rates remain unknown.
- No inventory observation before period end means **unknown stock**, not zero at-risk stock.
- Three absent detail pages (387, 458, 777) now open an honest fallback with original card evidence instead of a broken link. The exported query-style pagination is mapped according to `PAGINATION.txt`.
- Source orders disagree with warehouse-region geography in 65,925 rows. Service/credits use order sales region; freight/inventory use warehouse region. Both meanings are stated.
- Some source lines report delivered quantities without a delivery record. Fill uses those reported quantities; missing arrival cannot pass OTIF. This is flagged, not silently repaired.
- Each important card and table value now opens a formula, precise operands, date/scope, eligibility notes and record preview. An order opens its original units, historical pack conversion and delivery checks; invoices show original paise; stock shows the batch arithmetic; price gaps show valid MRP and candidate observations.
- Preview limits are explicit. A preview's first 100 records are never used as the total. Check/field tables are labeled as such rather than implying their rows should be summed.
- Duplicate outlet names show business codes. IDs remain identifiers; calculated values preserve fractional cases. CSVs state currency/fraction units and export the visible search results.
- A chart-month explanation preserves the original reporting window's due cutoff; it does not quietly redefine the cohort.

## Reproduction

```bash
python3 -m unittest discover -s tests -v
node --check app/static/app.js
.venv/bin/python scripts/check_local.py
```

Tests include tiny hand-checkable fixtures and mock external responses; no real LLM call is needed. Browser review covers nested calculations, back/close navigation, prices, stock, invoices, regional/group filters, empty periods and CSV behavior. OpenRouter live-provider evaluation remains separate and requires a key; numerical auditing does not require one.
