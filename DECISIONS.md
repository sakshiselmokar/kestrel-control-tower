# Decisions

**Outcome.** Help Operations identify service exceptions and recorded financial leakage, then inspect the evidence. Prioritize a reproducible, account-free local application over infrastructure. The supplied SQLite database is read-only; derived reporting data is disposable and excluded from Git.

**Metric contract.** Show both case and each fill rates using the order-time pack size; Operations defaults to cases. Aggregate quantities before dividing. Define OTIF and eligibility explicitly in the application, including treatment of missing delivery records. Show reporting windows and the dataset's as-of date. Default Q1 means April–June 2026 (FY 2026–27), not calendar Q1. Relative questions use the visible data anchor.

**Trust.** Preserve original business identifiers; do not silently merge suspected duplicate outlets. Use order-time region/route/warehouse assignments for history. Surface exclusions and data-quality warnings. Recorded reasons explain contributions, not proven causation. Current master prices must not be presented as historical transaction prices.

**Scope.** A regional dashboard, service drill-down, returns/cold-chain analysis, and evidence-backed questions are the core. Actual freight must come from carrier invoices, never the driver fuel field. Price comparisons must expose observation dates and pack-size matching. Weather/holiday enrichment, autonomous actions, authentication, and unrestricted generated SQL are deliberately excluded.

**Next two weeks / production limits.** Validate metric definitions with both stakeholders; add verified identity mapping, access control, incremental ingestion, reconciliation, monitoring, and query evaluation. The first scaling limit is local SQLite aggregation and refresh work; 100× data requires incremental facts/aggregates and a managed analytical store. The local region filter is a view, not authorization.
