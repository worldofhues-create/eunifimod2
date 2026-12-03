# Hue Cycle Finance — V6 / implementation candidate 0.1

The approved Spectrum design has been integrated with a persistent, restricted-access operational finance application. It is **not a production-qualified accounting system**. This archive contains code and no actual business ledger or live credentials. Do not upload genuine contracts or employee records until the production security gate is completed.

## Architecture

- Approved V6 responsive HTML/CSS/JS shell, spectral card artwork, dock, original Hues audio, appearance preferences and introduction. `static/index.html` is the generated authenticated application; `static/login.html` is the independent sign-in page. `live.js` contains the operational UI. No fictional ledger figures are shipped in the authenticated app.
- FastAPI + SQLAlchemy with SQLite for local validation and PostgreSQL required in production. All data belongs to a single provisioned Hue Cycle tenant; full multi-tenant SaaS isolation and EUNIFI integration are future work. Finance is isolated from existing applications.
- Password hash (scrypt), email OTP via Microsoft Graph, short-lived challenge, rate limits, server-side sessions, secure cookies and CSRF token. One configured administrator only. No public registration or demo bypass.
- Immutable source document fingerprints, extracted PDF/DOCX text, exact quote/page validation and explicit human approval. Optional OpenAI extraction suggestions require authorised configuration; they are never automatically approved. DOCX section numbering is not pagination. No OCR for scans.
- Exact integer-paise calculations. Gross receivable, expected cash and confirmed withholding remain separate. Duplicated recurring occurrences and payment references are blocked. One-time billing uses one contract occurrence. Milestone records in this build use a fixed approved fee; flexible line-item schedules are outstanding.
- PDF snapshots use a Hue Cycle branded adaptation of the original document master. Tax invoice issue is blocked; GST drafts support a calculation preview. The original master is retained under `templates/invoice_original.html` for further fidelity work. Receipts and payslips require actual confirmation; issued document bytes are stored.
- Transactional delivery queue and optional scheduler. Per-client authorisation and global flags gate auto-issuance. Missing historical schedule occurrences produce drafts, not auto-issued documents. Reminders run on -3/0/+3/+7 days. Month-end salary alerts prompt review; payslips queue automatically after confirmed disbursement. Delivery provider acceptance is not a guarantee of delivery. Ambiguous mail failures require review, not blind retry.
- No bank feeds, payroll statutory calculator, statutory filings, full double-entry/general ledger, automatic GST carry-forward conversion or SaaS subscription system. Those must be separately implemented and verified.

## Local setup (Python 3.12+)

1. Create a virtual environment and install `requirements.txt`. WeasyPrint requires system Pango/Harfbuzz libraries; follow the platform-specific installation instructions at https://doc.courtbouillon.org/weasyprint/stable/first_steps.html.
2. Copy `.env.example` to `.env` locally. For local-only operation set `APP_ENV=development`, `COOKIE_SECURE=0`, `PUBLIC_ORIGIN=http://127.0.0.1:8080` and omit `DATABASE_URL`. Set `SESSION_KEY`, admin email, scrypt password hash, and authorised Graph mail settings. **Do not use a test password or test mailbox for production.** No authentication bypass exists; without configured mail and admin credentials the login is intentionally unavailable.
3. Export the environment securely (e.g. `set -a; . ./.env; set +a` in a trusted local shell), then run `uvicorn app:app --host 127.0.0.1 --port 8080`.
4. Open http://127.0.0.1:8080. Keep scheduler, automated issuance, external AI and mail flags off until the respective release gates pass.

## Railway deployment handoff

The source is deployable using Railpack; no Docker required. No live deployment was made in this session: the available runtime had neither an authenticated Railway CLI nor network DNS to install/connect it, and the Railway connector's source-deployment action requires a connected GitHub repository specified by the owner. Do not deploy over the existing workspace or EUNIFI beta.

- Create a **new private GitHub repo** for this finance module and commit this source, excluding `.env`, local DBs and test artifacts. Connect it to a separate Railway service/project. Provision PostgreSQL and reference its `DATABASE_URL` from the app service. Set `APP_ENV=production`; configure `PUBLIC_ORIGIN` to the exact HTTPS domain; `COOKIE_SECURE=1`; `SESSION_KEY`; admin/password hash; Graph sender and alert email via Railway secrets. The supplied `railway.json` starts one Uvicorn worker and uses `/health`.
- Set `RAILPACK_DEPLOY_APT_PACKAGES` to `libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 libfontconfig1 fonts-dejavu-core` if the PDF runtime needs those libraries; verify the build image and render the PDFs in the deployed environment. Python version can be pinned to 3.12.
- Generate a Railway domain and verify its HTTPS certificate; add `finance.huecycle.in` only with the DNS records that Railway actually supplies. Update `PUBLIC_ORIGIN` to the actual chosen hostname. Verify health, login, protected API and uploads, DB persistence, backup/restore, mail in a test mailbox, scheduler and PDF outputs before activation.
- Configure Graph Entra app permissions using mailbox-scoped authorisation, not a personal mailbox password. Review the provider's costs and security policies. Keep secrets in Railway, not this repository or a chat. The deployment app starts with an empty ledger; sequence numbers must be reconciled against issued invoices before enabling generation.

## Verification evidence

Executed locally on 29 Nov 2026:
- `PYTHONPATH=. pytest -q tests/test_finance.py` — 2 tests passed (one complete API workflow and one arithmetic/date test). The workflow checks unauthenticated rejection, incorrect password, OTP, CSRF, contract source evidence, recurrence deduplication, issue, duplicate prevention, partial payment, receipt, payroll and sign-out. The mail transport is a test double only; no external email delivered. The test uses fictional parties and amounts replicating the ₹3.40L / ₹3.30L reconciliation case.
- `node --check` against generated application JS — passed.
- `PYTHONPATH=. python tests/browser_check.py` — 1440/768/390/320 viewport widths, authenticated data rendering, navigation, onboarding screen and manual light/dark switching passed. Browser loopback was blocked by the runtime; the test uses an offline bridge to actual FastAPI TestClient responses. It does not prove live HTTP/HTTPS transport. Chromium and Playwright are test dependencies only, not required in production.
- Sample invoice, receipt and payslip each rendered to a one-page PDF and inspected visually. These are synthetic QA documents, not client invoices or issued legal records.

## Required release gates before actual company data

1. Deploy to authorised private infrastructure, validate PostgreSQL path (only SQLite was exercised here), migrations and backup/recovery. Implement hardened tenant/role model, independently review XSS/CSRF/auth/upload handling, security/audit logging, rate limits and incident response; test with real browsers and devices.
2. Approve admin and alert mailbox, test genuine OTP and mail, confirm legal issuer/bank details and the next invoice reference. Do not reuse invoice 0040 or insert existing records as new invoices.
3. Implement CA-approved GST invoice template and rules, adjustment/credit note workflow, invoice numbering controls and actual salary statutory/attendance computation; reconcile previous balances with supporting documents. GST issuance remains blocked by code. No tax classification is inferred from payment method.
4. Review AI data-processing permissions before enabling external extraction; validate extraction across real signed contracts and scanned documents. Implement deeper Hues AI and eventual EUNIFI shared auth/tenant infrastructure separately.
5. Import historical records through a controlled migration/reconciliation; first supervised client (Vidona) and payroll run; activate scheduler, per-client auto-issue and email delivery only after checks pass.

## Build provenance

The generated HTML is directly adapted from the approved V6 design rather than a new visual theme. The app uses the earlier isolated Python scaffold instead of the proposed Next.js integration to complete a locally testable first vertical without modifying the existing EUNIFI repository. This is a disclosed engineering choice. `build_ui.py` regenerates the UI using `design/V6.html` (copy your approved V6 prototype there if making design-source changes); the generated app is already included. To run regeneration, install beautifulsoup4. Final licensed typography and physical-device audio/haptics remain unqualified.
