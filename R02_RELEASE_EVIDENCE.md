# Hue Cycle Financial OS / R02 — release evidence

29 November 2026 | Locally tested implementation candidate

## Built and verified

| Control | Observed local result |
|---|---|
| Existing onboarding, invoice, receipt and payroll workflow | Pass |
| Invoice posting to receivable and deferred revenue | Pass |
| Receivable reconciliation | 340,000 gross less 330,000 cash less 3,400 recorded withholding = 6,600 INR |
| Revenue recognition | Separate acceptance operation; duplicate/excess recognition rejected |
| Balanced journals and three statements | Pass; unbalanced journal rejected |
| Manual journal reversal | Pass; duplicate reversal rejected |
| Bank clearing | Exact amount + unique bank reference required; duplicate mapping rejected |
| Customer invitation, OTP, private documents | Pass using two synthetic customers |
| Customer cross-access and access revocation | Denied as expected |
| Payment-proof upload | Reported only; invoice balance unchanged until confirmation |
| Customer PDF/CSV statements | Generated from actual test ledger |
| Razorpay test link and capture validation | Provider test doubles, valid signature + capture/link checks exercised |
| Razorpay duplicate event and duplicate payment | Rejected/deduplicated as expected |
| CFO Studio monthly snapshots | Posted figures; no synthetic reference data mixed into runtime |
| Snapshot deduplication and immutability after subsequent transactions | Pass |
| Responsive admin and customer views | 320/390/768/1440 px, no horizontal page overflow in tested views |
| PDF review | Synthetic statement and CFO snapshot rendered and visually inspected |

Tests: `CAPTURE_PORTAL=1 PYTHONPATH=. pytest -q tests/test_finance.py` — 2 passed; `PYTHONPATH=. python tests/browser_check.py` — passed; `node --check live.js` — passed. Browser integration via actual TestClient response bridge, not live network. External mail and Razorpay calls mocked; no production connectivity qualification.

## Not finished / release gates

- PostgreSQL, formal migrations, security, role and tenant/entity authority, audit immutability, backups, historical opening balances and operational-record migration; no production deployment.
- Statutory GST/TDS rules and official reconciliation; GST issue remains locked. Payroll statutory calculations, credit/debit notes, complete close and filing controls.
- Full chart, AP/purchases/vendors/assets, multi-bank feeds and split settlement reconciliation; live Razorpay, settlements and charges/refunds; multi-currency/global books.
- Work and people portal, authorised background companion, service/hourly billing, time-cost allocation; driver-based FP&A, complete 15-page dynamic approved CFO report; autonomous Hues workflows.
- Licensed brand fonts and physical-device haptic/audio qualification.

The release retains the V6 admin interface and extends the isolated FastAPI/SQLAlchemy single-entity candidate. It is not yet the final globally autonomous architecture. The bundled CFO reference material is synthetic and not a live report. See README.md in the package for exact configuration and scope.
