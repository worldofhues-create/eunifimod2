# Hue Cycle Financial OS — R05 / Adjustments & treasury integrity

Local engineering candidate. Not production-qualified. Extends R04 and preserves V6 Spectrum.

## Run and verify
Use R03_README.md for environment, Python/FastAPI setup, test/production configuration and dependencies. Review R04_README.md for retained legal lifecycle, assurance and accountant access. Do not expose the application or insert actual client/employee/financial records until the production gates pass. No live credentials or ledger database are packaged. Run `./verify.sh` (isolated synthetic fixtures). Optional responsive verification: install Playwright + Chromium and run `PYTHONPATH=. CAPTURE_R05=1 python -m pytest -q tests/test_adjustments.py`; test screenshots saved to /mnt/data. Run `python build_ui.py` to rebuild the original Spectrum shell (BeautifulSoup required); generated HTML is included.

## R05 workflow
- Admin > More > Credits & refunds: issue commercial credit on an eligible posted non-tax invoice. Enter customer-safe reason/authority reference and attach approval PDF. Original invoice remains immutable. Do not use for statutory GST credit notes or TDS adjustments. Resolve pending payment evidence and links first.
- For excess credit after receipt, an open refund liability is created. Import independently verified primary-bank statement debit, verify beneficiary and authority, then record partial/full refund against the credit. No transfer is executed here.
- Payments: reject incorrect unposted proof with reason. Posted receipts require future controlled correction flow.
- Bank reconciliation: group exact same-direction, same-flow-class unmapped source journals against one imported line. Existing single-match path retained.
- Gateway settlements: sandbox only. Verify an existing processed Razorpay refund ID against the corresponding test capture; no refund creation. Match captures and/or refunds, fees and fee tax to an imported signed-direction bank line. Debit and credit supported, zero-net blocked. Never mix actual data with sandbox database. No external delivery for new sandbox adjustment documents.
- Customer portal: invoices/payments include authorised adjustment documents and date-filtered CSV; customer PDF statement separates receivables and refund obligations.
- CFO Studio and Assurance: as-of receivable and refund control balances, reconciliation flags, locked historical dates. New report snapshots include these controls; old snapshots are unchanged.

See RELEASE_EVIDENCE.md for exact tests, synthetic results and remaining limits. Prior release notes are retained. The release does not qualify statutory compliance, production security, external providers, multi-bank, multi-entity or global accounting.
