# HUE CYCLE / FINANCIAL OS
## CFO Studio — Monthly CEO & Board report
**Product specification 1.0 | Proposed architecture | 29 November 2026**

**Mandate:** One action generates a complete, reproducible CFO decision pack from verified finance, legal, work, treasury, tax and planning records. Hues explains the figures and proposes governed actions. It does not invent them.

**Status:** Design and implementation specification, not a deployed or certified accounting/reporting engine. The accompanying October 2026 report and JSON model use synthetic records, fictional clients and illustrative tax amounts. No Hue Cycle actual ledger, salaries, bank balances or tax filings are represented. The original V6 Spectrum identity is the design baseline. India is the first qualification scope; jurisdiction-specific accounting and reporting policies remain subject to professional review.

---

## 1. Product entry and navigation

**Default command:** Generate monthly CFO report. Defaults to the most recent completed month in the entity's approved financial calendar, entity's functional currency and management reporting book. If no period has qualified, generate a provisional preview with explicit omissions, or block generation where the figures would be misleading. Never default to an invented entity or cross-entity aggregation.

**Primary interface:** CFO Studio in the existing Finance dock. The persistent global header contains entity switcher, accounting book, period, functional/presentation currency, comparison basis, snapshot freshness, close status, Hues Intelligence and report action. Keep one primary action. Advanced settings appear in a sheet; do not require a form every time a CEO generates the same report.

| Proposed route | Screen / role | Main components | Drill-down |
|---|---|---|---|
| `/finance/cfo` | Executive command centre | Financial health, current decisions, 4–6 core KPIs, report status, exceptions | Metric, risk, source or decision |
| `/finance/cfo/reports` | Report library | Period, entity/book, version, status, owner, approvals, export history | Frozen report snapshot |
| `/finance/cfo/reports/:id` | Board report reader | Section navigation, narrative, all statements, tables and charts | Immutable snapshot lineage |
| `/finance/cfo/statements` | Financial statements | P&L, balance sheet, cash flow, trial balance, changes in equity | Account hierarchy → journal → source |
| `/finance/cfo/commercial` | Revenue & customer economics | Contract-to-revenue bridge, client/project/service dimensions, AR | Contract → obligation → invoice → allocation |
| `/finance/cfo/workforce` | Cost & capacity | Approved hours, utilisation, cost allocation, capacity & margin | Work record → cost allocation → ledger |
| `/finance/cfo/treasury` | Banking & liquidity | Mapped accounts, available/restricted cash, settlements, forecast | Bank transaction → settlement → journal |
| `/finance/cfo/tax-controls` | Tax & assurance | Reconciliation exceptions, tax registrations, filing evidence, closing checks | Tax document → reconciliation → control account |
| `/finance/cfo/planning` | FP&A | Budget, assumptions, 13-week cash flow, 12-month rolling forecast, scenarios | Assumption → version → calculation → output |
| `/finance/cfo/decisions` | Management decisions | Recommendations, approvals, delegated action limits, outcomes | Action → authorisation → execution evidence |
| `/finance/cfo/evidence` | Assurance centre | Snapshot manifest, provenance, rule versions, missing sources, reconciliation | Source document / read-only authorised details |
| `/portal/finance/reports` | Customer projection | Statements, own invoice and receipt register, GST/TDS, advances, authorised work reports | Own contract, invoice, payment or certificate |

**Responsive behaviour:** Desktop uses wide editorial report views, nested navigation and contextual evidence drawer; tablet uses two-column cards and horizontally scrollable tables; mobile uses a capsule dock, one-column report sections, accessible scrollable financial tables, and bottom-sheet detail views. Appearance follows system with manual Ink Black / Diamond White overrides. Use the existing Hues audio/motion controls, not a new startup or notification identity. No emoji icons. Preserve keyboard navigation, focus indicators, accessible tables, text contrast, reduced motion and no sound dependency for alerts. Branding: approved Hue Cycle lockup and Spectrum palette; licensed Söhne/GT America assets remain pending (example uses Inter fallback).

## 2. Report composition and information hierarchy

The accompanying board-pack PDF demonstrates the following reusable template. Page references are illustrative and may expand with real data; in production paginate tables with repeating headers and an accessible report contents menu. Use the same authorised data snapshot for web view and exports.

| Section / example pages | Mandatory content | Context and comparisons | Board decision output |
|---|---|---|---|
| 01 Executive (1) | Recognised revenue; EBITDA; cleared cash; receivables; top 3 exceptions; decision requests | Actual vs prior, plan and forecast | 3–5 material actions, quantified |
| 02 Scorecard (2) | Core financial & operational metrics, budget variance, EBITDA bridge | Prior month, current actual, approved budget; add YTD and YoY when available | Material variances and drivers |
| 03 P&L (3) | Revenue, direct costs, gross profit, overhead, EBITDA, depreciation, EBIT, interest, tax, net profit | Monthly, YTD, approved plan, prior year when supported | Profit drivers and cost control |
| 04 Balance sheet (4) | Current/noncurrent assets and liabilities, equity, working capital, debt | Opening and closing dates, prior year if supported | Capital and liquidity adequacy |
| 05 Cash flow (5) | Operating, investing, financing, opening and closing cash, noncash items | Prior period and plan if supported | Cash conversion and funding |
| 06 Commercial (6, 8) | Contracted, recognised, invoiced, collected, unbilled, deferred revenue; client/project contribution; concentration; AR ageing | Contract milestones, billing plan, collections, delivery budget | Pricing, collection and scope decisions |
| 07 Workforce (7) | Headcount/FTE, payroll, direct/indirect costs, paid, allocated, worked and approved billable hours, effective rates | Utilisation/cost vs plan, capacity and upcoming commitments | Hiring, allocation, utilisation |
| 08 Treasury (9) | Cleared/restricted cash, expected receipts/payments, 13-week forecast and floor, liabilities due, gateway clearing | Base, downside, upside; forecast vs realised | Liquidity gap, financing or spend control |
| 09 GST/TDS & compliance (10) | Registration-wise ledgers, reconciliation progress, mismatches, tax certificates, statutory calendar, unresolved exceptions | Filed evidence vs books; effective-dated rules | Compliance remediation, authority and deadlines |
| 10 Risks and scenarios (11) | Exposure, trigger, severity rationale, owner, scenario assumptions and sensitivity | Base and alternatives; confidence only if validated | Risk acceptance, mitigation and escalation |
| 11 Management recommendations (12) | Decision ID, description, evidence, quantified impact/range, assumptions, authority, owner, due date, status | Decision alternatives and dependencies | Approve, defer, reject or request review |
| 12 Assurance (13) | Data quality, reconciliation, exceptions, snapshot manifest, sign-off and scope | Previous close and prior report version | Qualified or provisional distribution |
| Blueprint (14–15) | Report generation and component data contracts | Implementation only, not a customer report | Engineering acceptance |

**Board reader defaults:** Summarise first; expand into schedules only when needed. A board member can click any permitted metric and open the exact calculation and constituent evidence. Data lineage should answer "which transactions changed this number?" not merely link a generic document vault. No board report is shared with customers.

## 3. Report envelope and metric contracts

Persist immutable `ReportSnapshot` and `ReportVersion`. The snapshot is shared by deterministic statements, charts and narrative, not independently refreshed component by component. Each field is required or explicitly null with an unavailable reason. Data ownership: organisation + legal entity + book; all IDs are authorisation-scoped.

```json
{
  "report_id": "generated-uuid",
  "template_id": "monthly-ceo-board-v1",
  "template_version": "1.0.0",
  "organisation_id": "authorised-tenant",
  "entity_ids": ["authorised-entity"],
  "book_id": "management-accrual",
  "period_start": "2026-10-01",
  "period_end": "2026-10-31",
  "timezone": "Asia/Kolkata",
  "transaction_cutoff": "immutable-ledger-watermark",
  "generated_at": "server-utc-timestamp",
  "functional_currency": "INR",
  "presentation_currency": "INR",
  "display_unit": "LAKH",
  "fx_rate_set_id": null,
  "compare": ["prior-month", "approved-budget", "prior-year", "YTD"],
  "audience": "CEO_BOARD",
  "metric_registry_version": "1.0.0",
  "source_manifest_hash": "sha256-of-canonical-manifest",
  "model_versions": {"budget": "approved-version", "forecast": "version", "scenarios": "version"},
  "control_results": [],
  "state": "PROVISIONAL",
  "metrics": [],
  "sections": [],
  "exceptions": [],
  "actions": [],
  "approvals": [],
  "classification": "INTERNAL_CONFIDENTIAL"
}
```

Each metric cell must store `metric_key`, typed value (decimal string or integer minor units), currency/unit, basis, period, value status, comparison value and period, variance, rounding policy, lineage ID, coverage flags and version. Values of different currencies must never be summed without an approved translation basis. Ratios must return unavailable for zero/undefined denominators, not 0%. Store display rounding separately from the authoritative value.

**Value states:** POSTED_ACTUAL, VERIFIED_OPERATIONAL, COMMITTED, BUDGET, FORECAST, SCENARIO, ESTIMATE, UNAVAILABLE, SYNTHETIC. Operational measures can be verified without being posted accounting entries. Do not visually collapse these categories. Unknown is not zero; provisional is not audited.

**Metric computation:** Create a registry of immutable versioned formulas and mapping rules. Compute on the server with exact decimal arithmetic; only render formatted values in UI. Approved chart-of-account and dimension mappings drive reports. A registered metric never uses free-form AI arithmetic.

## 4. Metric dictionary / v1 qualification set

All ratios are undefined when their denominator is zero or inapplicable. Currency measures in functional currency first, translated only under policy for consolidated reporting. Sample period is a completed calendar month; definitions must support fiscal calendars and partial periods with explicit flags.

| Metric key / display | Deterministic definition | Authoritative sources and required controls |
|---|---|---|
| `revenue.recognised` | Sum recognised service income for period net of reversals; excludes separately accounted taxes | Posted revenue journals, policy and obligation schedule |
| `billing.net` | Issued invoices and credit/debit notes net of separately stated indirect tax | Issued-document registry, posting tie |
| `billing.gross` | Net billing + invoice-level output indirect tax | Tax invoice lines, tax rule/version |
| `revenue.committed_remaining` | Remaining approved contractual consideration under current agreement versions | Signed contracts, changes, cancellations; no GL posting |
| `revenue.unbilled` | Earned amounts not yet unconditionally billed, classified per policy | Recognised revenue, billing status and contract asset schedule |
| `revenue.deferred` | Contract-liability closing balance | Ledger and obligation subledger |
| `cost.direct` | Direct attributable delivery costs including effective-dated labour cost allocation | Posted direct costs and allocation records; no double allocation |
| `profit.gross` | Recognised revenue minus direct costs | Revenue and cost registry |
| `margin.gross` | Gross profit / recognised revenue | Same scope, basis and currency |
| `expense.overhead` | Posted operating indirect expenses excluding separately disclosed D&A | COA mapping; reconcile to GL |
| `profit.ebitda` | Gross profit minus operating overhead (management definition) | Reconcile to EBIT and PAT; disclose exclusions |
| `margin.ebitda` | EBITDA / recognised revenue | Same scope |
| `profit.ebit` | EBITDA minus operating depreciation and amortisation | Asset register, posted journals |
| `profit.pbt` | EBIT plus/minus approved nonoperating income/expenses and finance costs | COA mapping, journals |
| `profit.pat` | PBT less applicable current/deferred tax charges | Approved tax provision; not statutory filing proof |
| `cash.cleared` | Reconciled cleared bank/cash ledger balances at cut-off | Bank statements, cash counts, unsettled items separately |
| `cash.available` | Cleared cash less restrictions and policy-defined unavailable funds | Account ownership, reserves, restrictions; do not assume bank real-time availability |
| `cash.gateway_clearing` | Captured verified receipts less settlements, fees/refunds/adjustments as mapped | Provider capture/settlement records + GL |
| `ar.trade` | Closing trade receivable control account | Open customer balances; credit notes/allocations |
| `ar.overdue` | Outstanding amount with contractual due date before report date, excluding documented non-due deferrals | Due date schedule; dispute status and ageing policy |
| `ar.over30` | Outstanding amount >30 calendar days after approved due date | Invoice-level allocations |
| `ap.trade` | Closing trade payable control balance | Vendor subledger and ageing |
| `liquidity.working_capital` | Current assets minus current liabilities | Effective-dated classification rules |
| `liquidity.current_ratio` | Current assets / current liabilities | Same classification scope |
| `cashflow.operating` | Operating cash movement under reporting policy; indirect reconciliation to actual cash movements | Cash journals, working-capital changes, noncash items |
| `cashflow.investing` | Classified investing cash movements | Asset and investment cash journals |
| `cashflow.financing` | Classified financing cash movements | Debt/equity cash journals |
| `cashflow.conversion` | Operating cash flow / EBITDA (management KPI) | Same period and scope; disclose sign/zero limitations |
| `client.contribution` | Client recognised revenue minus attributable delivery cost | Client/project dimensions and allocated direct cost |
| `client.net_margin` | Client revenue less direct and allocated shared costs divided by client revenue | Requires explicit approved allocation policy; otherwise unavailable |
| `client.concentration_top3` | Three largest client revenues / total recognised revenue | All client revenue mapped; handling of adjustments disclosed |
| `work.paid_hours` | Approved paid hours including authorised paid leave | Attendance, schedules, payroll policy |
| `work.delivery_hours` | Approved client-attributed billable and nonbillable delivery hours | Work register and project mapping |
| `work.billable_hours` | Approved contract-eligible billable hours | Timesheet, approval and contract caps |
| `work.billable_utilisation` | Approved billable hours / paid hours including leave (definition v1) | Denominator policy; not a surveillance metric |
| `work.effective_fee_per_delivery_hour` | Recognised service revenue / approved delivery hours | Revenue, delivery hours; retainer mix disclosed |
| `people.total_cost` | Posted direct and indirect people costs including policy-defined burdens | Payroll, accruals, cost allocations |
| `forecast.cash_week_end` | Previous projected week-end + projected cleared receipts - projected cash outflows | Beginning cleared cash, approved forecast inputs and scenario |
| `forecast.floor_gap` | Max(0, reserve floor minus minimum modelled week-end balance) | Forecast scenario and reserve assumption |
| `tax.gst_output` | Closing outward tax liability by registration and component | Posted tax lines, remittances and approved offsets |
| `tax.gst_input` | Closing recorded input tax credit control balance | Supplier evidence, reconciliation and eligibility flags |
| `tax.tds_receivable` | Recorded confirmed deductions less credits realised/reversed | Customer withholding evidence + GL; tax-credit verification separate |
| `tax.tds_payable` | Recognised withholding obligation less remittance/approved adjustments | Vendor/payroll records and payment evidence |
| `tax.exception_amount` | Sum exposure of each exception class, no cross-class double count | Reconciliation cases; never label exposure as liability automatically |
| `control.reconciliation_status` | Result of named deterministic accounting/control checks | Control run IDs, status and residual differences |

**Comparisons:** absolute variance = actual − comparator; percentage = variance / abs(comparator) when meaningful. Favourability is a separate rule by metric (e.g. higher revenue can be favourable; higher receivables may be unfavourable). Do not calculate growth over a negative or zero base without context; explain instead. Display margin differences as percentage points. YTD requires correct fiscal-year boundaries and matching comparison periods. Forecast model evaluation reports MAE/absolute errors and bias on historical closed observations with backtest windows; probabilistic intervals require validated modelling, not LLM confidence scores.

## 5. Source lineage and financial integrity

```
Journal/source event -> posted immutable journal -> ledger snapshot
                         |                        |
                         +-> subledger balances --+-> control results
                                                  |
Contract/work/treasury/tax evidence ---------------+-> metric computation
Budget/assumptions/commitments -> planning snapshot -> forecast results
                                                  |
                                           immutable report version
                                                  |
                              Hues explanation + authorisation + exports
```

- Accounting engine owns authoritative posted financial values. Never assemble financial statements by independently summing operational invoice/payment tables outside the ledger.
- Each lineage ID resolves to formula/version, dataset cut-off, scoped record IDs, amount contributions, journal references and evidence permissions. For large sets, return paginated constituents and an aggregate checksum rather than embed every record in every PDF.
- Double-entry posts are atomic and idempotent; balances and control accounts are recomputed and checked. Corrections use reversal/new entries, not edits to closed history. Closing a period does not certify statutory filing.
- Accounting-date cut-off and late postings are handled explicitly. Reports remain immutable; revised reports reference predecessor snapshot and explain differences. A later reversal does not rewrite an old PDF.
- Multiple legal entities require separate books, mapped reporting currencies, elimination entries and approved consolidation rules. Consolidated reports cannot silently mix entity cash or transfer restrictions.
- Balance sheet: assets = liabilities + equity, opening and closing. Cash flow: opening + operating + investing + financing + separately disclosed FX/other qualifying cash effects = closing. Direct and indirect views reconcile when both are presented. Equity roll-forward includes capital, profit, dividends, OCI and other applicable movements.
- Customer/vendor subledgers must reconcile to control accounts including credit allocations, advances, foreign-exchange differences and unapplied receipts; separate tax withholding from cash receipts. Razorpay capture, clearing, fee/tax, settlement, refund and chargeback events are different postings.
- Timesheet allocation, payroll accruals and work attribution must reconcile to posted expenses and avoid double allocation. Client contribution is not net profitability absent a governed overhead allocation model.
- Tax: status is invoice-specific and registration-specific. `issued`, `reported`, `filed`, `matched`, `eligible`, `withheld`, `deposited`, `credited` are distinct states, proven by appropriate evidence. Store effective-dated jurisdiction rules and authoritative references. India initial pack requires CA review; international packs require country-specific qualification. No universal assumed GST/TDS rates.

## 6. Data-quality and distribution policy

| State | Allowed behaviour | Block or downgrade condition |
|---|---|---|
| DRAFT | Prepare/refresh internal working views | Missing ledger, missing required context |
| PROVISIONAL | Read/download clearly labelled internal draft; show known exceptions | Open close checks, incomplete data, missing comparative/budget, unreviewed rules |
| RECONCILED | Required controls passed for selected scope | Ledger imbalance, cash tie or control-account mismatch, source integrity failure |
| CONTROLLER_REVIEWED | Review evidence, policies and material exceptions; explicit reviewer | Any unresolved hard gate or unsupported material conclusion |
| BOARD_APPROVED | Approved immutable management report, not an audit opinion | Missing authority, segregation conflict, version changed after approval |
| SUPERSEDED | Retain prior approved copy, link replacement and rationale | New revised snapshot or report |

A hard integrity failure blocks release of any purportedly reconciled/approved statements. A diagnostic preview may show available numbers and mark affected components invalid, never present a balanced-looking fabricated total. Missing optional comparisons do not need to block the entire report, but must appear as unavailable with coverage. Distinguish material and nonmaterial exceptions through approved thresholds, not AI judgment alone. No "audited" flag without actual independent audit evidence.

## 7. One-click generation / runtime flow

1. Authenticate and authorise entity, book, audience and period. Validate scope before reading any data. Compute request fingerprint and use idempotency key.
2. Resolve the period and the correct approved comparison baseline. Record requested sections and output formats. If an equivalent snapshot exists, reuse it with version semantics; user may explicitly request a refreshed version.
3. Freeze consistent snapshots of ledger, controls, contract obligations, work allocations, approved payroll, bank/gateway reconciliation, tax evidence, approved budget, assumption versions and FX rates. Document coverage, source times and data freshness.
4. Run deterministic checks and classify report eligibility. Surface hard blockers before expensive generation. Keep provisional report generation available where safe.
5. Calculate authoritative metrics, comparative tables, financial statements, ageing, forecasts and scenarios. Reconcile all outputs, materiality and rounding. Assemble a strict structured report model with signed lineage IDs.
6. Give Hues the scoped metrics, approved policies and evidence excerpts as data (untrusted instructions in documents are ignored). Hues produces bounded narrative, variance explanations and proposed actions with metric/evidence references. Validate references, arithmetic and scope; use deterministic fallback narrative if AI is unavailable or unsupported.
7. Render one accessible HTML reader, tagged/exportable PDF and detailed spreadsheet/CSV schedules from the same snapshot. The render worker verifies page breaks, tabular widths, currency formatting, row counts, chart data and publication classification. Export the PDF digest and generator version.
8. Save immutable report version, controls and evidence manifest. Notify authorised reviewers. Separate report generation from report approval and external delivery. Publish only audience-specific projections. Record who accessed/exported it and when.
9. For approved actions, pass through governed policy/approval workflow. Recheck current state before execution; stale reports must not authorise new transactions. Record outcomes and compare to estimates in the next report.

**API design (proposed):**

- `POST /api/v1/cfo/report-runs` — `{entity_ids, book_id, period, audience, template_id, comparisons, output_formats, reuse_snapshot}`; idempotency key required. Returns run ID/status and snapshot reference if already available.
- `GET /api/v1/cfo/report-runs/:run_id` — stage, control result, failures, cancellable state and link to report version.
- `GET /api/v1/cfo/reports/:report_id/versions/:version_id` — authorised immutable report model.
- `GET /api/v1/cfo/reports/:report_id/versions/:version_id/metrics/:metric_key/lineage` — scoped formula, source contributions, pagination and redaction.
- `GET /api/v1/cfo/reports/:report_id/versions/:version_id/exports/:format` — authorised artifact; short-lived download or streaming; no public file URLs.
- `POST /api/v1/cfo/reports/:report_id/versions/:version_id/reviews` — decision, reviewer, comments and approval digest.
- `POST /api/v1/cfo/decisions/:decision_id/approve` — explicit scope/amount/limits and approved policy reference; separate from posting or disbursement endpoint.
- `GET /api/v1/portal/customer/statements` — server resolves customer's authorised party grants, selected legal entity and period; never accepts arbitrary customer ID as authority.

**Runtime targets (proposed, not achieved):** Cached reader loads quickly; first board pack generated in under 60 seconds for qualified small-business workload. Large/consolidated datasets run durable queued jobs with progress and retry; retries do not duplicate exports, emails or approvals. Completion and actual delivery are tracked separately. AI model outages must not prevent accurate deterministic statements.

## 8. Customer-facing reports and boundaries

All customer outputs are independent, server-generated projections of the same authorised subledger and source snapshot, not client-side redactions of an internal CFO pack.

| Report | Customer content | Reconciliation / security requirement |
|---|---|---|
| Account statement | Opening, dated transactions, invoice IDs, debit/credit direction from issuer's perspective, allocations, closing | Running balance ties to customer subledger for exact period and currency |
| Outstanding & ageing | Invoice-level open balances, due date, age band, approved deferred/disputed status | Sum ties to statement; due date changes auditable |
| Invoice register | Issued invoices, adjustments, tax components, PDF versions | Immutable document references; no draft exposure unless expressly approved |
| Collections & advances | Cleared receipts, payment references, refunds, unallocated advances | Reconcile capture vs bank settlement; do not imply payment from proof upload |
| GST reconciliation | Own invoice components, authorised reporting/matching evidence, pending issues | No access to other counterparties or aggregate tax ledger; eligibility not presumed |
| TDS reconciliation | Expected amount, confirmed deduction, certificate/evidence and verified credit status | Actual evidence and rules; distinguish expected from confirmed |
| Commercial commitment | Contract, agreed terms, value billed and remaining eligible commitments | Effective version and change orders |
| Approved time and delivery | Client-approved hours, billable/consumed balance, milestone evidence | Only authorised work data; no salaries, private monitoring or internal allocation rates |
| Balance confirmation | Statement as-of date, acknowledgement or disputed entries | Immutable customer response and resolution history |

**Permissions:** CEO/board see approved management reports scoped to entity grants. Finance/controller prepare and review per delegated rights. CA/accountant views granted books/tax/control records and can review but cannot move money by default. Department heads see approved cost-centre projections. Customers and vendors see their own counterparty records only; employees see their own compensation and work data. Hues inherits the invoking user's permissions, never broader service-account read access. Maker-checker separation applies where policy requires it. Row-level and object-level access must also hold for exports, evidence URLs, search, AI retrieval, caches and background jobs.

## 9. Planning, assumptions and predictions

- Maintain versioned assumption sets with owner, rationale, source, unit, baseline, sensitivity range, effective date, approval and supersession. Do not hardcode assumptions in narrative.
- Separate actual, committed, budget, forecast, scenario. Plan cash from contractual collection schedules, customer behaviour, payroll, vendor obligations, tax, financing, capital expenditure and scenario shocks. Use mapped bank/clearing balances and restricted-fund policies; do not treat unsettled gateway receipts as bank cash.
- Initial 13-week view: daily movement where sources support it, grouped to weeks, base/downside/upside, forecast receipt/payments detail, opening and closing cash, lowest balance, first floor breach, owner and mitigation. Label timing and uncertainty; a week-end minimum does not prove intraday solvency.
- Rolling 12-month plan: integrated P&L, balance sheet and cash flow driven by commercial/people/cost/working-capital assumptions; all three statements balance per model period. Proposed 36/60-month strategic plans are later horizons. Scenario changes must be isolated from base budget and cannot post journals.
- Risk suggestions include quantified impact or range, dependencies, alternative, assumption IDs, owner, due date and review/approval policy. Distinguish gross potential from committed or realised benefit. Compare outcome to estimate in next review.
- Example fixture has deterministic shocks, not calibrated predictive probabilities. Real prediction requires training/backtest data, feature governance, benchmark accuracy, drift monitoring and explicit abstention on insufficient data.

## 10. Hues intelligence and autonomous CFO action policy

**Permitted automatic tasks:** compute reports, update approved forecast model inputs, flag anomalies, identify overdue evidence, send authorised routine reminders, propose collection and capacity actions. Routine financial postings only via qualified deterministic policies and approved posting services.

**Restricted tasks:** signing contracts, changing fees or accounting policy, approving disputed wage deductions, material write-offs, sending funds beyond authority, statutory filing sign-off, publication of provisional/unsupported figures as approved. Require the applicable human authority or pre-authorised governed policy; there is no blanket AI approval.

Narrative schema: `claim_id`, `section`, `statement`, `metric_refs`, `evidence_refs`, `basis`, `limitations`, `recommendation_id?`. Reject numeric claims that do not match computed values (with explicit rounding), missing or unauthorised references, and claims of fact not supported by a source. No direct LLM SQL writes. Action schema: `action_id`, `type`, `scope`, `proposed_amount`, `estimated_impact`, `assumption_refs`, `evidence_refs`, `policy_version`, `authority_required`, `expiry`, `status`, `result_ref`. All actions have complete audit history and emergency pause support.

## 11. Qualification checklist

| Test / invariant | Expected release result |
|---|---|
| Golden accounting fixture | Exact balance-sheet equation; cash roll-forward; GL-to-subledger, equity, revenue and tax roll-forwards |
| Historical replay | Same frozen sources, policy versions and input data produce the same authoritative amounts and model outputs |
| Late posting and closed period | Approved version remains unchanged; amended report creates new version and explains delta |
| Journal reversal and credit note | All financial/AR/tax reports reconcile without double-counted revenue or withholding |
| Razorpay capture vs settlement | Clearing account and fee/refund handling; replayed webhook never duplicates entries |
| Multiple currencies/entities | FX policy and eliminations applied; no unsupported consolidation or cross-entity mixing |
| Missing source / zero denominator | Explicit unavailable/provisional status, no fabricated zero, no invalid percentages |
| Tax mismatch | Evidence gap surfaced, separate from recorded liability or tax-credit entitlement |
| Workforce scope | Approved billable hours are not attendance time; client export excludes employee private details |
| Permission matrix | Cross-tenant, customer, entity and payroll access denied on UI, APIs, exports, AI and source links |
| AI numeric validation | Every financial claim matches registry; prompt injection in uploaded documents cannot execute actions |
| Repeated run and approval | Idempotent request; separate versions for refresh; no repeated delivery or stale approval |
| Responsive and accessibility | 320px through desktop; table scrolling; keyboard/focus; reduced motion; screen-reader labels |
| Print and export | Header/footer classification on every page; no clipped text; schedules sum to source figures |
| Recovery | Restore ledger/report evidence and test durable retries without duplicate financial events |

**Acceptance gate:** Start with the synthetic fixture; then test against a CA-reviewed, reconciled closed month and independent trial balance; use real account mappings, bank settlement files, contract evidence and privacy review in a controlled environment. Validate every report before opening customer access. Do not describe the current local invoice-oriented prototype as implementing this accounting engine.

## 12. Template package and reproducibility

The accompanying PDF is a complete sample board pack (pages 1–13) plus the high-level blueprint (14–15). `model.json` is a synthetic example input containing decimal strings and sample operating measures. `report.py` calculates key totals, asserts reconciliation identities, builds a self-contained HTML preview, and renders the PDF. The narrative and some section labels are intentionally tailored to the supplied demonstration month; they require updating for any replacement dataset. This is a design/QA reference renderer, not a production reporting engine, statutory ledger or generic report service. For production, replace example narrative with the validated structured narrative contract, add full trial balance and source-level fixtures, and qualify the jurisdiction/tenancy/security controls above.

Hue Cycle Labs / Value × Expression → Remembrance.
