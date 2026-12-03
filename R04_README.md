# Hue Cycle Financial OS — R04 / Commercial continuity and assurance

Local implementation candidate, not production-qualified accounting software. Preserves R03 and V6 Spectrum.

## Run and verify

Follow `R03_README.md` for environment setup, local FastAPI start, configured admin password + email OTP, dependencies, deployment blockers and required operational controls. Do not expose this release or insert actual client/employee records before production security, privacy, accounting and provider qualification. No real credentials or ledger data are packaged. Use `./verify.sh` for isolated synthetic API tests. Optionally install Playwright and Chromium and run `PYTHONPATH=. CAPTURE_R04=1 python -m pytest -q tests/test_controls.py` for responsive bridge checks; screenshot paths default to `/mnt/data`.

## R04 entry points

Admin > More > Legal & renewals, Assurance & accountant, Gateway settlements. Accountant portal `/accounts`; existing `/portal` and `/people` remain. `controls.py` registers the new endpoints. New records are additive in the existing JSON record store. `books.py` enforces the historical freeze and clearing account control. `build_ui.py` regenerates the admin and login shells (BeautifulSoup needed); the generated HTML is included. Reuse `design/V6.html` as the approved design source.

- Contract amendments and renewals: upload signed replacement in Legal, inspect clauses, propose approved effective-date terms, activate on that exact date once all blockers clear. For missed activation, cancel/re-propose after reviewing prior obligations; no retrospective automatic changes. Renewed once agreements have a distinct occurrence; recurring months cannot collide with past invoices; only same-model prospective recurring/advanced amendments are supported. New rate plans/assignments require review. Auto-issuance and contract sharing are reset to off on activation.
- Administrative freeze: review completed month in Assurance. Freeze all accounting dates through month end after checks pass; immutable review/hash retrievable by admin. This is irreversible through current UI/API and not statutory approval. Test in isolated database before any use.
- Accountant grant: select authorised name/email, reporting interval, expiry and purpose. OTP and invitation delivery require approved mail integration. Scoped report includes aggregate opening history; CSV and journal lines are projected, not source records. Revoke to invalidate access.
- Sandbox settlements: only `RAZORPAY_TEST_ENABLED=1` with test key configuration and a verified test capture; import normalised primary-bank CSV, then review a settlement against its credit and captures. No live transfers or provider settlement retrieval. Never mix sandbox records with actual accounting records.

Read `RELEASE_EVIDENCE.md` for executed tests, design decisions and outstanding gates; `R03_README.md`, `R03_RELEASE_EVIDENCE.md` and prior documents preserve previous release history. Full production qualification remains mandatory.
