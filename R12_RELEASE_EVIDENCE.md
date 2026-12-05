# R12 - Reviewed withholding and tax adjustment controls

Date: 4 December 2026 (IST). Based on canonical R11 `2811056`. No actual business data, payment or filing; all test fixtures and rates synthetic. Existing design is retained. No physical database schema change.

## Implementation and accounting

- Extends the R11 domestic registered B2B service purchase review to an explicit reviewed actual supplier deduction at first book credit, on original invoice date, with no earlier credit/payment/advance. Requires a separately approved effective-dated rule, source PDF for deduction/applicability, confirmed payee status and thresholds, matching supplied PAN, exact arithmetic and reviewed deposit due date. A distinct named administrator approves. No automatic statutory rate, threshold, due date or eligibility determination.
- Approved withholding posts gross expense, net supplier payable, separate TDS payable. Existing no-TDS purchase and payment paths retain behavior. Payable balances and historical close/CFO calculations account for the withheld principal; no duplicate deduction at vendor payment.
- Existing principal deposits are reviewed against imported unmatched primary-bank debits and source challan PDF. Allocate the full amount across up to 50 approved deductions in a single reviewed Act/category, including partial allocations. Reject duplicates, wrong amount, chronology, over-allocation and changed evidence. Independent approval atomically posts liability reduction and bank match. No external bank or tax instruction is sent. Only principal; no interest, penalties, advances, mixed challans, statutory payment verification or correction workflows.
- Book ITC reversal is a separate approved source-linked component adjustment against existing book reclassification. Partial and cumulative reversals cannot exceed original components. Dr 5200 / Cr 1220. No statutory credit claim, reversal filing, reclaim or utilisation. No deletion/overwriting of sealed journals.
- CFO as-of reports show period withholding and deposits, outstanding and overdue principal against manually reviewed due dates, book credit reversal and TDS/ITC GL vs reviewed subledger. Pending dated reviews and mismatches block administrative period freeze. Prior snapshots remain readable; unsupported opening balances remain exceptions.
- New controls appear in the existing Statutory Review workspace; Payables and CFO panels reflect separate withholding. No design system replacement or new external integrations.

## Sources consulted

- Income Tax Department TDS Compliance FAQ: earlier credit/payment event and April 2026 Act transition: https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/tds-compliance
- Income Tax Department Tax Payments FAQ: remittance is linked to deduction event/Act, including transitions: https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/tax-payments-faq
- GST portal GSTR-3B guidance distinguishes reversal, reclaim and utilisation: https://tutorial.gst.gov.in/userguide/returns/Create_and_Submit_GSTR3B.htm. R12 books a reviewed adjustment only; it does not generate statutory return fields.

## Synthetic test scenario

Two reviewed bills, taxable values INR 1,000 and INR 200, illustrate 18% GST and 10% withholding (fixture rates, not prescribed rates). Gross 1,416; TDS payable 120; vendor payable 1,296. A 1,080 vendor payment leaves 216 AP. One INR 90 bank debit allocates 70 to bill 1 and 20 to bill 2; a second INR 30 debit clears the remaining withholding. Book ITC 180 is reclassified and subsequently reversed by 60 (CGST 30, SGST 30), leaving 120. November historical report retains TDS liability 120, AP 1,296 and book ITC 180. December reports TDS payable zero, AP 216, book ITC 120, matched bank records and balanced financial statements. Self-approval, wrong PAN, missing applicability confirmation, wrong components, overpayment, duplicate deposit, mismatched debit, excess reversal, no-CSRF and unauthenticated access are tested.

## Open gates and limitations

No CA qualification, actual legal rate corpus, supplier deduction threshold automation, TAN/challan validity verification, government portals, returns, certificates, TDS adjustments, GST sales issuance, statutory credit/debit notes, offsets or statutory credit utilisation, partial initial book credit eligibility/reclaim, multi-bank support or statutory payroll. Reviewed original invoice date must equal first credit in supported path. Supplier rate rules and evidence are manually approved; PDFs are not independently authenticated by software. Scoped finance maker/reviewer and external accountant/customer portals do not have statutory review permissions; two named owner/administrator identities required. Statement CSV and principal-only matching are local reviewed book evidence, not bank or government certification. Real PostgreSQL server tests, restricted roles, disaster recovery and production security remain unqualified. Multi-currency, group consolidation, broader FP&A/CFO/agents, work companion and production migration are outstanding.

## Verification

`python verify.py --browser` exited 0: 16 automated tests passed across 11 isolated modules, all 16 verification checks passed (including three JavaScript syntax checks and two browser suites). Statutory workspace checked at 1440, 768, 390 and 320 px against authenticated local API responses. No live provider or PostgreSQL server used. Browser verification checks navigation, responsive rendering and source-category selection; new statutory monetary workflows are covered by API integration tests.
