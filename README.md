# Kestrel · Supply Chain Control Tower

A local operations dashboard for the Kestrel FDE assignment. Python 3.12+, a modern browser, no account or API key required. No third-party Python packages.

## Run from a clean checkout

Supply the original assignment database (not committed), and run from the repository root:

```bash
python3 run.py --db /absolute/path/to/FDE_Assignment_Pack_Kestrel_v1.1/data/kestrel_ops.db
```

Open http://127.0.0.1:8787. A relative path works too:

```bash
python3 run.py --db ../FDE_Assignment_Pack_Kestrel_v1.1/data/kestrel_ops.db
```

Quote paths containing spaces. First startup builds a disposable reporting cache; the source is opened read-only. Stop with Ctrl+C. Use `--port 8788` if the default port is occupied. Use `--cache-dir /tmp/kestrel-fresh` for a fresh cache. No internet, package installation, environment file, frontend build or cloud account is needed. Python's standard `sqlite3` module must be enabled; current CPython distributions include it.

## Try the workflow

1. Open **Overview**. Fiscal Q1 (April–June 2026) is selected on the front page. See case fill, each fill, strict order-level OTIF, approved credits and chilled excursions.
2. Compare regional rates and warehouse shortage volumes. Open **View orders** or a warehouse name to inspect source evidence.
3. Choose a region, warehouse, channel or reporting period. Filters are views, not a security boundary.
4. In **Service performance**, group by region, warehouse, route or outlet. Sort by either unit's fill rate, OTIF or shortage volume. Search visible results and export CSV.
5. Open **Cold chain** for monthly excursions, approved RT06 credits and the latest inventory snapshot's near-expiry saleable stock.
6. Open **Returns & credits** to separate approved, pending and rejected values and inspect category/reason contributions.
7. Open **Ask operations**. Answers include the resolved period, filters, method and supporting records. Try:

```text
Which five outlets had the lowest case fill rate last month?
What was OTIF by region for the last complete quarter?
Which categories drive the largest value of returns?
Temperature excursions per hundred chilled deliveries by month
Which routes are more than two hours late on more than one delivery in ten?
Why did fill rate drop in the West last week?
Which outlets ordered a discontinued SKU after its discontinuation date?
Show near-expiry stock by warehouse
Show returns for Dairy in June 2026
```

The interpreter supports metric families and common phrasing, ISO date ranges, full month names plus year, Q1, last month/week/complete quarter, region names, warehouse names/codes and specific `RT...`/`OUT...` codes. Explicit question constraints override the selected filters. It has **no conversational memory**. The implemented late-route question uses the documented >120-minute / >10% definition. Unsupported metrics and category/SKU service grouping receive a scope explanation. This is **not unrestricted ask-anything or an LLM**: arbitrary phrasing, compound requests, customized lateness thresholds and comparative entity questions may need rephrasing. Inspect the interpreted filters before acting.

## Requirement coverage

| Client concern | Implemented choice |
|---|---|
| Service, worst performers, regional views | Both unit systems, OTIF, all four grouping levels, shortage prioritization and order evidence |
| Cold chain | Chilled-delivery excursion rates; near-expiry saleable cases; approved cold-chain credits |
| Money | Approved credit / dispatch-value activity ratio and category/reason breakdown; actual freight/carrier analysis deferred |
| Price position | Deferred; no potentially misleading price-gap figure |
| Plain-English questions | Bounded local interpreter with filters, method, records and explicit limits |
| Q1 and setup | Fiscal Q1 on opening; one Python command; read-only supplied database |

Freight and pricing are deliberate exclusions, not hidden unfinished integrations. Freight needs the partner invoice API, retry/cursor handling, conversion from paise and period reconciliation. The driver-entered fuel field is not billed freight. Pricing needs verified product/pack matches and stock/freshness checks before comparing current MRP to observed prices. No external site has been scraped. Weather and holiday enrichment are excluded.

## Definitions and assumptions

The metric guide is accessible from every screen and in **Data & definitions**:

- Service is an **order-date cohort** due by period end, using currently ACTIVE outlets and excluding deleted/test outlets and cancelled orders. Due OPEN orders remain. Closed outlets are excluded even for historical periods; historical eligibility needs an as-of master.
- Fill rates divide aggregate delivered quantities by aggregate ordered quantities using `case_pack_at_order`. They do not average row percentages or mix eaches with cases. Invalid quantity orders are excluded and counted.
- OTIF requires **every line** in full and normalized actual arrival <= planned arrival, with no grace. Missing delivery fails OTIF. The supplied pack has one delivery per order; another grain is rejected rather than causing silent double counting.
- Credits use `return_date`, APPROVED status and supplied credit value. Pending/rejected values are separate. Return quantities use absolute magnitude. Reason codes are interpreted by `RT01`–`RT06` prefix, not the shortened dictionary descriptions.
- Dispatch value uses actual dispatch date and delivered quantity × order-line unit price × (1 − discount), excluding tax. Credits and dispatch are **period activity**, not matched cohorts. Credits do not equal net economic loss.
- Stock uses the latest snapshot on/before period end, never a sum of weekly snapshots. Saleable cases = max(0, available − damaged − blocked); near expiry means 0–30 days from the snapshot. Channel does not apply to inventory. Already expired stock is not called near-expiry stock.
- Chilled means a delivery containing at least one `is_chilled=1` line, counted once. Some Frozen products lack this flag; temperature-band coverage needs validation.
- Default fiscal Q1 is 1 April–30 June 2026, FY 2026–27. Relative questions anchor to 30 June 2026 and show exact dates. Equal-length comparisons are not always previous calendar quarters. Current master prices are not used for historical transaction values.
- Original IDs are retained; duplicate GST groups are flagged, not merged. Order-time route/warehouse/region assignments are used, rather than current outlet assignments.

## Findings in the supplied data

Verified against the supplied v1.1 pack (observations, not hardcoded dashboard values):

- 83,671 orders and 511,516 lines; three named/code-identified test outlets.
- 67,211 deliveries disagree with supplied `delay_minutes` by more than one minute. Reporting derives lateness from both timestamp formats instead.
- 900 negative return quantities; two duplicate GST groups.
- **Zero** header/line-sum mismatches at ₹1 tolerance, despite the dictionary warning.
- Strict Q1 OTIF is 0% because no eligible order has every line fully delivered. The independent fixture includes a true on-time/full order and verifies it passes; the result is not forced to zero.

Treat anomalies as findings to confirm with the client, not permission to silently repair the source.

## Validation

```bash
python3 -m unittest discover -s tests -v
```

Tests create a small independent source database; assessment data is not needed. They check mixed UOM/historical packs, weighted fill, OTIF/missing deliveries, eligibility exclusions, credit status/fan-out, timestamps/timezones, periods, snapshot selection, damaged/blocked stock, read-only preservation, question scope and delivery-grain rejection.

Optional JavaScript syntax check (Node.js is not needed to run the app):

```bash
node --check app/static/app.js
```

## Structure and limits

```text
run.py                 Local HTTP server and validated endpoints
app/store.py           Read-only extraction and disposable reporting facts
app/metrics.py         Units, timestamps and period helpers
app/analytics.py       Shared calculations used by UI and questions
app/questions.py       Bounded intent-to-analytics mapping; no generated SQL
app/static/            Buildless HTML/CSS/JavaScript dashboard
tests/                 Hand-checkable fixtures and assertions
```

No runtime dependencies or credentials. Indexed facts avoid raw multi-table joins for every screen; overview responses have a bounded in-process cache. Requests open separate read-only connections. The original DB, cache, assessment pack and contact data are not committed.

This is a local review tool, not a production multi-tenant service. It binds to loopback and has no authentication. At 100× volume, cache creation and scan-heavy aggregations break first. Next: incremental ingestion, preaggregates, a managed analytical store, SSO/roles, reconciliation, monitoring and a broader evaluated question planner. Cache identity uses source path/size/mtime, not a full file hash; it is a startup snapshot, not a live feed. See the one-page `DECISIONS.md`.

## Submission

Submit the repository URL, with code, README and `DECISIONS.md`. The evaluator supplies the DB via `--db`. Do not commit the assessment DB or generated cache. Development commits record scope, implementation and validation separately. No submission form is filled automatically.
