# HUE CYCLE / Financial OS — R04 release evidence
30 November 2026 | Local engineering candidate | Synthetic fixtures only

## Implemented in this batch

- Legal workspace: upload and inspect source versions, review exact quote/page evidence, propose and cancel renewal/amendment, activate on the stated effective date, archive original terms. Prior issued invoices are retained, outstanding drafts and unbilled work block activation, historical plans are superseded and assignments stopped. New one-time renewal has a distinct occurrence key. Pending effective transitions pause old-version drafting/issuing and scheduled billing. Automation queues deduplicated internal renewal alerts by time band, but never changes legal terms. Contract source text is not cryptographic signature verification.
- Assurance: preflight checks balanced journals, AR/AP controls at reporting cutoff, unresolved clearing (including individually unmatched movements whose net is zero), pending drafts/reported receipts and unmatched bank statement lines. Freeze saves complete immutable review plus SHA-256; posting engine rejects dates in or before the frozen month. No unlock workflow is enabled. This is an administrative posting freeze, not statutory period close or proof of opening balances/tax compliance.
- Accountant workspace `/accounts`: invitation-only email OTP, expiry, revocation invalidating existing sessions, scoped reporting dates, explicitly projected trial balance, P&L, balance sheet, cash flow and journal line records. Opening balances aggregate prior history. No unrestricted files, party identifiers, private memos, salary details or mutations. Date-restricted CSV export. Light/dark/system appearance.
- Sandbox Razorpay settlement: reviewed imported bank credit matched to distinct previously confirmed Razorpay test captures. Net = gross less fees and fee tax. Transaction posts bank and fee expense against clearing; no new revenue or receipt, no ITC claim. Capture, bank reference and settlement ID deduplicated; all writes atomic. No provider settlement API, live capture, refund, chargeback or payout enabled.

## Executed verification

`./verify.sh` (separate database fixture per suite):
..                                                                       [100%]
2 passed in 2.84s
.                                                                        [100%]
1 passed in 2.30s
.                                                                        [100%]
1 passed in 1.72s

`PYTHONPATH=. CAPTURE_R04=1 python -m pytest -q tests/test_controls.py`: 1 passed, including Chromium checks at 1440, 768, 390 and 320 px for new admin views and accountant portal. Browser uses offline bridge to authenticated TestClient responses, not live HTTPS. Tests cover navigation and rendered views, not all browser form submissions. Mail and Razorpay external requests are simulated. No real records, actual payment, mail delivery, government portal access or production deployment.

### Synthetic results

- Original one-time fee INR 1,000 issued in October. New signed renewal INR 1,500 proposed and activated on November 30, generating a distinct new invoice occurrence. Original document remains immutable; renewal does not erase old AR. Unsupported evidence, duplicate transition, early activation, pending drafts and same-version reuse are blocked. A prospective advanced same-model amendment is exercised separately. Fixed-fee amendments/model changes are not qualified.
- Historical posting freeze for September: initially blocked by individually unmatched INR 10 inflow and INR 10 outflow even though clearing nets to zero; passes only after both are mapped. Opening cash INR 1,000 recorded; later November journal leaves the saved September snapshot unchanged. August backdating rejected. October freeze blocked by unresolved draft. Current month freeze rejected.
- Accountant grant October 1–November 30: restricted access and CSV succeed; earlier-period requests rejected, administrator/portal access denied, no private journal metadata, revocation invalidates session.
- Razorpay regression: verified simulated captured INR 340,000; reviewed fee INR 500 plus fee tax INR 100; imported bank credit INR 339,400; clearing closes at zero, gateway expense INR 600 and no duplicate revenue. Wrong amount and duplicate settlement/capture rejected. This is a test-only reconciliation, not a live settlement.

## Decisions and limits

Preserve the single-entity FastAPI/SQLAlchemy architecture, existing V6 Spectrum design and earlier R03 modules. New contract transitions require manual effective-date activation; retrospective changes, hybrid billing, e-signatures, contract termination settlements, sharing historical contract versions to customers, advanced fee adjustments and automated clause/legal review are not qualified. Contract expiry alert is a review prompt, not the contractual notice date. Superseded plan history remains immutable as recorded; complex cross-version work reconciliation requires further build. Admin remains one configured actor; accountant access is date-bounded, not full maker-checker control. Administrative lock cannot be reopened in this candidate. GST issuance and statutory filings remain locked, payroll statutory computation incomplete; external banking, merchant settlement APIs, multi-entity/foreign-currency books, prediction models, full 15-page CFO engine, autonomous agents, installed work companion, production security, PostgreSQL migration/restore and actual provider credentials remain outstanding. No production finance use until qualified. See R03 README and evidence for prior workflow scope.
