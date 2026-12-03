# Hue Cycle Financial OS — R02 accounting and relations candidate

**Local/staging engineering candidate, not production-approved.** This release extends the original V6 operational backend. No actual company data, credentials, or connected bank account is distributed. No remote deployment was made. Do not load genuine client/employee contracts until security and statutory gates are passed. The approved V6 administrator design and original Hues sound assets remain; the customer portal adopts the Spectrum palette, responsive layout and system/manual appearance, not the full administrator motion/icon/audio system.

## What is implemented in this release

- Single-entity INR bookkeeping kernel (integer paise) with a predefined chart, source-bound balanced postings, trial balance, journals and ledger-derived monthly P&L, balance sheet and direct cash movements. Immutable-at-API source postings; manual journal reversal. No deletion or arbitrary control-account edits. Period-lock guard exists but formal closing and reopening UI/workflow do not.
- Issued invoices post receivables and deferred revenue; accepted service delivery has a separate, capped recognition operation. Verified receipts post bank clearing/cash and confirmed TDS against AR, not additional revenue. Payroll accrual posts on approval date; disbursement posts separately. Deductions remain in a review liability until classified. Expense records assume actual expenditure and post to unmapped bank clearing.
- Manual, exact-amount mapping of one unmapped movement to the primary bank account using a reviewed bank reference. No provider bank feed, import engine, independent bank-statement verification, full chart configurability, split allocation or multi-bank mapping yet. Reported cleared cash is ledger cash, not confirmed bank balance.
- Invitation-only customer OTP, separate sessions and CSRF, revocation invalidates existing sessions, scoped customer invoices/receipts, explicit opt-in entire contract sharing, customer ledger, PDF and CSV period statements, GST/TDS recorded-versus-expected display, evidence upload and admin review. Customer evidence does not post money until confirmation. Official tax matching is still not connected. One authorised customer email per client; no public registration.
- Razorpay staging payment-link adapter. Test credentials only and disabled in production; unique pending link attempts (ambiguous create requires review), raw-body HMAC verification, provider read-back of captured payment/link association, duplicate event and payment guards, atomic test receipt + clearing posting. Full-balance sandbox payment links only. No live merchant activation, partial-payment link lifecycle, settlement import, fees/refunds/chargeback processing or provider network qualification.
- CFO Studio monthly as-of management snapshot: three statements, customer recognised income/receivables, book tax exceptions, explicit missing-data and control notes, immutable saved JSON snapshots and provisional PDF export. Exact period numbers are from the local ledger, never from synthetic report reference. Same-content snapshots deduplicated. Customer cost allocation, utilisation, forecasting, budget variance and approved full board distribution are not yet implemented. The 15-page reference report and information architecture are under `cfo_reference/`; its example dataset is intentionally separate from the runtime.

## Run in local development

Requires Python 3.12+, and WeasyPrint system Pango/Harfbuzz/fontconfig libraries. Use an isolated environment and synthetic data. No default account or auth bypass. Use your authorised test Microsoft Graph sender for an actual sign-in, or run the automated tests (test doubles used only in test code).

```
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set `APP_ENV=development`, `COOKIE_SECURE=0`, `PUBLIC_ORIGIN=http://127.0.0.1:8080`, remove `DATABASE_URL`, generate `SESSION_KEY`, set your test admin email and password hash (`python auth_hash.py`), and configure Microsoft Graph test mail. Keep all scheduling, automatic issue, mail delivery, AI, and Razorpay test flags off until their respective tests pass. Never store actual secrets in Git or share them in chat. Export environment variables securely, then:

```
uvicorn app:app --host 127.0.0.1 --port 8080
```

- `/` admin; `/portal` customer access.
- Admin More / Books & journals and CFO Studio. Client register / Invite customer.
- `design/V6.html`, `build_ui.py`, `live.js` regenerate the approved admin UI (requires BeautifulSoup); prebuilt `static/index.html` and login are included.
- `cfo_reference/INFORMATION_ARCHITECTURE.md` is the governing full target; this R02 implements only the scoped subset above.

## Qualification evidence

Run `PYTHONPATH=. pytest -q tests/test_finance.py` (two tests; comprehensive API workflow plus arithmetic/date test), `CAPTURE_PORTAL=1 PYTHONPATH=. pytest -q tests/test_finance.py` (adds responsive customer browser check), `node --check live.js`, and `PYTHONPATH=. python tests/browser_check.py` (optional Playwright and Chromium). Screenshots in test scripts are written under /mnt/data in this environment; adjust for other environments. The browser tests bridge actual TestClient responses because loopback browsing is restricted. They prove rendering/navigation, not actual HTTPS. Test data is synthetic and ephemeral. Microsoft Graph and Razorpay provider calls use test doubles; HMAC, server validation and transaction paths are real. The production PostgreSQL driver/path, real provider endpoints, browser/physical-device audio/haptics, and licensed brand fonts are unqualified.

## Hard blockers before production

1. Private source repository, authorised infrastructure, PostgreSQL path + migrations and constraints, independently verified backup/restore, security review and penetration tests. Existing JSON record store is single-entity; a proper legal-entity/tenant isolation model and role/authority hierarchy are required. UI-based admin isolation does not qualify global tenancy. Audit records need production append-only/tamper-evident storage.
2. Verified historical opening balances and source document migration. Do not backfill previous operational records automatically: any legacy issued invoice without journal must undergo supervised migration; missing source postings must block approved accounts. Reconcile sequence numbers and each subledger.
3. CA-reviewed invoice/tax rules; GST issuance stays blocked in code. TDS evidence, official matching, credit/debit notes, corrections and period close/lock governance, statutory payroll classification. No independent compliance certification claimed.
4. Identity/permissions for CEO, finance, accountant, employee and vendor; actual OTP and secure production sender. Full portal role and data isolation testing. Consent and authority for external AI and integrations.
5. Purchasing/payables, advances, fixed assets, full reconciliation, bank adapters, production payment provider and settlement tests. No unrestricted AI financial action.
6. Legal obligations/amendments, service catalogue and multi-model billing, employee work/timesheets, approved cost rates, authorised background browser/desktop/mobile tracking, planning/assumptions/forecasts, full CFO Studio engine, audit and controlled autonomy. Global jurisdiction packs and EUNIFI shared identity remain future work. The simple FastAPI scaffold is retained for the scoped candidate rather than silently replacing the entire architecture with a Next.js implementation.

## Deployment

Not deployed. The previous Railway handoff (`PRIOR_RELEASE.md`) is retained for context, not permission to activate. Railway CLI is absent from this runtime. The project may be staged only once the owner supplies an authorised private repository and environment, and after verifying the intended target. A deployment URL or successful build would not constitute financial production qualification. Keep `finance.huecycle.in` as the planned domain; do not change DNS or existing services from this candidate.
