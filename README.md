# Kestrel · Supply Chain Control Tower

A local operations workspace for service performance, freight, cold chain, returns and retailer price position, with OpenRouter-powered analysis. Built for the supplied Kestrel FDE assignment. Original assessment data and generated caches stay outside Git.

## One-command clean start

Requires Python 3.12+ and a modern browser. Supply the original assignment pack:

```bash
python3 start.py --pack /absolute/path/to/FDE_Assignment_Pack_Kestrel_v1.1
```

Open **http://127.0.0.1:8787**. Quote paths containing spaces. The launcher creates `.venv` and installs the two pinned dependencies needed by the supplied mock freight API. The application opens SQLite read-only, builds indexed reporting facts, starts the supplied billing API if needed and loads the price-site snapshot. Invoice ingestion continues in the background; progress and failures are visible. A complete invoice snapshot appears after the cursor walk finishes, typically a few minutes. Previously completed snapshots remain usable during refresh or an upstream failure.

No account is required for dashboard calculations, source ingestion or Local metrics. OpenRouter AI requires your API key. Package installation and AI requests need internet; subsequent dashboard/source use is local.

Alternative explicit setup:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py --pack /absolute/path/to/FDE_Assignment_Pack_Kestrel_v1.1
```

Database-only mode remains available with `python3 run.py --db /path/to/kestrel_ops.db`; sibling pack assets are detected automatically. Use `--port 8788` if occupied, `--cache-dir /tmp/kestrel-fresh` for a cold reporting cache, or `--partner-url http://127.0.0.1:8088` for an already running local API. Stop with Ctrl+C. A mock API started by this app is stopped with it; an already running API is reused.

## OpenRouter AI setup

Copy `.env.example` to `.env` and set:

```dotenv
OPENROUTER_API_KEY=your-key-here
LLM_MODEL=openai/gpt-4.1-mini
```

`.env` is gitignored. Never commit or paste a real key into source, screenshots or chat. Configuration is re-read for each request; click **Check AI setup** after adding a key, without restarting. Changing `LLM_MODEL` selects another tool-capable OpenRouter model. [OpenRouter tool-calling API](https://openrouter.ai/docs/api_reference/overview) and the [default model's supported features](https://openrouter.ai/openai/gpt-4.1-mini) document the integration.

The AI receives the question, selected filters, definitions and small entity reference lists. It calls one structured `plan_operations` tool selecting up to three allowlisted analyses. The server validates action names, dimensions, IDs, dates, limits and numeric thresholds, then Python calculates all results. No model-generated SQL is executed and no raw operational rows, DB file or contact records are sent to the provider. A previous validated plan provides follow-up context. The displayed interpretation, date windows, calculation method and evidence make the answer inspectable.

Missing keys, model errors and provider timeouts are explicit, not silently described as successful AI answers. **Local metrics** is a separately labeled, keyless interpreter with more limited language support. Responses use deterministic summaries of computed results: the model does not invent numerical prose. AI calls are bounded to one planning request with a 35-second timeout and a 2,000-token output cap.

## Walk through the app

- **Overview:** fiscal Q1 is on the front page, with fill rate in both units, strict OTIF, actual freight per case, approved credits, largest warehouse shortfalls and worst outlets.
- **Service performance:** region, warehouse, route and outlet groupings; sorting by case/each fill, OTIF or shortage; order evidence, table search and CSV export.
- **Freight & carriers:** actual PAID/PENDING billed freight, disputed exposure, warehouse period cost per case, carrier totals and invoice evidence. Refresh reads every cursor page with timeout, bounded 429/503 retry/backoff, repeated-cursor detection, duplicate validation and atomic publication. Amount is converted from paise to INR; UTC creation timestamps are normalized to IST.
- **Cold chain:** chilled excursions per hundred deliveries by dispatch month, approved RT06 credits, latest weekly snapshot and saleable stock expiring within 30 days.
- **Returns & credits:** approved, pending and rejected values, category/reason contributions, leading reasons and the approved-credit/dispatch ratio.
- **Price position:** four cities, adjustable freshness, top SKUs by delivered value, historical MRP versus lowest qualifying observed shelf price, category summary, direct source-page links and exclusion review.
- **Ask Kestrel:** AI planning or explicit Local metrics mode. Inspect the plan, filters, methods and records.
- **Data & definitions:** source coverage, actual data-quality checks and metric contracts. Region/warehouse/channel filters are views, not authorization.

Examples (AI mode supports broader phrasing, compound supported requests and follow-ups):

```text
Which five outlets had the lowest case fill rate last month?
What was OTIF by region for the last complete quarter?
Which categories drive the largest value of returns?
Temperature excursions per hundred chilled deliveries by month
Which routes are more than two hours late on more than one delivery in ten?
Why did fill rate drop in the West last week?
For our top twenty SKUs by value, compare MRP with observed prices in Mumbai.
Freight cost per delivered case by warehouse for the last quarter.
Which outlets ordered a discontinued SKU after its discontinuation date?
Show returns for Dairy in June 2026.
```

## Follow any important number

Click a KPI, underlined table value or chart month to open its calculation. The dialog shows precise operands, formula, date/scope, source warnings and the first 100 underlying records with the full matching count. Click an order again for line-level CASE/EACH conversion, or an invoice for its original paise amount. Stock and price rows explain batch arithmetic and observation eligibility. Back/close controls keep navigation predictable.

Cards are rounded; explanations show up to eight decimal places. CSV exports keep unabridged numbers, explicitly label fractions and INR, and respect the visible table search. Business IDs are not formatted as quantities. Missing stock observations are unknown, not zero. Source-quality cards are inspectable and cover the entire extract, irrespective of current filters.

See `AUDIT.md` for the independent 45,428-check reconciliation, exact Q1 reference values, source anomalies and reproduction commands. The full machine-readable report is generated under ignored `.cache/`.

## Metric judgments

- **Units:** aggregate delivered / aggregate ordered, converting each line with `case_pack_at_order`. Cases and eaches are both shown; row-level percentages are not averaged. Invalid quantity orders are excluded and counted.
- **Eligibility:** service uses order-date cohorts due by selected period end. Currently ACTIVE, non-deleted, recognizable non-test outlets; cancelled orders excluded; due OPEN orders included. Current master eligibility is a conservative operational view, not historical reconstruction. Original IDs remain; suspected duplicate GST groups are flagged, not merged.
- **OTIF:** every order line must be fully delivered, with actual arrival <= planned arrival and no grace. Missing delivery fails. Lateness comes from normalized timestamps, not the supplied delay field. A second delivery per order is rejected until split-shipment semantics are defined.
- **Credits:** supplied APPROVED monetary value by return date; pending/rejected values separate. Negative return quantities use absolute magnitude for unit analysis. Reason prefixes RT01–RT06 are interpreted despite longer source codes.
- **Dispatch value:** delivered line quantity × transaction unit price × (1 − discount), excluding tax, by actual dispatch date. Credits/dispatch is period activity, not a matched shipment-cohort return rate or net economic loss.
- **Freight:** PAID/PENDING billed amounts by service date; disputed invoices separate. Use authoritative `amount` as the billed total without adding surcharge/detention again. Warehouse per-case cost divides period invoice totals by eligible operational cases dispatched in the same period; region uses warehouse geography on both sides. This is a period aggregate proxy, not matched shipment cost. Invoices do not identify deliveries/orders; carrier cost totals are available, but carrier-level case volumes, credits and profit are not. Invoice channel/outlet/category filters are rejected; the freight screen explicitly uses all channels.
- **Inventory:** latest snapshot on/before period end, never summed across weeks. Saleable cases = max(0, available − damaged − blocked). Near expiry is 0–30 days from the snapshot, excluding already expired stock. Inventory has no channel dimension. Chilled follows the explicit product flag, which does not cover every Frozen SKU.
- **Prices:** rank SKUs by delivered line value in the selected order-date cohort. Historical MRP must have a valid price-history window at period end; missing/overlapping MRP windows yield unknown. Compare only exact normalized product/category/pack matches. Unit normalization supports G/KG and ML/L; it never equates mass and volume. Ambiguous combos/multipacks, unknown products, out-of-stock listings and observations older than 14 days by default are excluded. Gap = (MRP − observed) / observed; positive means MRP is higher. Unmatched rows remain visible, not zero-filled. Category gaps are simple means over matched top SKUs, not a market-wide index. These compare the same branded product across retailers, not unverified cross-brand substitutes.
- **Time:** fiscal Q1 is April–June 2026, FY 2026–27. Data ends 30 June; relative questions anchor to that date and show the exact window. Equal-length comparison periods are not necessarily previous calendar quarters. Current wall-clock time does not turn historical prices into live observations.

## Source extraction and boundaries

Only the supplied BazaarPulse HTML snapshot is parsed; no external price site is contacted. The crawler reads methodology, enforces robots disallows, follows permitted city pagination, deduplicates listing IDs and records missing pages. It uses the provided `PAGINATION.txt` mapping from `?p=N` to exported `index_pN.html` files. Mumbai, Delhi, Bengaluru and Chennai use different price formats, including paise attributes. This is direct offline snapshot extraction, so it produces no HTTP crawl load; a future live crawler must enforce the site's crawl delay too.

Verified in the supplied pack: 41,500 invoices across 208 API pages; 1,137 price listings across 66 pages. One live fetch encountered 29 retries and completed. With Q1/14-day freshness, six of the top twenty SKUs have a qualifying Mumbai match. These are observed results, not hardcoded counts.

Operational checks: 83,671 orders; 511,516 lines; three test outlets; 900 negative return quantities; two duplicate GST groups; 67,211 derived/supplied delay disagreements; zero header/line-sum mismatches at ₹1 tolerance. Strict Q1 OTIF is 0% because no eligible order has every line fully delivered. Independent fixtures verify a positive OTIF case; the metric is not forced to zero.

## Validation

```bash
python3 -m unittest discover -s tests -v
node --check app/static/app.js
```

Node is optional and not needed to run the app. Tests create independent tiny databases and mock HTTP/model responses, so no assessment pack, key, payment or internet is required. They cover UOM, weighted fill, OTIF, eligibility, timestamps/timezones, snapshots, credits, historical MRP, price matching/stock/freshness, four city parsers, offline pagination/robots, freight units/status/date/grain, API retry/cursor failure and rejection of unsafe/unbounded LLM plans. Mock model tests verify the full tool-plan-to-calculation path; they do not replace a live provider test with a configured key.

## Structure and production limits

```text
start.py               One-command environment setup and launch
run.py                 Local server, source lifecycle and validated endpoints
app/store.py           Read-only source and indexed reporting facts
app/analytics.py        Shared operational calculations
app/commercial.py      Freight and price analysis with explicit grain/matches
app/external.py        Resilient invoice ingestion and offline site extraction
app/assistant.py       OpenRouter tool planning, validation and execution
app/static/            Buildless responsive dashboard
tests/                 Independent fixtures and mocked integration tests
```

Local demo: no SSO or tenant authorization; default bind is loopback. Facts are a startup snapshot, keyed by source file metadata. API/price snapshots persist under ignored `.cache/`; refresh is explicit, atomically replaces completed data and retains the last good result on failure. At 100× volume, local cache construction and scan-heavy queries fail first; use incremental ingestion, aggregates and a managed analytical store. Add accounting reconciliation, reviewed product identity mapping, freshness SLAs, access control, monitoring and evaluated AI question sets. No weather/holiday causality, forecasts or automated business actions.

## Submission

Submit the repository URL with code, README and one-page `DECISIONS.md`; the evaluator supplies the pack. DBs, caches, .env, logs and the assignment pack are ignored. No HR email, GitHub publication or submission form is sent automatically.
