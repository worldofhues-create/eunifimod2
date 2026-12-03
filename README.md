# Hue Cycle Financial OS / R09 — Accounting & authority foundation

Cumulative, locally verified, single-entity implementation candidate based on the canonical R08 reconstructed Git history. The approved Spectrum/V6 operational interface, customer, employee and accountant portals are retained. This release adds a dedicated Control Centre and a relational journal store. **Do not deploy against live accounts yet.** See `RELEASE_EVIDENCE.md` and `RELEASE_GATE.json`.

## Start a synthetic or new empty local instance

Follow `R03_README.md` for dependencies and local configuration and the example `.env.example`. R06 migration, R07 workforce and R08 automation documentation are included. Keep external providers and scheduler disabled until reviewed. Existing administrative sessions are invalidated by the new identity version check; sign in again using the existing owner credentials.

The core web UI remains available at `/`. Settings > Control centre opens `/control`. The Control Centre uses the established Ink Black/Diamond White palette and system appearance; it is a supplemental restricted workspace, not a redesign.

## Upgrade existing R08 database (offline only)

1. Stop every old web and scheduler worker. Do not run R08 and R09 against one database concurrently.
2. Take a consistent database backup, including SQLite WAL contents via the SQLite backup API, or a PostgreSQL logical backup. Verify restoration in a separate database before migration.
3. Set the existing database connection in a secure environment. Run `python migrate_ledger.py --apply` as a separate maintenance operation, not as part of an application worker. The command preserves the archived JSON entries, references, journal IDs, dates, timestamps, party dimensions and amounts. Unbalanced, unknown-account or incompatible entries abort the transaction. Re-running is idempotent.
4. Compare journal counts, control accounts, previous report snapshots and reconciled trial balances in a staging copy. The normal R09 startup refuses an unconverted or inconsistent legacy archive. The application cannot start with offline-migration mode enabled.
5. Restart only the R09 workers after validation. Reverting the application alone to R08 is **not** safe after posting new relational entries. Restore the consistent pre-upgrade backup if rollback is necessary, with appropriate review of subsequent transactions.

For PostgreSQL, stop at staging until its separate integration and backup/restore tests pass. The migration does not reconstruct missing accounting records, certify statutory figures or map a new legal entity.

## Named finance principals

The environment-configured owner remains the bootstrap authority. In Control Centre the owner creates named `administrator`, `finance_maker` or `finance_reviewer` accounts. A high-entropy temporary password is shown once, with 24-hour expiry. Share it privately through a separate secure channel. Login uses password plus email OTP. New staff must set a personal password before any financial data is available and then sign in again. Reset or revoke invalidates existing sessions and pending OTP challenges by changing the principal version. Already-running operations may complete; session revocation is not a distributed transaction cancellation mechanism.

- Owner: staff lifecycle and the existing broad administrative powers; can prepare or independently review a journal, never both.
- Administrator: existing broad operational admin access; no staff provisioning or governance activation/review. Under enabled journal governance, historical migration commit also requires owner access.
- Finance maker: scoped books and proposal queue access; prepare journals/reversals; no full operations, files or direct postings.
- Finance reviewer: scoped books and proposal queue access; approve/reject proposals from another principal. Cannot prepare proposals or mutate operational records. Finance roles can see posted journal details, including confidential financial memos. They are not customer or employee roles.
- Customer/employee/external-accountant permissions and distinct sessions remain as previously implemented.

Enable mandatory manual-journal approval only after a reviewer is enrolled. Owner activation is persistent and cannot be disabled through the UI. `JOURNAL_APPROVAL_REQUIRED=1` can also force this control. Existing direct manual posting/reversal routes are blocked under this policy; the Control Centre proposal flow posts only on approval. Submission never changes balances, approvals are deduplicated, and posting-time period restrictions are revalidated. Close review blocks on unresolved proposals at the cutoff. This separation of duties covers manual journals and their reversals, not all source-driven financial events, historical journal imports, payments, payroll, or taxation. Those require subsequent qualification.

## Verification

`./verify.sh` runs isolated synthetic regression modules (separate process, independent SQLite fixtures, no inherited provider/database credentials). `./verify.sh --browser` includes Studio and Control Centre checks with Playwright and Chromium. Do not run all legacy pytest modules in a shared interpreter; each configures its database during import. Browser tests use local authenticated API responses over an offline bridge, not a live deployment.

A separate `tests/postgres_qualification.py` tests sealed ledger storage, concurrent duplicate prevention and SQL guards on an explicitly disposable empty PostgreSQL database named `hcf_test_*`. It refuses a non-empty database; never run it against real accounts. Set `HCF_TEST_POSTGRES_URL` only to that dedicated test database. The accompanying GitHub Actions workflow uses a disposable PostgreSQL installation. This job and its PostgreSQL DDL are **unqualified in the current runtime**; no remote CI has run.

## Scope limits

One legal entity, one fixed INR chart, one hardcoded tenant, JSON storage for non-journal records, coarse transaction/advisory locking. No SaaS isolation, shared EUNIFI identity, SSO/TOTP/WebAuthn, independent security audit, data-at-rest key management, complete reconciliation/close, statutory approval or live integration qualification. The database constraints protect against normal invalid writes, not database owners who can change schema/disable integrity controls. Audit rows are append-only by database guard, not cryptographically signed or independently anchored. Full reporting remains provisional. R09 is a prerequisite for those workstreams, not their completion.
