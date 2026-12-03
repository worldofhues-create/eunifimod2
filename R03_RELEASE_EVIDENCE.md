# HUE CYCLE / Financial OS — R03 release evidence
29 November 2026 | Local engineering candidate | Synthetic fixtures only

## Executed qualification

| Test | Result |
|---|---|
| R02 regression suite (billing, payroll, journals, portal, test gateway, reports) | 2 passed |
| R03 extended end-to-end suite | 1 passed |
| Administrator + customer + employee browser integration | Passed for the exercised views at 320, 390, 768, 1440 px |
| R02 administrator browser regression | Passed at 320, 390, 768, 1440 px |
| JS syntax and Python module compilation | Passed |

The R03 end-to-end suite covers: advanced contract onboarding; legacy fixed billing blocked; source quote validation; rate plan overlap; distinct service/milestone; employee invitation/OTP; session survives logout and reauthentication; duplicate check-in; cross-employee check-out/assignment rejection; explicit event-only location consent; non-overlap of submitted time; billable-minute cap; cost snapshot; duplicate bill and fee ceiling; invoice issue and separate revenue recognition; milestone idempotency; scoped customer work; AP accrual/partial disbursement/control-account guard; forecast math, versions, no ledger posting; provisional PDF snapshot and immutable saved assumptions; bank CSV deduplication/conflicting reference, matching and duplicate rejection; stale forecast flag; TDS evidence review and wrong-amount rejection; scoped tax document and CSV export; AP control reconciliation; own payslip access and cross-employee denial; employee revocation. Browser check navigated new modules and authenticated API-backed employee and customer views via offline TestClient bridge. It does not establish live transport, real device location capture, or form submission via every browser control. Provider mail remains a test double; Razorpay regression uses test doubles.

## Synthetic workflow checks

- Hourly contract: ₹2,000/h × 90 approved billable minutes = ₹3,000 invoice draft. Loaded rate ₹500/h gives ₹750 cost allocation. A second 120-minute approved record would exceed the ₹5,000 total fee ceiling and billing is blocked. Invoice issuance and recognition remain separate.
- Accepted milestone: ₹12,000 draft, duplicate occurrence blocked.
- Vendor bill: ₹10,000 accrued, ₹4,000 confirmed paid, ₹6,000 AP outstanding. Import of bank statement alone leaves ledger cash unchanged; reviewed mapping posts ₹4,000 bank outflow and clears the source movement.
- Cash model: ₹1,00,000 opening recorded cash; 13 weeks of ₹10,000 collections and ₹10,000 operating outflow. Base closes ₹1,00,000; downside 50% collections and 110% operating cost closes ₹22,000, ₹28,000 below a ₹50,000 reserve. Later ₹4,000 bank movement marks old forecast stale; revised reserve creates a new snapshot, not overwritten history.
- TDS: ₹30 confirmed on ₹3,000 invoice; mismatched ₹31 evidence rejected as matched. Reviewed ₹30 evidence is labelled `matched_supplied_evidence` while official verification remains `not_verified`.

## Decisions and limitations

Retained R02 single-entity FastAPI/SQLAlchemy code and V6 interface. New advanced-billing contracts use zero fixed fee to prevent duplicate invoicing; hybrid amendments not qualified. No native or installed background companion. Bank import limited to primary account 1100 and one-to-one matching. Tax evidence requires review; no official portal connectivity or filing; statutory GST issue locked. Cost allocations are not actual ledger costs, forecast assumptions not actuals or predictions. No live provider credentials, real company records, external mail, financial transfers or production deployment. See README for outstanding engineering, security, jurisdiction and infrastructure gates.
