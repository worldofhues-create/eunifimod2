# R08 reconstructed — local qualification evidence

## Provenance
- Base: `Hue_Cycle_Financial_OS_R07.zip`. Prior R08 source archive was not present. R08 has been reconstructed; its old screenshots are not treated as source or executable evidence.
- Reused `app.py`, existing R07 financial/operational modules, V6 interface (`design/V6.html`), `live.js`, document templates and portals. Additive module: `studio.py`. Rebuilt `static/index.html` and `static/login.html` through existing `build_ui.py`. No redesign.
- Baseline reproduction: `test_migration.py` failed because `a.today()` was fixed to 30 November 2026, but `operations.stamp()` used the real clock. The test fixture now fixes both clocks. Production date validation was not weakened. Baseline log preserves the original failure.
- The previous interrupted combined run was not reproduced as a hang. Existing legacy fixtures configure separate databases and administrator identities at import time; clean isolated processes avoid shared-module contamination. New bounded `verify.py` sanitizes inherited environment and reports exit codes for every check.

## Functional scope
- Ten allowlisted cross-domain rule templates: upcoming/overdue collections; contract expiry; upcoming/overdue tasks; payroll preparation; unmatched bank lines; GST/TDS evidence gaps; forecast reserve shortfall or stale opening balances; monthly provisional CFO snapshot.
- Versioned explicit rule settings (local scheduled minute, days threshold, minimum amount on eligible templates, email opt-in, rationale). Reject stale configuration versions. Preview is read-only; disabled rules do not run.
- Versioned additional compulsory field selection for client, project, task and timesheet records. Validation at shared service layer for creation and supported edits, including migration. Required core fields cannot be relaxed. Does not add arbitrary fields or general conditional form builder.
- Daily aggregate execution record per rule/day, monthly CFO snapshot per prior month. Reuses actual `compute_cfo` with caller-owned database transaction; no nested transaction lock. Individual rule savepoint isolates a failure, logs error class and rolls back partial actions. Same day re-run does not create duplicate digests. Prior versions/history remain available.
- Admin-only Studio; no access through employee/customer/accountant sessions. Existing CSRF protection. Notifications target configured admin alert address only. No external mail in tests. Pre-send guard suppresses obsolete rule versions, disabled rules, changed targets, old daily notices and incorrect recipients. Existing legacy billing/workforce schedules remain separate (not replaced), so configure to avoid overlapping management alerts.
- Forecast alert is scenario-based, not AI prediction. Tax alert indicates internal evidence only. CFO snapshot remains provisional; no board approval, accounting mutation, payroll deduction, money movement, government verification or statutory filing through Studio.

## Test evidence (synthetic)
- R07 isolated regressions: finance (2), operations (1), controls (1), adjustments (1), migration (1), workforce (1) passed after clock-fixture correction.
- New Studio integration (1): authenticated and CSRF-gated configuration, version conflicts, all ten template previews and executions, immutable saved CFO snapshot, deduplication, additional fields and structured migration preview, cross-role denial, stale rule/target mail suppression, disabled delivery, next-day scheduler. Synthetic fixtures include direct records for rule triggers; not external provider tests.
- Node syntax checks of generated JS source and workforce JS. Browser checks via authenticated offline bridge to actual FastAPI TestClient responses: 1440/768/390/320 px, real config saves, field rule changes, read-only preview, manual light/dark mode. Browser transport is not live network/HTTPS qualification.
- Environment has SQLite and installed PDF runtime, but no PostgreSQL server or psycopg driver. The existing PDF amount-in-words fallback was used because num2words is unavailable in this environment. No statutory invoice fidelity qualification claimed.

## Next dependency-safe batch
1. Canonical private remote Git repository; CI with fresh isolated SQLite and PostgreSQL integration suites. The supplied local Git bundle is a portable commit history, not a remote push.
2. Relational schema/migrations and tenant/entity scope contracts; multiple user roles, maker-checker approval, immutable audit and recovery tests. Stop expanding financial automation until these gates are demonstrated.
3. Indian compliance and live provider integration, then end-to-end customer/employee/accountant flows, FP&A/CFO Studio and governed automation.

Production release remains blocked: actual entity data, authorised mail/Razorpay/banking, CA-approved statutory rules, production PostgreSQL, security review and migration reconciliation are not commissioned.

Prepared `.github/workflows/verify.yml` for future private-repository CI. The workflow has not executed on GitHub. It is synthetic SQLite qualification only; PostgreSQL and live integration checks remain separate.
