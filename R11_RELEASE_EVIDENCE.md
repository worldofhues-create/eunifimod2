# R11 - Indian statutory review foundation / qualification evidence

Date: 4 December 2026 (IST). Based on canonical R10 commit `61c8d5c`. All fixtures are synthetic and rates illustrative, not legal advice or CA qualification. No production deployment, actual company data, filing or payment.

## Implemented

- Private PDF source register with SHA-256 and category checks. Source evidence is manually reviewed; authenticity, contents and legal eligibility are not automatically verified.
- Effective-dated GST SAC and expected non-salary TDS rules; no preseeded rates, independent named administrator approval, overlap rejection and retained decisions. TDS expected event is the earlier of supplied reviewed credit/payment dates, selecting Income-tax Act 1961 or 2025 across 1 April 2026. No automatic withholding threshold or category determination.
- Domestic registered B2B forward-charge, non-SEZ service draft assessment: CGST/SGST or IGST components, invoice-total comparison, expected withholding and expected net; approved source rule checks and recalculated fingerprint on independent review. Unissued sales assessments do not post tax or revenue and cannot issue statutory documents. Intra-UTGST and special supplies are blocked or outside scope. GSTIN format validation does not establish official registration.
- Supplier invoice workflow for reviewed no-TDS service purchases: original document references, verified arithmetic, duplicates rejected, pending proposals have no book effect. Independent approval posts gross expense and AP, retaining source links and components. Existing AP payment/clearing and close controls continue to apply.
- Separate full-amount book ITC reclassification only after a second independent approval, supporting GSTR-2B PDF and manual confirmation of matching invoice, receipt and eligibility. Dr 1220 / Cr 5200. It is a provisional accounting operation, not filing, eligibility determination by software, or credit utilisation. No partial eligibility, reversals or statutory settlement. Existing aggregate GST GL accounts remain; component subledgers are stored with source records.
- Pending dated tax reviews block period freeze; provisional CFO monthly JSON, dashboard and PDF include period supplier tax/ITC component totals. No approved board pack or government connection. Statutory Review reuses Spectrum shell, no general redesign.
- Tax actions require owner or named administrator and independent preparer/reviewer identities. The existing scoped finance maker/reviewer and external portals cannot access this module. All statutory records remain in R10 entity-bound record store; relational journals are sealed as before.

## Sources consulted

- Income Tax Department, TDS Compliance FAQs, transition between Acts and earlier credit/payment trigger for non-salary transactions: https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/tds-compliance
- CBIC, IGST Act sections 7, 8 and 12, supply/location distinction: https://cbic-gst.gov.in/hindi/IGST-bill-e.html
- GST portal GSTR-2B FAQs: https://tutorial.gst.gov.in/userguide/returns/FAQ_gstr2b.htm (matching does not independently establish all conditions of eligibility).

## Qualification coverage

Synthetic test checks independent approval (including self-approval denial), effective interval overlap, 2026 transition, split amounts, wrong scope/POS/rule and expected withholding mismatch rejection, unchanged sales draft and GST issuance denial, duplicate supplier reference, no withholding scope enforcement, no posting before approval, sealed AP journal, no duplicate ITC, eligibility attestations, period review blocker, payable payment ceiling, report reconciliation, unauthenticated and CSRF rejection. Example: INR 1,000 service + 180 GST = 1,180 payable, followed by separate INR 180 book reclassification: expense 1,000 and input-credit asset 180; payable stays 1,180. Synthetic test settles 500 leaving 680 open. CFO and TB balance. No current legal rate is asserted.

## Open gates

- Real PostgreSQL server tests, production database/backup/security, remote repository/CI and pilot. No change to R10 schema version; no production activation permitted.
- Complete CA-qualified GST sale issuance and legal document content, registration verification, current effective rates and applicability, statutory credit/debit notes, component GL controls, ITC reversal/utilisation, GSTR-1/3B/2B actual integrations and filing; non-salary TDS thresholds, classification, deduction/payable/settlement/certificates and official reconciliation, payroll TDS and other statutory payroll, global packs.
- Fixed assets/depreciation, multi-bank/currency, live integrations, deeper workforce/project/legal and approvals, universal automation, integrated FP&A/board report, Hues agents, external portals and actual historical migration. Rule supersession and statutory corrections need additional controls.

## Final verification

`python verify.py --browser`: 15 automated tests passed across 10 isolated modules; all 15 verification checks exited 0, including JavaScript syntax and both browser suites. Statutory workspace responsive checks passed at 1440, 768, 390 and 320 px. Logs accompany the release. PostgreSQL CI is prepared but not executed.
