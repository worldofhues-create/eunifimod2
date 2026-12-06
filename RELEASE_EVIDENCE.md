# R21 release evidence — local functional candidate

Base: R20 commit `e20e6c2`. First-party authentication retained; no Better Auth. No live transactions, statutory filings, production activation or modifications to existing cloud databases or remote repositories.

## Executed checks

- Original R20 baseline: all 15 isolated API modules (22 unique tests), seven JavaScript syntax checks and five browser suites returned 0; full verifier result summary preserved in `evidence/R21_R20_baseline.log`.
- R21: `python verify.py --browser` completed with exit **0**; all 16 API modules (23 unique tests), eight JavaScript checks and six browser suites returned 0. See `evidence/R21_Verification.log`. Synthetic data and isolated SQLite, not production PostgreSQL.
- New HRMS API and browser coverage: approved half-day entitlements and reservations; half-day leave and roster capacity; independent approval and employee isolation; preserved raw attendance, stale-evidence correction detection; load estimates excluding parent double-counting; 30-day activity retention and employee-authorised erasure. Browser checks exercise 320/390/768/1440 px with real authenticated local API responses via a sandbox-compatible bridge, not deployed HTTPS.
- R20-to-R21 upgrade rehearsal uses actual old Git worktree and synthetic persistent database. Journal, financial statements, employee, raw attendance, legacy leave and saved workforce report identical; live report compatibility passed. See `evidence/R21_Upgrade.log` and `evidence/R21_upgrade_fixture.py`.
- Prior browser navigation attempt hit sandbox navigation restriction, not a product qualification; the API bridge was then used successfully. No installed companion or actual customer data tested.

## Scope and design choices

Reviewed same-day rosters and corrections; managed leave uses approved calendar-year half-day units, without assumed statutory entitlements or automatic wage effects. Prospective policy changes cannot invalidate already charged managed leave. Resource capacity uses approved working schedules and integer remaining leaf-task effort, not a critical-path optimizer. Original attendance and saved reports are immutable. Activity telemetry retention is separate from books, attendance and audit evidence. Existing Spectrum/workforce interface patterns and first-party sessions reused.

## Production qualification: blocked

PostgreSQL unavailable locally. Official dependency download paths failed; creation of a separate Neon qualification project was refused by the connected Vercel-managed organisation. Existing project was not modified. See `evidence/R21_PostgreSQL_Blockers.md`. The PostgreSQL CI workflow now includes R21 but has not run against PostgreSQL. The gate remains fail-closed.

Substantive work remains on advanced employment lifecycle and complex shifts, statutory computations and filings, live providers, full project collaboration and workflow approvals, installed companion and field privacy, autonomous model-backed Hues, actual-data backtesting, global accounting and the production EUNIFI integration. Actual company opening balances and approved policies, CA review, security and recovery validation, and a signed-off pilot/board report remain necessary. `RELEASE_GATE.json` lists open gates. Passing synthetic regressions does not establish statutory or production compliance.

Release gate metadata was updated after the cumulative run; the commissioning browser suite was re-executed against the updated gates and returned 0. See `evidence/R21_Gate_Browser_Recheck.log`.
