"use strict";
const $ = (s) => document.querySelector(s);
const e = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const n = (v) =>
  v == null
    ? "—"
    : Number(v).toLocaleString("en-IN", { maximumFractionDigits: 0 });
const pct = (v) => (v == null ? "—" : (v * 100).toFixed(1) + "%");
const ppct = (v) => (v == null ? "—" : (v * 100).toFixed(2) + "%");
const rupees = (v) =>
  v == null
    ? "—"
    : "₹" +
      Number(v).toLocaleString("en-IN", {
        maximumFractionDigits: 2,
        minimumFractionDigits: 2,
      });
const money = (v) =>
  v == null
    ? "—"
    : "₹" +
      (v >= 1e7
        ? (v / 1e7).toFixed(2) + " Cr"
        : v >= 1e5
          ? (v / 1e5).toFixed(2) + " L"
          : n(v));
const date = (v) =>
  v
    ? new Date(v + "T00:00:00").toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
        year: "numeric",
      })
    : "—";
const paths = {
  overview: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  service: "M4 20V4 M4 20h17 M9 16V9 M14 16V5 M19 16v-4",
  truck:
    "M2 5h12v12H2z M14 9h4l4 5v3h-8 M8 18a2 2 0 1 1-4 0a2 2 0 0 1 4 0 M20 18a2 2 0 1 1-4 0a2 2 0 0 1 4 0",
  cold: "M12 2v20 M3.3 7l17.4 10 M3.3 17L20.7 7 M9 4l3 3 3-3 M9 20l3-3 3 3 M3 10l4-1-1-4 M18 19l-1-4 4-1 M3 14l4 1-1 4 M18 5l-1 4 4 1",
  returns: "M4 7h11a6 6 0 0 1 0 12h-5 M4 7l4-4 M4 7l4 4",
  pricing: "M3 3h9l9 9-9 9-9-9z M7.5 7.5h.01",
  spark:
    "M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z M20 2v4 M18 4h4",
  shield: "M12 2l8 4v6c0 5-8 10-8 10S4 17 4 12V6z M8 12l3 3 5-6",
  database:
    "M20 5c0 2-4 3-8 3S4 7 4 5s4-3 8-3 8 1 8 3z M4 5v14c0 2 4 3 8 3s8-1 8-3V5 M4 12c0 2 4 3 8 3s8-1 8-3",
  info: "M12 8h.01 M12 11v6 M22 12a10 10 0 1 1-20 0a10 10 0 0 1 20 0",
  download: "M12 3v12 M7 10l5 5 5-5 M4 16v5h16v-5",
  refresh: "M20 8a9 9 0 1 0 1 8 M20 3v6h-6",
  clock: "M12 7v5l4 2 M22 12a10 10 0 1 1-20 0a10 10 0 0 1 20 0",
  money: "M3 5h18v14H3z M15 12a3 3 0 1 1-6 0a3 3 0 0 1 6 0 M6 8h.01 M18 16h.01",
  pin: "M19 10c0 5-7 12-7 12S5 15 5 10a7 7 0 0 1 14 0 M15 10a3 3 0 1 1-6 0a3 3 0 0 1 6 0",
};
const icon = (name) =>
  `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name] || paths.info}"/></svg>`;
const state = {
  page: "overview",
  meta: null,
  dimension: "region",
  metric: "case_fill",
  generation: 0,
  city: "Mumbai",
  age: 14,
  mode: "llm",
  lastPlan: null,
  tableMap: new Map(),
  tableId: 0,
  poll: null,
};
const pages = {
  overview: [
    "Operations overview",
    "Your supply chain, in focus. See what matters and where to act.",
  ],
  service: [
    "Service performance",
    "From regional trends to individual orders. Follow the shortfall.",
  ],
  freight: [
    "Freight & carriers",
    "Actual billed freight, warehouse unit costs, and carrier exposure.",
  ],
  cold: [
    "Cold chain",
    "Protect product quality. Find excursions and stock approaching expiry.",
  ],
  returns: [
    "Returns & credits",
    "Understand the value, status and reasons behind every recorded credit.",
  ],
  pricing: [
    "Price position",
    "Your MRP alongside observed retailer prices. Matched, dated, and transparent.",
  ],
  ask: [
    "Ask Kestrel",
    "A question is all it takes to get closer to your operational data.",
  ],
  trust: [
    "Data & definitions",
    "A clearer picture starts with knowing what is behind the numbers.",
  ],
};
function filters() {
  let from = "2026-04-01",
    to = "2026-06-30";
  const p = $("#period").value;
  if (p === "month") from = "2026-06-01";
  if (p === "previous-month") {
    from = "2026-05-01";
    to = "2026-05-31";
  }
  if (p === "all") from = state.meta.data_start;
  if (p === "custom") {
    from = $("#date-from").value;
    to = $("#date-to").value;
  }
  return {
    from,
    to,
    region: $("#region").value,
    warehouse: $("#warehouse").value,
    channel: $("#channel").value,
  };
}
async function api(path, params = {}) {
  const r = await fetch("/api/" + path + "?" + new URLSearchParams(params));
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || "This report could not be loaded.");
  return d;
}
async function post(path, data) {
  const r = await fetch("/api/" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || "The request failed.");
  return d;
}
function panel(title, subtitle, body, extra = "", cls = "") {
  return `<section class="panel ${cls}"><div class="panel-head"><div><h2>${title}</h2>${subtitle ? `<p>${subtitle}</p>` : ""}</div>${extra || ""}</div>${body}</section>`;
}
function kpi(label, value, foot, symbol = "service", change = "") {
  const metric = {
    "Case fill rate": "case_fill",
    "On time, in full": "otif",
    "Freight per case": "freight_per_case",
    "Approved credits": "approved_credits",
    "Pending credits": "pending_credits",
    "Rejected credits": "rejected_credits",
    "Credit / dispatch": "credit_ratio",
    "Chilled excursions": "excursions",
    "Excursions per 100": "excursions_per_100",
    "Near-expiry stock": "near_expiry",
    "Cold-chain credits": "cold_credits",
    "Billed freight": "billed_freight",
    "Disputed exposure": "disputed_freight",
    "Invoices in period": "freight_invoices",
    "SKUs with a match": "price_matches",
    "MRP above observed": "price_above",
    "Qualifying listings": "price_listings",
    "Outside freshness": "price_stale",
  }[label];
  const trace = e(
    JSON.stringify({
      metric,
      city: state.city,
      max_age: state.age,
      _filters: filters(),
    }),
  );
  return `<button class="kpi metric-card" data-explain="${trace}" aria-label="Explain ${e(label)}"><div class="kpi-label">${label}<span class="kpi-symbol">${icon(symbol)}</span></div><div class="kpi-value numeric">${value}</div><div class="kpi-foot">${change}${foot}</div><span class="explain-hint">View calculation & evidence</span></button>`;
}
function delta(now, prior) {
  if (now == null || prior == null)
    return '<span class="delta neutral">No comparison</span>';
  const d = (now - prior) * 100;
  return `<span class="delta ${Math.abs(d) < 0.05 ? "neutral" : d > 0 ? "good" : "bad"}">${d > 0 ? "+" : ""}${d.toFixed(1)} pp</span>`;
}
const labels = {
  name: "Name",
  id: "ID",
  orders: "Orders",
  case_fill: "Case fill",
  each_fill: "Each fill",
  otif: "OTIF",
  short_cases: "Cases short",
  delivered_cases: "Delivered cases",
  ordered_cases: "Ordered cases",
  ordered_eaches: "Ordered eaches",
  delivered_eaches: "Delivered eaches",
  late_rate: "Late deliveries",
  very_late: "Over 2h late",
  deliveries: "Deliveries",
  order_number: "Order",
  order_date: "Order date",
  requested_delivery_date: "Due date",
  outlet_name: "Outlet",
  order_status: "Status",
  delay: "Lateness (min)",
  planned_at: "Planned arrival",
  arrived_at: "Actual arrival",
  category: "Category",
  value: "Credit value",
  credits: "Credits",
  leading_reason: "Leading reason",
  return_reason_code: "Reason code",
  reason: "Reason",
  status: "Status",
  month: "Month",
  excursions: "Excursions",
  per_100: "Per 100 deliveries",
  warehouse_name: "Warehouse",
  sku_code: "SKU",
  product_name: "Product",
  batch_id: "Batch",
  expiry_date: "Expiry date",
  available_cases: "Saleable cases",
  days_left: "Days to expiry",
  discontinued_date: "Discontinued on",
  previous_short_cases: "Previous cases short",
  shortfall_change: "Shortage change",
  previous_case_fill: "Previous case fill",
  billed_inr: "Billed freight",
  disputed_inr: "Disputed value",
  invoice_count: "Invoices",
  cost_per_case: "Freight / case",
  warehouse_code: "Warehouse",
  carrier_id: "Carrier ID",
  carrier_name: "Carrier",
  returned_cases: "Returned cases",
  invoice_id: "Invoice",
  service_date: "Service date",
  invoice_date: "Invoice date",
  amount_inr: "Amount",
  mrp_inr: "Our MRP",
  lowest_price_inr: "Lowest observed",
  sales_value_inr: "Delivered value",
  gap_pct: "MRP vs observed",
  retailer: "Retailer",
  last_seen: "Last observed",
  age_days: "Age (days)",
  qualified_listings: "Listings",
  match_status: "Match status",
  source_path: "Evidence",
  title: "Listing",
  city: "City",
  price: "Price",
  exclusion: "Reason excluded",
  average_gap_pct: "Mean MRP gap",
  matched_skus: "Matched SKUs",
  late_deliveries: "Late deliveries",
};
function cell(k, v) {
  if (v == null) return '<span class="muted">—</span>';
  if (
    [
      "case_fill",
      "each_fill",
      "otif",
      "late_rate",
      "previous_case_fill",
    ].includes(k)
  )
    return `<span class="rate-cell numeric">${pct(v)}${k === "case_fill" ? `<span class="mini-track"><i style="width:${Math.min(100, v * 100)}%"></i></span>` : ""}</span>`;
  if (["gap_pct", "average_gap_pct"].includes(k))
    return `<span class="${v > 0 ? "gap-positive" : "gap-negative"}">${v > 0 ? "+" : ""}${ppct(v)}</span>`;
  if (["value", "billed_inr", "disputed_inr", "sales_value_inr"].includes(k))
    return money(v);
  if (
    [
      "cost_per_case",
      "mrp_inr",
      "lowest_price_inr",
      "amount_inr",
      "price",
    ].includes(k)
  )
    return rupees(v);
  if (k === "source_path")
    return /^\/product\/\d+\.html$/.test(v)
      ? `<a class="source-link" href="/sources/pricing${e(v)}" target="_blank" rel="noopener">View listing ↗</a>`
      : "—";
  if (["status", "order_status", "match_status"].includes(k))
    return `<span class="status ${["APPROVED", "PAID", "DELIVERED", "Exact match"].includes(v) ? "good" : ["PENDING", "PARTIAL", "No qualifying listing"].includes(v) ? "warn" : v === "DISPUTED" ? "bad" : ""}">${e(v)}</span>`;
  if (k === "per_100") return Number(v).toFixed(2);
  if (typeof v === "number") return n(v);
  return e(v);
}
function csvLabel(key, row) {
  const generic = key === "value" && (row.check || row.field);
  const name = generic ? "Value" : labels[key] || key;
  if (
    [
      "case_fill",
      "each_fill",
      "otif",
      "late_rate",
      "previous_case_fill",
      "gap_pct",
      "average_gap_pct",
    ].includes(key)
  )
    return name + " (fraction; 1=100%)";
  if (
    !generic &&
    [
      "value",
      "billed_inr",
      "disputed_inr",
      "sales_value_inr",
      "cost_per_case",
      "mrp_inr",
      "lowest_price_inr",
      "amount_inr",
      "price",
      "dispatch_value",
      "unit_price_inr",
    ].includes(key)
  )
    return name + " (INR)";
  return name;
}
function table(data, keys, dimension = null, search = false, context = {}) {
  const id = ++state.tableId;
  state.tableMap.set(
    id,
    data.map((r) => ({
      ...Object.fromEntries(keys.map((k) => [csvLabel(k, r), r[k]])),
      ...(r.code ? { "Business code": r.code } : {}),
      ...(r.snapshot_id ? { "Snapshot row ID": r.snapshot_id } : {}),
    })),
  );
  return `${search ? '<div class="panel-body"><input class="inline-input" id="table-search" placeholder="Search these results…" aria-label="Search visible results"></div>' : ""}<div class="table-wrap" data-table-id="${id}"><table><thead><tr>${keys.map((k) => `<th scope="col">${e(k === "value" && (data[0]?.check || data[0]?.field) ? "Value" : labels[k] || k)}</th>`).join("")}${dimension ? '<th scope="col">Evidence</th>' : ""}</tr></thead><tbody>${data.map((r, index) => `<tr data-row-index="${index}">${keys.map((k) => `<td>${traceCell(r, k, dimension, context)}</td>`).join("")}${dimension ? `<td>${explainLink("case_fill", "Explain & view orders", { dimension, id: r.id }, context.filters)}</td>` : ""}</tr>`).join("") || `<tr><td colspan="${keys.length + (dimension ? 1 : 0)}"><div class="empty">No qualifying records for this selection.</div></td></tr>`}</tbody></table></div><div class="table-count"><span>${n(data.length)} rows shown · Click underlined values to follow the calculation</span><button class="table-export" data-export="${id}" ${!data.length ? "disabled" : ""}>Export this table</button></div>`;
}
function bars(data, key = "case_fill", format = pct, dimension = "region") {
  const max = ["case_fill", "otif"].includes(key)
    ? 1
    : Math.max(1, ...data.map((r) => r[key] || 0));
  return `<div class="panel-body">${data.map((r) => `<div class="bar-row"><button class="bar-label" data-drill="${dimension}" data-id="${r.id}" data-name="${e(r.name)}">${e(r.name)}</button><div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, (100 * (r[key] || 0)) / max)}%"></div></div><span class="bar-num numeric">${format(r[key])}</span></div>`).join("") || '<div class="empty">No eligible orders in this selection.</div>'}</div>`;
}
function trend(data) {
  if (!data.length) return '<div class="empty">No eligible orders.</div>';
  const width = 680,
    height = 150,
    pad = 30,
    y = (v) => height - (v || 0) * (height - 12),
    x = (i) =>
      pad +
      (width - pad - 15) * (data.length === 1 ? 0.5 : i / (data.length - 1));
  const points = (k) => data.map((r, i) => `${x(i)},${y(r[k])}`).join(" ");
  return `<div class="panel-body"><svg class="trend" viewBox="0 0 ${width} ${height + 10}" role="img" aria-label="Monthly case fill and OTIF, 0–100 percent scale"><defs><linearGradient id="trend-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#7599ee" stop-opacity=".12"/><stop offset="100%" stop-color="#7599ee" stop-opacity="0"/></linearGradient></defs>${[0, 25, 50, 75, 100].map((v) => `<line x1="30" y1="${y(v / 100)}" x2="680" y2="${y(v / 100)}" stroke="#edf2f8"/><text x="0" y="${y(v / 100) + 3}" fill="#9babc1" font-size="9">${v}%</text>`).join("")}<polygon points="${x(0)},${height} ${points("case_fill")} ${x(data.length - 1)},${height}" fill="url(#trend-fill)"/><polyline points="${points("otif")}" stroke="#b9c8dd" fill="none" stroke-width="2" stroke-dasharray="4 5"/><polyline points="${points("case_fill")}" stroke="#7296ed" fill="none" stroke-width="2.5"/>${data.map((r, i) => `<circle cx="${x(i)}" cy="${y(r.case_fill)}" r="3.5" fill="#7296ed" stroke="white" stroke-width="2"><title>${e(r.name)} · Case fill ${pct(r.case_fill)} · OTIF ${pct(r.otif)}</title></circle>`).join("")}</svg><div class="axis-labels">${data.map((r) => `<button class="month-link" data-explain="${e(JSON.stringify({ metric: "case_fill", dimension: "month", id: r.id, _filters: filters() }))}">${e(new Date(r.id + "-01T00:00:00").toLocaleDateString("en-GB", { month: "short", year: data.length > 6 ? "2-digit" : undefined }))}</button>`).join("")}</div></div>`;
}
function sourceStatus(name) {
  const s = state.meta.sources?.[name] || {};
  return `<div class="source-status"><span>${s.state === "loading" ? "Syncing source…" : s.state === "error" ? e(s.error) : s.records ? n(s.records) + " records in source snapshot" : "Source not loaded"}${s.refreshed_at ? " · Synced " + e(new Date(s.refreshed_at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })) : ""}</span><button class="button" data-sync="${name}" ${s.state === "loading" ? "disabled" : ""}>${icon("refresh")}Refresh source</button></div>`;
}
function definitions() {
  return state.meta.definitions
    .map(
      ([title, text]) =>
        `<div class="definition"><h3>${e(title)}</h3><p>${e(text)}</p></div>`,
    )
    .join("");
}
async function overview(f) {
  const [d, cold, freight] = await Promise.all([
    api("overview", f),
    api("cold", f),
    api("freight", { ...f, channel: "" }),
  ]);
  const s = d.summary,
    p = d.previous;
  const excursions = cold.monthly.reduce((a, r) => a + r.excursions, 0);
  return `<div class="brief"><div><div class="eyebrow">YOUR OPERATIONS BRIEF</div><h2>${n(s.short_cases)} cases short. Here’s where to look.</h2><p>Start with the largest warehouse shortfalls, then follow the orders behind them. ${n(excursions)} chilled deliveries had temperature excursions in this period.</p></div><span class="brief-tag">${$("#period").value === "q1" ? "FISCAL Q1 · FY 2026–27" : "SELECTED PERIOD"}</span></div><div class="kpi-grid">${kpi("Case fill rate", pct(s.case_fill), `Each fill <b>${pct(s.each_fill)}</b> · ${n(s.orders)} orders`, "service", delta(s.case_fill, p?.case_fill))}${kpi("On time, in full", pct(s.otif), `${n(s.otif_orders)} of ${n(s.orders)} due orders`, "clock", delta(s.otif, p?.otif))}${kpi("Freight per case", rupees(freight.summary?.cost_per_case), "Non-disputed billed freight · all channels", "truck")}${kpi("Approved credits", money(s.approved_credits), `${ppct(s.credit_ratio)} of period dispatch value`, "money")}</div><div class="two-col">${panel("Service across regions", "Case fill rate · lowest first", bars(d.regions), '<a class="text-link" href="#service">Explore performance</a>')}${panel(
    "Your priority list",
    "Warehouses with the largest case shortfalls",
    `<div class="panel-body"><div class="attention-intro">Prioritized by volume, alongside rate and order count.</div>${d.largest_shortfalls
      .slice(0, 4)
      .map(
        (r) =>
          `<div class="attention-item"><div class="attention-left"><span class="mini-icon">${icon("pin")}</span><div><button class="text-link" data-drill="warehouse" data-id="${r.id}" data-name="${e(r.name)}">${e(r.name)}</button><p>${pct(r.case_fill)} fill · ${n(r.orders)} orders</p></div></div><div class="amount numeric">${n(r.short_cases)}<small>cases short</small></div></div>`,
      )
      .join("")}</div>`,
    '<span class="tag amber">NEEDS REVIEW</span>',
  )}</div>${panel("The service picture over time", "Monthly performance of the selected order cohort", trend(d.trend), '<div class="legend"><span>Case fill rate</span><span class="secondary">OTIF</span></div>', "wide-panel")}${panel("Outlets needing attention", "Lowest case fill · active, non-test outlets", table(d.worst_outlets, ["name", "orders", "case_fill", "each_fill", "otif", "short_cases"], "outlet"), '<a href="#service" class="text-link">Explore all outlets</a>', "wide-panel")}<div class="info-note">Compared with ${date(d.previous_period.from)}–${date(d.previous_period.to)}. ${n(s.missing_delivery)} due orders have no delivery record. ${s.full_orders === 0 ? "No eligible order is fully delivered at line level, so strict order-level OTIF is 0%." : ""} ${n(d.exclusions.not_due_orders)} not-yet-due orders are excluded. Service and credits follow the order’s sales region; freight and inventory follow the warehouse’s region. These differ in ${n(state.meta.order_warehouse_region_mismatches)} source orders. Freight includes all channels and is a period proxy.</div>`;
}
async function service(f) {
  const d = await api("service", {
    ...f,
    dimension: state.dimension,
    metric: state.metric,
  });
  return `<div class="toolbar"><div class="segmented" aria-label="Group performance">${["region", "warehouse", "route", "outlet"].map((x) => `<button data-dimension="${x}" class="${state.dimension === x ? "selected" : ""}">${x[0].toUpperCase() + x.slice(1)}</button>`).join("")}</div><label>Sort by<select id="metric">${[
    ["case_fill", "Lowest case fill"],
    ["each_fill", "Lowest each fill"],
    ["otif", "Lowest OTIF"],
    ["short_cases", "Largest shortage"],
  ]
    .map(
      ([v, t]) =>
        `<option value="${v}" ${state.metric === v ? "selected" : ""}>${t}</option>`,
    )
    .join(
      "",
    )}</select></label></div>${panel("Performance by " + state.dimension, "Both quantity systems. One shared set of definitions.", table(d, ["name", "orders", "case_fill", "each_fill", "otif", "short_cases", "delivered_cases"], state.dimension, true), '<span class="tag">' + n(d.length) + " GROUPS</span>", "wide-panel")}<div class="info-note">Quantities use the order-time case pack. OTIF requires every line in full and arrival on/before planned time. Missing deliveries fail; cancelled and not-yet-due orders are excluded. Click a number or “Explain & view orders” for its formula and supporting records.</div>`;
}
async function returnsPage(f) {
  const [d, o] = await Promise.all([api("returns", f), api("overview", f)]);
  const s = Object.fromEntries(d.statuses.map((r) => [r.status, r]));
  return `<div class="kpi-grid">${kpi("Approved credits", money(s.APPROVED?.value || 0), n(s.APPROVED?.credits || 0) + " credit-note lines", "money")}${kpi("Pending credits", money(s.PENDING?.value || 0), "Awaiting resolution · separate from approved", "clock")}${kpi("Rejected credits", money(s.REJECTED?.value || 0), "Excluded from approved value", "returns")}${kpi("Credit / dispatch", ppct(o.summary.credit_ratio), "Period activity · not matched cohorts", "pricing")}</div>${panel("Where approved credits sit", "Categories ranked by approved credit-note value", table(d.categories, ["name", "value", "credits", "leading_reason"]), '<span class="tag green">APPROVED ONLY</span>', "wide-panel")}${panel(
    "The reasons behind the credits",
    "Approved value by category and recorded reason",
    table(
      d.details.filter((r) => r.status === "APPROVED"),
      ["category", "reason", "value", "credits", "returned_cases"],
    ),
    null,
    "wide-panel",
  )}<div class="info-note">Credits use return date. Dispatch uses actual dispatch date, delivered quantities and transaction prices after discount, excluding tax. This ratio compares period activity, not matched shipment cohorts. A credit is not necessarily final economic loss.</div>`;
}
async function coldPage(f) {
  const d = await api("cold", f);
  const total = d.monthly.reduce((a, r) => a + r.deliveries, 0),
    exc = d.monthly.reduce((a, r) => a + r.excursions, 0);
  return `<div class="kpi-grid">${kpi("Chilled excursions", n(exc), n(total) + " chilled deliveries", "cold")}${kpi("Excursions per 100", total ? ((100 * exc) / total).toFixed(2) : "—", "Each chilled delivery counted once", "service")}${kpi("Near-expiry stock", n(d.near_expiry_totals.cases), d.snapshot_date ? n(d.near_expiry_totals.batches) + " batches · saleable cases" : "No inventory snapshot for this period", "clock")}${kpi("Cold-chain credits", money(d.cold_credits), "Approved RT06 · return date in period", "returns")}</div>${panel("Temperature excursions", "Chilled deliveries · grouped by dispatch month", table(d.monthly, ["month", "deliveries", "excursions", "per_100"]), '<span class="tag blue">CHILLED PRODUCTS</span>', "wide-panel")}${panel("Stock approaching expiry", "Earliest expiry first · up to 100 batches", table(d.near_expiry, ["warehouse_name", "sku_code", "product_name", "batch_id", "expiry_date", "days_left", "available_cases"]), '<span class="tag amber">NEXT 30 DAYS</span>', "wide-panel")}<div class="info-note">Snapshot: ${date(d.snapshot_date)}. Saleable cases = available minus damaged and blocked. Near expiry means 0–30 days from this snapshot, not today. Inventory has no channel dimension. Chilled follows the source flag; some Frozen SKUs are not flagged chilled.</div>`;
}
async function freightPage(f) {
  const d = await api("freight", f);
  const intro = sourceStatus("freight");
  if (!d.available)
    return (
      intro +
      panel(
        "Connect the invoice source",
        "Actual freight comes from the partner billing API.",
        `<div class="panel-body"><p class="muted">${e(d.scope_error || "The source is loading. Refresh source to retry; a complete snapshot is published only after every cursor page succeeds.")}</p></div>`,
      )
    );
  const s = d.summary;
  return (
    intro +
    `<div class="kpi-grid">${kpi("Billed freight", money(s.billed_inr), "PAID + PENDING · disputed excluded", "truck")}${kpi("Freight per case", rupees(s.cost_per_case), "Warehouse period proxy · all channels", "money")}${kpi("Disputed exposure", money(s.disputed_inr), "Shown separately · needs reconciliation", "returns")}${kpi("Invoices in period", n(s.invoice_count), "Selected by service date", "database")}</div>${panel("Warehouse freight efficiency", "Billed amount and operational cases in the same period", table(d.warehouses, ["name", "billed_inr", "delivered_cases", "cost_per_case", "disputed_inr", "invoice_count"]), '<span class="tag green">ACTUAL INVOICES</span>', "wide-panel")}${panel("Carrier cost & dispute exposure", "No invented carrier-level delivery volumes", table(d.carriers, ["name", "billed_inr", "disputed_inr", "invoice_count"]), null, "wide-panel")}${panel("Invoice evidence", "Latest 100 invoices in the selection · all billing statuses", table(d.invoices, ["invoice_id", "carrier_name", "warehouse_code", "service_date", "invoice_date", "amount_inr", "status"]), null, "wide-panel")}<div class="info-note">${e(d.method)} Region follows warehouse geography on both sides of the ratio. Invoice creation timestamps are normalized to IST; the report uses the API’s date-only service date. ${e(d.caveat)} ${s.unmatched_warehouse_invoices ? n(s.unmatched_warehouse_invoices) + " invoices have unknown warehouses." : ""}</div>`
  );
}
async function pricingPage(f) {
  const d = await api("pricing", {
    ...f,
    city: state.city,
    max_age: state.age,
  });
  const controls = `<div class="toolbar"><label>Observation city<select id="price-city">${["Mumbai", "Delhi NCR", "Bengaluru", "Chennai"].map((c) => `<option ${c === state.city ? "selected" : ""}>${c}</option>`).join("")}</select></label><label>Maximum observation age<select id="price-age">${[7, 14, 30].map((x) => `<option value="${x}" ${x === state.age ? "selected" : ""}>${x} days</option>`).join("")}</select></label></div>`;
  if (!d.available)
    return (
      controls +
      sourceStatus("prices") +
      panel(
        "Load observed retailer prices",
        "Only the supplied BazaarPulse snapshot is used.",
        '<div class="panel-body"><p class="muted">Provide --pack with the assignment directory, then refresh the source.</p></div>',
      )
    );
  const s = d.summary;
  return (
    controls +
    sourceStatus("prices") +
    `<div class="kpi-grid">${kpi("SKUs with a match", s.matched_skus + " / " + s.ranked_skus, "Top SKUs ranked by delivered value", "pricing")}${kpi("MRP above observed", n(s.above_observed), "Among matched top SKUs · same pack", "service")}${kpi("Qualifying listings", n(s.qualified_listings), "Exact match · in stock · within " + state.age + " days", "shield")}${kpi("Outside freshness", n(s.stale_or_future), "Excluded · missing, stale or future-dated", "clock")}</div>${panel("Your top SKUs, in market context", "Historical MRP as of " + date(d.as_of) + " · " + e(d.city), table(d.comparisons, ["sku_code", "product_name", "mrp_inr", "lowest_price_inr", "gap_pct", "retailer", "last_seen", "match_status", "source_path"]), '<span class="tag green">EXACT MATCHES ONLY</span>', "wide-panel")}${panel("Category price position", "Simple mean gap among matched top SKUs, not a market-wide price index", table(d.categories, ["category", "matched_skus", "average_gap_pct"]), null, "wide-panel")}${panel("Listings held out of comparison", "Up to 100 exclusions · review before widening matching rules", table(d.excluded, ["title", "retailer", "price", "last_seen", "exclusion"]), `<span class="tag">${n(s.unmatched)} UNMATCHED / AMBIGUOUS</span>`, "wide-panel")}<div class="info-note">Gap = (our MRP − lowest observed price) / lowest observed price. Positive means our MRP is higher. ${e(d.method)} ${e(d.caveat)} ${d.missing_pages.length ? n(d.missing_pages.length) + " listing pages were missing." : ""}</div>`
  );
}
function askPage() {
  const s = state.meta.assistant;
  return `<div class="assistant-hero"><div class="assistant-logo">${icon("spark")}</div><h2>What would you like to understand?</h2><p>Ask about service, cost, stock, or price position. Get an answer with the numbers and evidence behind it.</p><div class="assistant-status ${s.configured ? "" : "unconfigured"}"><i></i>OpenRouter · ${e(s.model)} · ${s.configured ? "Key configured" : "API key required for AI mode"}</div></div><form id="ask-form" class="question-form"><label class="sr-only" for="question">Ask an operations question</label><textarea id="question" placeholder="Why did fill rate change in the West last week?" maxlength="1000" required></textarea><button type="submit" class="button primary">${icon("spark")}Ask Kestrel</button></form><div class="ask-controls"><div class="segmented" aria-label="Question engine"><button data-mode="llm" class="${state.mode === "llm" ? "selected" : ""}">OpenRouter AI</button><button data-mode="local" class="${state.mode === "local" ? "selected" : ""}">Local metrics</button></div><p>AI interprets your question. Verified analytics calculate the numbers.</p><button class="text-link" data-check-ai>Check AI setup</button></div>${!s.configured ? '<div class="info-note">OpenRouter integration is ready. Add your key to the project’s local .env file as OPENROUTER_API_KEY to enable AI mode. The key stays on the server. Local metrics works without a key.</div>' : ""}<div class="examples">${state.meta.examples
    .slice(0, 10)
    .map(
      (q) =>
        `<button class="example" data-question="${e(q)}">${icon(q.toLowerCase().includes("freight") ? "truck" : q.toLowerCase().includes("price") ? "pricing" : "spark")}<span>${e(q)}</span></button>`,
    )
    .join(
      "",
    )}</div><div id="answer"></div><div class="info-note">OpenRouter selects up to three allowlisted analyses and supports follow-up questions using the previous plan. Dates and scope are shown with each result. Numbers are calculated locally; no generated SQL is executed. No contact records or raw database rows are sent to the model. Local metrics has more limited language support.</div>`;
}
function trustPage() {
  const m = state.meta;
  const cards = [
    [
      "Timestamp disagreements",
      m.delay_mismatches,
      "Arrival-derived delay differs from supplied delay_minutes by more than one minute.",
    ],
    [
      "Test outlets excluded",
      m.test_outlets,
      "TST codes and recognizable test/migration/do-not-use names.",
    ],
    [
      "Outlet records excluded",
      m.excluded_outlets,
      "Currently closed, deleted or test outlets; IDs remain unchanged.",
    ],
    [
      "Negative return quantities",
      m.negative_returns,
      "Quantity magnitude is normalized; credit value and status preserved.",
    ],
    [
      "Duplicate GST groups",
      m.duplicate_gst_groups,
      "Flagged for review. Original business identities are not silently merged.",
    ],
    [
      "Header / line mismatches",
      m.header_mismatches,
      "Verified at ₹1 tolerance; dictionary warnings are checked against data.",
    ],
    [
      "Sales / warehouse region disagreements",
      m.order_warehouse_region_mismatches,
      "Service uses the order’s sales region; freight and inventory use warehouse geography.",
    ],
    [
      "Quantities without delivery records",
      m.reported_delivery_without_record,
      "Reported delivered quantities exist without a matching delivery record; these orders cannot pass OTIF.",
    ],
  ];
  return `<div class="integration-grid"><article class="integration">${icon("database")}<h3>Operational database</h3><p>${n(m.source_orders)} orders · ${n(m.source_lines)} lines<br>${date(m.data_start)}–${date(m.as_of)}</p><strong>Read-only source · indexed reporting facts</strong></article>${["freight", "prices"].map((key, i) => `<article class="integration">${icon(i ? "pricing" : "truck")}<h3>${i ? "BazaarPulse snapshot" : "Carrier billing API"}</h3><p>${n(m.sources[key].records)} records · ${e(m.sources[key].state)}<br>${m.sources[key].complete ? "Complete source snapshot" : "Snapshot incomplete or not loaded"}</p><strong>${i ? "Robots policy · documented pagination" : "Cursor pagination · bounded retry & backoff"}</strong></article>`).join("")}</div><div class="quality-grid">${cards.map(([label, value, text]) => `<button class="quality-card quality-button" data-explain="${e(JSON.stringify({ metric: "quality", kind: qualityKinds[label] }))}"><div class="label">${e(label)}</div><strong class="numeric">${n(value)}</strong><p>${e(text)}</p><span class="text-link">Inspect source records</span></button>`).join("")}</div>${panel("How to read the numbers", "Shared definitions and assumptions across every view", `<div class="definitions">${definitions()}</div>`, null, "wide-panel")}${panel("Boundaries worth knowing", "Where investigation and production work begin", `<div class="panel-body"><ul class="scope-list"><li>Warehouse freight per case compares period aggregates. Invoices do not establish shipment-level carrier joins; carrier returns or delivered-case attribution would require new data.</li><li>Only exact product/category/pack price matches are accepted. Ambiguous combos, out-of-stock or stale observations are held out. This is same-product retail positioning, not cross-brand substitution.</li><li>AI can select analytics tools, not write SQL, change data, or access contacts. Missing keys and provider failures remain visible.</li><li>Region filters are views, not authorization. Production needs access control, incremental ingestion, reconciliation and monitoring.</li><li>No weather-based causal claims, forecasts or automated business actions.</li></ul></div>`, null, "wide-panel")}`;
}
async function render() {
  const generation = ++state.generation;
  state.page = location.hash.slice(1) || "overview";
  if (!pages[state.page]) state.page = "overview";
  const [title, subtitle] = pages[state.page];
  $("#page-title").textContent = title;
  $("#page-subtitle").textContent = subtitle;
  $("#breadcrumb").textContent = title;
  document.querySelectorAll("[data-page]").forEach((a) => {
    a.classList.toggle("active", a.dataset.page === state.page);
    a.setAttribute(
      "aria-current",
      a.dataset.page === state.page ? "page" : "false",
    );
  });
  $("#channel").disabled = state.page === "freight";
  if (state.page === "freight") $("#channel").value = "";
  $("#error").hidden = true;
  $("#content").innerHTML =
    '<div class="loading">Bringing the numbers into focus…</div>';
  state.tableMap.clear();
  try {
    const f = filters();
    $("#period-note").innerHTML =
      `<span>${date(f.from)} – ${date(f.to)} <b>· ${$("#period").value === "q1" ? "Fiscal Q1 / FY 2026–27" : "Selected reporting period"}</b></span><span>Historical dataset · Latest order ${date(state.meta.as_of)}</span>`;
    const loaders = {
      overview,
      service,
      freight: freightPage,
      cold: coldPage,
      returns: returnsPage,
      pricing: pricingPage,
      ask: askPage,
      trust: trustPage,
    };
    const html = await loaders[state.page](f);
    if (generation !== state.generation) return;
    $("#content").innerHTML = html;
    $("#export").disabled = !$("#content [data-table-id]");
  } catch (err) {
    if (generation !== state.generation) return;
    $("#content").innerHTML =
      '<div class="empty">This report could not be loaded. Adjust the filters or refresh to try again.</div>';
    showError(err.message);
  }
}
function showError(message) {
  $("#error").textContent = message;
  $("#error").hidden = false;
}
function answerKeys(d) {
  const action = d.action;
  if (action === "freight")
    return [
      "name",
      "billed_inr",
      "delivered_cases",
      "cost_per_case",
      "disputed_inr",
    ];
  if (action === "pricing")
    return [
      "sku_code",
      "product_name",
      "mrp_inr",
      "lowest_price_inr",
      "gap_pct",
      "retailer",
      "last_seen",
      "match_status",
      "source_path",
    ];
  if (action === "explain_fill" || d.rows?.[0]?.shortfall_change != null)
    return [
      "name",
      "case_fill",
      "previous_case_fill",
      "short_cases",
      "previous_short_cases",
      "shortfall_change",
    ];
  if (action === "service")
    return ["name", "orders", "case_fill", "each_fill", "otif", "short_cases"];
  if (d.rows?.[0]?.per_100 != null)
    return ["month", "deliveries", "excursions", "per_100"];
  return d.rows?.length
    ? Object.keys(d.rows[0])
        .filter(
          (k) =>
            ![
              "reasons",
              "product_id",
              "order_id",
              "order_line_id",
              "id",
              "otif_orders",
              "ordered_eaches",
              "delivered_eaches",
            ].includes(k) && typeof d.rows[0][k] !== "object",
        )
        .slice(0, 9)
    : [];
}
function answerPanel(d) {
  const keys = answerKeys(d);
  const f = d.filters || filters();
  return panel(
    e(d.title || (d.supported ? "Answer & evidence" : "Scope clarification")),
    "",
    `<div class="panel-body"><p class="answer-text">${e(d.text)}</p><div class="chips"><span class="chip">${e(f.from)} – ${e(f.to)}</span><span class="chip">${e(state.meta.regions.find((r) => r.region_id === Number(f.region))?.region_name || "All regions")}</span>${[
      "category",
      "route",
      "outlet",
      "channel",
    ]
      .filter((k) => f[k])
      .map((k) => `<span class="chip">${e(k)}: ${e(f[k])}</span>`)
      .join(
        "",
      )}${f.warehouse ? `<span class="chip">${e(state.meta.warehouses.find((w) => w.warehouse_id === Number(f.warehouse))?.warehouse_name || f.warehouse)}</span>` : ""}</div>${d.caveat ? `<div class="caveat">${e(d.caveat)}</div>` : ""}${d.method ? `<details><summary class="muted">How this was calculated</summary><p class="muted">${e(d.method)}</p></details>` : ""}</div>${keys.length ? table(d.rows, keys, d.dimension || null, false, { filters: f, city: d.city, max_age: d.max_age_days }) : ""}${d.secondary_rows?.length ? `<div class="section-note">Carrier billed totals (no carrier case denominator available)</div>${table(d.secondary_rows, ["name", "billed_inr", "disputed_inr", "invoice_count"], null, false, { filters: f })}` : ""}${d.reasons?.length ? `<div class="section-note">Recorded shortage reasons: ${d.reasons.map((r) => `${e(r.reason)}: ${n(r.short_cases)} cases`).join(" · ")}</div>` : ""}`,
    `<span class="tag ${d.supported ? "green" : "amber"}">${d.supported ? "SOURCE-BACKED" : "NEEDS CLARIFICATION"}</span>`,
    "wide-panel",
  );
}
async function ask(question) {
  const generation = state.generation;
  const button = $("#ask-form button");
  $("#question").value = question;
  button.disabled = true;
  $("#error").hidden = true;
  $("#answer").innerHTML =
    '<div class="loading">' +
    (state.mode === "llm"
      ? "Interpreting your question, then calculating from source data…"
      : "Calculating with local metrics…") +
    "</div>";
  try {
    const d = await post("ask", {
      question,
      filters: filters(),
      mode: state.mode,
      previous_plan: state.mode === "llm" ? state.lastPlan : null,
    });
    if (generation !== state.generation) return;
    if (d.plan) state.lastPlan = d.plan;
    const analyses = d.analyses || [d];
    $("#answer").innerHTML =
      `<div class="answer-meta">${icon("spark")} ${e(d.engine)}${d.latency_ms ? " · " + (d.latency_ms / 1000).toFixed(1) + "s model latency" : ""}${d.llm_called ? " · Numbers calculated locally" : ""}</div>${analyses.map(answerPanel).join("")}${d.plan ? `<details class="info-note"><summary>Interpreted analysis plan</summary><pre class="plan-box">${e(JSON.stringify(d.plan, null, 2))}</pre></details>` : ""}`;
    $("#export").disabled = !$("#answer [data-table-id]");
    $("#answer").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    if (generation === state.generation) {
      $("#answer").innerHTML = "";
      showError(err.message);
    }
  } finally {
    if (button.isConnected) button.disabled = false;
  }
}
function exportTable(id) {
  let records = state.tableMap.get(Number(id));
  const tableView = document.querySelector(
    '[data-table-id="' + Number(id) + '"]',
  );
  if (tableView) {
    const hidden = new Set(
      [...tableView.querySelectorAll("tbody tr[hidden]")].map((r) =>
        Number(r.dataset.rowIndex),
      ),
    );
    records = records?.filter((r, i) => !hidden.has(i));
  }
  if (!records?.length) return;
  const keys = Object.keys(records[0]);
  const quote = (v) => '"' + String(v ?? "").replaceAll('"', '""') + '"';
  const safe = (v) =>
    typeof v === "string" && /^[=+@\-\t\r]/.test(v) ? "'" + v : v;
  const csv =
    keys.map(quote).join(",") +
    "\n" +
    records.map((r) => keys.map((k) => quote(safe(r[k]))).join(",")).join("\n");
  const url = URL.createObjectURL(
    new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8;" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = `kestrel-${state.page}-${filters().from}-${filters().to}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
async function syncStatus() {
  try {
    const d = await api("sources");
    const wasLoading = Object.values(state.meta.sources).some(
      (s) => s.state === "loading",
    );
    state.meta.sources = d.sources;
    state.meta.assistant = d.assistant;
    $("#sidebar-sources").textContent =
      `${1 + Object.values(d.sources).filter((s) => s.records > 0).length} sources connected`;
    if (
      wasLoading &&
      !Object.values(d.sources).some((s) => s.state === "loading")
    )
      render();
    if (
      !Object.values(d.sources).some((s) => s.state === "loading") &&
      state.poll
    ) {
      clearInterval(state.poll);
      state.poll = null;
    }
  } catch (err) {
    showError(err.message);
  }
}
function pollSources() {
  if (!state.poll) state.poll = setInterval(syncStatus, 3000);
}
async function drill(button) {
  return openCalculation({
    metric: "case_fill",
    dimension: button.dataset.drill,
    id: button.dataset.id,
    _filters: filters(),
  });
}
document.addEventListener("click", async (ev) => {
  const close = ev.target.closest("[data-close]");
  if (close) $("#" + close.dataset.close).close();
  const calculation = ev.target.closest("[data-explain]");
  if (calculation)
    openCalculation(
      JSON.parse(calculation.dataset.explain),
      !!calculation.closest("#metric-dialog"),
    );
  const dimension = ev.target.closest("[data-dimension]");
  if (dimension) {
    state.dimension = dimension.dataset.dimension;
    render();
  }
  const question = ev.target.closest("[data-question]");
  if (question) ask(question.dataset.question);
  const evidence = ev.target.closest("[data-drill]");
  if (evidence) drill(evidence);
  const exp = ev.target.closest("[data-export]");
  if (exp) exportTable(exp.dataset.export);
  const mode = ev.target.closest("[data-mode]");
  if (mode) {
    state.mode = mode.dataset.mode;
    document
      .querySelectorAll("[data-mode]")
      .forEach((b) =>
        b.classList.toggle("selected", b.dataset.mode === state.mode),
      );
  }
  if (ev.target.closest("[data-check-ai]")) {
    await syncStatus();
    render();
  }
  const sync = ev.target.closest("[data-sync]");
  if (sync) {
    try {
      await post("refresh", { source: sync.dataset.sync });
      await syncStatus();
      pollSources();
      render();
    } catch (err) {
      showError(err.message);
    }
  }
});
document.addEventListener("submit", (ev) => {
  if (ev.target.id === "ask-form") {
    ev.preventDefault();
    ask($("#question").value);
  }
  if (ev.target.id === "filters") {
    ev.preventDefault();
    render();
  }
});
document.addEventListener("change", (ev) => {
  if (ev.target.id === "metric") {
    state.metric = ev.target.value;
    render();
  }
  if (ev.target.id === "price-city") {
    state.city = ev.target.value;
    render();
  }
  if (ev.target.id === "price-age") {
    state.age = Number(ev.target.value);
    render();
  }
});
document.addEventListener("input", (ev) => {
  if (ev.target.id === "table-search") {
    const q = ev.target.value.toLowerCase();
    document
      .querySelectorAll("#content tbody tr")
      .forEach((r) => (r.hidden = !r.textContent.toLowerCase().includes(q)));
    const wrap = ev.target.closest(".panel")?.querySelector("[data-table-id]");
    if (wrap) {
      const visible = [
        ...wrap.querySelectorAll("tbody tr[data-row-index]"),
      ].filter((r) => !r.hidden).length;
      const total =
        state.tableMap.get(Number(wrap.dataset.tableId))?.length || 0;
      const footer = wrap.nextElementSibling;
      footer.querySelector("span").textContent =
        visible + " of " + total + " rows match the search";
      footer.querySelector("button").disabled = visible === 0;
    }
  }
});
$("#filters").addEventListener("change", (ev) => {
  if (ev.target.id === "period")
    $("#custom-dates").hidden = ev.target.value !== "custom";
  if (ev.target.id === "region") {
    $("#warehouse").innerHTML =
      '<option value="">All warehouses</option>' +
      state.meta.warehouses
        .filter(
          (w) => !ev.target.value || w.region_id === Number(ev.target.value),
        )
        .map(
          (w) =>
            `<option value="${w.warehouse_id}">${e(w.warehouse_name)}</option>`,
        )
        .join("");
  }
  if (!["date-from", "date-to"].includes(ev.target.id)) render();
});
$("#refresh").addEventListener("click", async () => {
  await syncStatus();
  render();
});
$("#definitions").addEventListener("click", () => $("#guide").showModal());
$("#export").addEventListener("click", () => {
  const t = $("#content [data-table-id]");
  if (t) exportTable(t.dataset.tableId);
});
window.addEventListener("hashchange", () => {
  window.scrollTo({ top: 0, behavior: "auto" });
  render();
});

const qualityKinds = {
  "Timestamp disagreements": "delay_mismatches",
  "Test outlets excluded": "test_outlets",
  "Outlet records excluded": "excluded_outlets",
  "Negative return quantities": "negative_returns",
  "Duplicate GST groups": "duplicate_gst_groups",
  "Header / line mismatches": "header_mismatches",
  "Sales / warehouse region disagreements": "order_warehouse_region_mismatches",
  "Quantities without delivery records": "reported_delivery_without_record",
};
Object.assign(labels, {
  sales_region: "Order sales region",
  warehouse_region: "Warehouse region",
  outlet_code: "Outlet code",
  is_deleted: "Soft-deleted",
  is_test: "Test/migration",
  duplicate_group: "Identity group",
  line_value: "Summed line value",
  header_difference: "Header − lines (INR)",
  supplied_delay: "Supplied delay (minutes)",
});
const detailStack = [];
let detailGeneration = 0;
Object.assign(labels, {
  check: "Check",
  count: "Count",
  field: "Original field",
  qty_uom: "Booked unit",
  case_pack_at_order: "Units per case at order",
  ordered_qty: "Ordered quantity",
  delivered_qty: "Delivered quantity",
  unit_price_inr: "Price per booked unit",
  line_discount_pct: "Discount (%)",
  dispatch_value: "Delivered line value",
  short_reason_code: "Shortage reason",
  in_full: "Every line in full",
  return_id: "Credit-line ID",
  return_qty: "Original returned qty",
  snapshot_id: "Snapshot row ID",
  snapshot_date: "Stock as of",
  raw_available_cases: "Available cases",
  damaged_cases: "Damaged cases",
  blocked_cases: "Blocked cases",
  saleable_cases: "Saleable cases",
  effective_from: "MRP valid from",
  effective_to: "MRP valid through",
  selection: "Used in comparison?",
  pack: "Pack size",
  dispatched_at: "Dispatched (IST)",
  delivery_id: "Delivery ID",
  temperature_excursion_flag: "Excursion recorded",
  on_hand_cases: "On hand",
  allocated_cases: "Allocated",
});
function exactNumber(value) {
  return value == null
    ? "Unknown"
    : Number(value).toLocaleString("en-IN", { maximumFractionDigits: 8 });
}
function exactValue(value, format = "number") {
  if (value == null) return "Not calculable";
  if (format === "percent") return exactNumber(value * 100) + "%";
  if (format === "currency")
    return (
      "₹" +
      Number(value).toLocaleString("en-IN", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 8,
      })
    );
  return exactNumber(value);
}
function explainLink(metric, html, extra = {}, scope) {
  const payload = {
    metric,
    city: state.city,
    max_age: state.age,
    ...extra,
    _filters: scope || filters(),
  };
  return `<button class="number-link" data-explain="${e(JSON.stringify(payload))}" title="Explain this number">${html}</button>`;
}
function traceCell(r, key, dimension, context = {}) {
  let html = cell(key, r[key]);
  if (key === "value" && (r.check || r.field))
    html =
      typeof r[key] === "number" ? exactNumber(r[key]) : e(r[key] ?? "Missing");
  if (
    context.exact &&
    typeof r[key] === "number" &&
    !(key === "value" && (r.check || r.field))
  ) {
    if (
      [
        "case_fill",
        "each_fill",
        "otif",
        "gap_pct",
        "previous_case_fill",
        "late_rate",
      ].includes(key)
    )
      html = exactValue(r[key], "percent");
    else if (
      [
        "value",
        "amount_inr",
        "billed_inr",
        "disputed_inr",
        "mrp_inr",
        "lowest_price_inr",
        "cost_per_case",
        "sales_value_inr",
        "price",
        "unit_price_inr",
        "dispatch_value",
        "line_value",
        "header_difference",
      ].includes(key)
    )
      html = exactValue(r[key], "currency");
    else html = exactNumber(r[key]);
  }
  if (key === "name" && r.code)
    html += '<small class="business-code">' + e(r.code) + "</small>";
  const scope = context.filters || filters();
  const location = {
    city: context.city || state.city,
    max_age: context.max_age ?? state.age,
  };
  if (
    ["snapshot_id", "delivery_id", "return_id", "order_id", "id"].includes(
      key,
    ) &&
    r[key] != null
  )
    html = e(r[key]);
  if (key === "effective_to" && r[key] == null) html = "Open-ended";
  if (key === "order_number" && r.order_id)
    return explainLink("order", html, { order: r.order_id }, scope);
  if (key === "invoice_id")
    return explainLink(
      "invoice",
      html,
      {
        invoice: r.invoice_id,
        ...(context.carrier ? { carrier: context.carrier } : {}),
      },
      scope,
    );
  if (
    r.snapshot_id &&
    [
      "sku_code",
      "available_cases",
      "saleable_cases",
      "raw_available_cases",
    ].includes(key)
  )
    return explainLink(
      "inventory_batch",
      html,
      { snapshot: r.snapshot_id },
      scope,
    );
  if (
    r.sku_code &&
    "mrp_inr" in r &&
    [
      "sku_code",
      "gap_pct",
      "lowest_price_inr",
      "mrp_inr",
      "match_status",
    ].includes(key)
  )
    return explainLink(
      "price_gap",
      html,
      { sku: r.sku_code, ...location },
      scope,
    );
  if ("average_gap_pct" in r && key === "average_gap_pct")
    return explainLink(
      "price_category",
      html,
      { price_category: r.category, ...location },
      scope,
    );
  if (r.carrier_id && ["billed_inr", "disputed_inr", "name"].includes(key))
    return explainLink(
      key === "disputed_inr" ? "disputed_freight" : "carrier_freight",
      html,
      { carrier: r.carrier_id },
      scope,
    );
  if (
    r.warehouse_code &&
    r.id &&
    [
      "cost_per_case",
      "billed_inr",
      "disputed_inr",
      "invoice_count",
      "name",
    ].includes(key)
  )
    return explainLink(
      {
        cost_per_case: "freight_per_case",
        billed_inr: "billed_freight",
        disputed_inr: "disputed_freight",
        invoice_count: "freight_invoices",
        name: "freight_per_case",
      }[key],
      html,
      { dimension: "warehouse", id: r.id },
      scope,
    );
  if (
    dimension &&
    [
      "case_fill",
      "each_fill",
      "otif",
      "short_cases",
      "ordered_cases",
      "delivered_cases",
      "orders",
      "name",
    ].includes(key)
  )
    return explainLink(
      key === "name" ? "case_fill" : key,
      html,
      { dimension, id: r.id },
      scope,
    );
  if (r.month && ["excursions", "deliveries", "per_100"].includes(key))
    return explainLink(
      {
        excursions: "excursions",
        deliveries: "chilled_deliveries",
        per_100: "excursions_per_100",
      }[key],
      html,
      { month: r.month },
      scope,
    );
  if (key === "value" && (r.category || r.reasons) && !r.check && !r.field)
    return explainLink(
      "credit_total",
      html,
      {
        credit_category: r.category || r.name,
        status: r.status || "APPROVED",
        ...(r.return_reason_code ? { reason: r.return_reason_code } : {}),
      },
      scope,
    );
  return html;
}
async function openCalculation(trace, nested = false) {
  const generation = ++detailGeneration;
  const scope = trace._filters || filters();
  const params = { ...scope, ...trace };
  delete params._filters;
  if (!nested) detailStack.length = 0;
  detailStack.push(trace);
  const dialog = $("#metric-dialog");
  if (!dialog.open) dialog.showModal();
  $("#metric-title").textContent = "Calculation & source evidence";
  $("#metric-body").innerHTML =
    '<div class="loading">Following this number to its source records…</div>';
  $("#metric-back").hidden = detailStack.length < 2;
  try {
    const d = await api("metric-detail", params);
    if (generation !== detailGeneration) return;
    $("#metric-title").textContent = d.title;
    const f = d.filters;
    const scopeLabels = [
      ...(trace.dimension === "month" ? ["Orders placed in " + trace.id] : []),
      ...(d.metric.startsWith("price")
        ? [
            trace.city || state.city,
            "Observation age ≤ " + (trace.max_age ?? state.age) + " days",
          ]
        : []),
      ...(d.scope_label ? [d.scope_label] : []),
      state.meta.regions.find((r) => r.region_id === Number(f.region))
        ?.region_name || "All regions",
      state.meta.warehouses.find((r) => r.warehouse_id === Number(f.warehouse))
        ?.warehouse_name || "All warehouses",
      f.channel || "All channels",
    ];
    const result = exactValue(d.value, d.format);
    $("#metric-body").innerHTML =
      `<div class="detail-scope"><span>${date(f.from)} – ${date(f.to)}</span>${scopeLabels.map((x) => `<span>${e(x)}</span>`).join("")}</div><div class="calculation-result"><div><span class="eyebrow">CALCULATED VALUE</span><strong class="numeric">${result}${d.unit ? ` <small class="detail-unit">${e(d.unit)}</small>` : ""}</strong></div><span class="tag blue">SOURCE-BASED CALCULATION</span></div><div class="formula-box"><h3>How this number is calculated</h3><p class="formula">${e(d.formula)}</p><div class="operand-grid">${d.operands.map((v) => `<div><span>${e(v.label)}</span><strong class="numeric">${exactValue(v.value, v.format)}</strong></div>`).join("")}</div><p>${e(d.explanation)}</p></div><div class="detail-basis"><strong>Date & scope:</strong> ${e(d.basis)}</div>${d.comparison ? `<div class="detail-basis"><strong>Comparison:</strong> ${date(d.comparison.period.from)} – ${date(d.comparison.period.to)} · ${exactValue(d.comparison.value, d.format)}${d.comparison.change_pp != null ? " · " + (d.comparison.change_pp > 0 ? "+" : "") + exactNumber(d.comparison.change_pp) + " percentage points" : ""}. ${e(d.comparison.note)}</div>` : ""}${d.warnings.map((w) => `<div class="caveat">${e(w)}</div>`).join("")}<p class="detail-rounding">${e(d.rounding)}</p>${d.sections.map((part) => panel(e(part.title), part.rows[0]?.field ? `${n(part.rows.length)} original source fields shown.` : part.rows[0]?.check ? `${n(part.rows.length)} checks shown. Counts may overlap and should not be added together.` : `${n(part.rows.length)} of ${n(part.total)} matching records shown. Calculated totals use all ${n(part.total)} records.`, table(part.rows, part.columns, null, false, { filters: f, exact: true, carrier: trace.carrier, city: trace.city, max_age: trace.max_age }), null, "wide-panel")).join("")}<div class="section-note">Source: ${d.source_tables.map(e).join(" · ")}</div>`;
    dialog.scrollTop = 0;
  } catch (err) {
    if (generation === detailGeneration)
      $("#metric-body").innerHTML =
        `<div class="error-note">${e(err.message)}</div>`;
  }
}
$("#metric-back").addEventListener("click", () => {
  if (detailStack.length < 2) return;
  detailStack.pop();
  const previous = detailStack.pop();
  openCalculation(previous, true);
});

async function init() {
  document
    .querySelectorAll("[data-icon]")
    .forEach((el) => (el.innerHTML = icon(el.dataset.icon)));
  try {
    state.meta = await api("meta");
    if (!state.meta.assistant.configured) state.mode = "local";
    $("#asof").textContent = "Data through " + date(state.meta.as_of);
    $("#sidebar-sources").textContent =
      `${1 + Object.values(state.meta.sources).filter((s) => s.records > 0).length} sources connected`;
    $("#region").innerHTML += state.meta.regions
      .map((r) => `<option value="${r.region_id}">${e(r.region_name)}</option>`)
      .join("");
    $("#warehouse").innerHTML += state.meta.warehouses
      .map(
        (w) =>
          `<option value="${w.warehouse_id}">${e(w.warehouse_name)}</option>`,
      )
      .join("");
    for (const id of ["date-from", "date-to"]) {
      $("#" + id).min = state.meta.data_start;
      $("#" + id).max = state.meta.as_of;
    }
    $("#guide-body").innerHTML = definitions();
    render();
    if (Object.values(state.meta.sources).some((s) => s.state === "loading"))
      pollSources();
  } catch (err) {
    showError(err.message);
    $("#content").innerHTML =
      '<div class="empty">Unable to connect to the local reporting service.</div>';
  }
}
init();
