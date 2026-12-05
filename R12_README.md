# Hue Cycle Financial OS / R12 - Reviewed withholding and tax adjustment controls

Cumulative application based on canonical R11 commit `2811056`. Existing Spectrum shell, relational journals, dedicated entity isolation, previous portals and automation remain. Production mode remains blocked. No tax rate is seeded or represented as legally qualified. All amounts are exact integer paise. See R11_README.md for the earlier review workflow and R10_README.md for local provisioning.

## Run and verify

Use a disposable development database and synthetic identities; install `requirements.txt` and test/browser dependencies (`pytest`, BeautifulSoup, Playwright, Chromium). `python verify.py --browser` isolates fixtures and excludes real credentials. Actual PostgreSQL tests are prepared in CI, not locally qualified. No government portal or live provider is contacted. Never run verification against company data.

## Statutory workspace

Open Finance / All tools / Statutory review. Use owner or named administrator and a different named administrator for approval. Set the reviewed entity `ISSUER_GSTIN`; registration/PAN format validation is not official verification. R11 domestic registered B2B ordinary forward-charge services restrictions remain. Sales assessment does not issue an invoice. Source PDFs are retained with SHA-256 and require independent review of their content and authenticity.

### Supplier withholding at first credit

1. Upload the original supplier bill, reviewed rule source and separately reviewed withholding/applicability evidence. Independently approve applicable effective-dated GST and TDS category rules. For this path, original invoice date equals first actual book credit/deduction date; earlier credits, payments, advances and later withholding corrections are unsupported.
2. Prepare a supplier bill with TDS. Confirm no earlier credit/payment, reviewed cumulative thresholds, payee status and legal applicability; enter supplier PAN, actual principal deduction, approved category rule, reviewed remittance due date and rationale. The rule and supplied base must reproduce the entered amount; no automatic threshold or due date inference.
3. A different administrator approves. Journal: Dr operating expense gross, Cr trade payables gross less withheld, Cr TDS payable withheld. Expense includes purchase GST until separately reviewed ITC reclassification. Vendor bill retains gross and withheld amounts; supplier payments cannot exceed net AP. The withholding liability is distinct from vendor AP and customer TDS receivable. Previous no-TDS bills remain unchanged.

### Review existing principal deposits

Import the normalised bank statement through Treasury / Bank reconciliation; upload the reviewed challan PDF. Prepare a deposit against exactly one unmatched primary-bank debit and allocate the entire principal to 1-50 posted deductions sharing the same reviewed Act and withholding category. Partial allocations are allowed. Reject duplicate bank lines, references and evidence, mismatched sums, invalid chronology and excessive allocations. Another administrator reviews the unchanged facts and approves. An atomic Dr TDS payable / Cr bank clearing journal and its reviewed bank match settle the selected amounts. No money movement, challan creation or official confirmation is initiated. Interest, penalty, mixed-tax deposits, corrections, official challan matching, returns and certificates are outside scope. Pending reviews have no book effect.

### Reverse book input credit

Upload separate reviewed reversal evidence. Select a previously approved R11 full-amount book reclassification, enter component amounts within its unreversed credit and the accounting date. Independent review posts Dr operating expense / Cr input credit, preserving the original source/journal. Partial and multiple reversals are supported within original amounts. No statutory filing, reclaim, utilisation, supplier credit note or legal eligibility determination is performed.

### CFO and period assurance

Monthly reports and saved provisional PDF/JSON snapshots include supplier withholding movements, overdue principal versus reviewed due dates, net book input credit and ledger/subledger control balances. Historical period views use dated approved postings, not present-day payable counters. New pending dated tax reviews and unmatched tax control accounts block administrative period freeze. Opening/migrated tax balances outside the new source subledger must be reviewed; no automatic reconciliation/write-off. Prior snapshots are preserved.

## Upgrade and rollback

No physical schema change; R10 schema revision 10 remains. Stop workers, back up, test the new code against a disposable copy and compare historical balances and document IDs. Existing R11 no-withholding purchases are read as zero withheld. Do not mix R11 and R12 workers or roll back the application alone after new R12 postings. Use coordinated database and application restoration and reconcile intervening transactions.

See RELEASE_EVIDENCE.md and RELEASE_GATE.json for tested scope and unqualified capabilities. India statutory compliance, GST sales documents, government verification/filing, tax utilisation, full payroll, PostgreSQL and production remain open gates.
