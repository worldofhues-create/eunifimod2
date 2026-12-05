# Hue Cycle Financial OS / R14-R18 commissioning candidate

Baseline: R13 `a81a7b9`. Cumulative implementation; local synthetic scope only. No production activation, remote repository write, real financial transactions, live integrations or statutory certification.

## New engineering evidence

| Workstream | Implemented and exercised | Explicit remaining scope |
|---|---|---|
| R14 | Independently reviewed full-month payroll components, separate employee deductions and employer contributions, sealed journals, exact statement-backed salary/deposit settlement, partial deposits, cutoff controls | Statutory calculation and applicability, individual allocations/filings, proration, full HRMS and background companion |
| R15 | Versioned monthly budgets, actual variance, 1-12 month integrated management scenarios, arithmetic invariants, stale-source detection, labour contribution, provisional CFO snapshot/PDF | Complete cost allocation, tax and working-capital modelling, full 15-page board pack, predictive backtesting |
| R16 | Opt-in, versioned deterministic Hues policy, supported Studio rules, preview, deduplicated exception cases, reassessment, internal assignments and acknowledgement | General-purpose AI agents, arbitrary workflow builder, universal approvals and authorised execution |
| R17 | Non-secret preflight, stale collection notification checks, isolated verification, offline chart upgrade rehearsal, prepared PostgreSQL CI | Real PostgreSQL and restricted-role qualification, independent security/recovery, live Microsoft 365/Razorpay/banks, actual data migration and business pilot |
| R18 | Versioned INR statement export, exact integer validation, compatible gross entity aggregation, tested Node consumer and EUNIFI integration documentation | Source authenticity/secure transport, shared identity, actual EUNIFI integration, multi-currency, intercompany eliminations, regulatory packs and SaaS |

## Synthetic end-to-end assertions

- Gross salary INR 1,000 + earnings INR 100 + reimbursement INR 50 - employee deductions INR 150 = net INR 1,000; employer EPF contribution INR 120. EPF liability INR 220 before a reviewed INR 200 deposit, leaving INR 20; employee income-tax liability INR 50. December cash INR 8,800; prior period remains unchanged.
- Budget revisions and three scenarios reconcile profit, cash and balance sheet; ledger changes mark the prior source snapshot stale; expanded CFO PDF includes new schedules and stale status. Management scenario is not a statutory forecast.
- Deterministic Hues rule execution does not duplicate cases; changed evidence requires reassessment. No autonomous external action.
- Wrong-entity and corrupt interchange payloads rejected by Node consumer; a real synthetic Python export accepted. Gross group aggregation fixture uses a distinct simulated entity export; inherited entity tests separately cover independent databases and session isolation.
- Read-only preflight hides credentials and is not release clearance; stale collection notification is suppressed.
- R13 upgrade rehearsal: candidate refused the older unprovisioned chart; offline provisioning added six payroll accounts; historical posting ID, value, cash and balance sheet retained. See `evidence/R18_Upgrade.log`.

## Decisions and gates

Preserved FastAPI and the existing Spectrum UI rather than introduce a rewrite. Retained dedicated database isolation; no shared-database tenancy. Reviewed payroll amounts rather than unqualified statutory formulas. Bounded deterministic management forecasts and case rules rather than claiming a full autonomous CFO. Exchange uses INR and gross totals only. Read-only inspection of the EUNIFI beta manifest confirmed Next.js/Prisma/Better Auth; no changes to its repository. See adapter README. The current runtime does not have PostgreSQL server/client and psycopg available, so real PostgreSQL qualification remains open. Production and external execution defaults remain locked. See `RELEASE_GATE.json`.

GST sales issuance, government filings, automatic statutory rate/threshold applicability, live bank/gateway/email connections, full workforce/HRMS and legal/project controls, universal automation, complete board reporting, predictive accuracy, global accounting and actual EUNIFI integration remain incomplete. Do not activate real payroll or payments from this candidate. The full regression evidence is attached separately.

## Final verification

The final isolated regression runner completed with exit code 0: 20 automated API tests across 13 modules, three JavaScript syntax checks and four authenticated browser suites (20 verification checks total). The new screens were exercised at 320, 390, 768 and 1440 px, with synthetic records and actual local API responses via an offline browser bridge. See `evidence/R18_Verification.log`. R13 chart migration rehearsal separately passed. Local qualification flags were recorded after the run; production flags remain false.
