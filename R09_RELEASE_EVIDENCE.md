# R09 — Accounting & authority foundation / qualification evidence

Date: 4 December 2026 (IST). Scope: synthetic local SQLite integration and responsive browser checks, cumulative R08 implementation. Source: complete R08 Git bundle, preserved baseline and new R09 commit. No actual business data, live integration, live financial transaction or remote deployment.

## Implemented

- Relational `finance_journals`, `finance_journal_lines`, fixed chart account table and deferred seal-domain constraint. Journal reads now use the relational store; new entries are not duplicated in generic JSON. Legacy JSON entries are archived and reconciled to migrated relational values. Fixed chart and counterparty foreign-key/line constraints preserve existing accounting semantics.
- Positive integer minor-unit amounts; exactly one debit or credit per line; 2–100 lines; unique source reference; database seal checks sum debits = sum credits = header total. Deferred foreign key prevents committing an unsealed header. SQL triggers prevent changes to posted headers, line insertion after sealing, line update/delete, and legacy journal insertion/update/delete. Audit rows are append-only. General record updates reject altered IDs/references.
- Explicit offline legacy journal conversion in one transaction, preserving identifiers, dates, source and line order. Normal app startup refuses incomplete or divergent archive; repeated migration is idempotent. Backups and rollback rehearsal remain operator prerequisites.
- Named internal staff invitation, 24-hour temporary credentials, password plus email OTP, required initial password change, reset and revocation. Owner authentication and previous customer, employee and accountant sign-in paths are preserved. Scoped finance roles default-deny other administrative routes; broad administrator is not a granular permission editor.
- Two-person journal and reversal proposal/review; owner enables independent approval after reviewer enrollment. No self approval or repeat posting. Pending proposals block cutoff freeze, and existing journal date, source, and balance validation re-run at approval. Historical migration commits require owner if governance enabled. The optional legacy direct posting mode remains available until policy enabled; this is an explicit backwards-compatibility decision, not a production control default.
- Control Centre integrated via existing Settings. Existing visual shell is untouched except navigation/settings text. Browser tests exercise invite, enrollment, policy activation, journal preparation and reviewer approval.

## Tests

See `evidence/verify-r09.log` for exact results. Ten API tests in eight isolated modules, three JavaScript syntax checks, original Automation Studio browser checks and new Control Centre browser checks. Legacy modules cover accounting/billing, R03 commercial and workforce workflows, R04 assurance, R05 adjustments, R06 migration/projects, R07 workforce, R08 automation. R09 foundation tests cover staff role/OTP isolation, activation/revocation, password replacement, self-approval rejection, draft vs posting separation, reversal, pending review close blocker, duplicate protection, exact balanced report, SQL mutation/invalid seal attempts, integer precision, fixed chart FK, deferred commit guard, legacy startup migration gate and idempotent archive conversion. Tests use synthetic records and simulated email/Razorpay where applicable. Browser uses an offline bridge because direct network navigation was blocked in the sandbox; no live HTTPS qualification.

## Explicit production blockers

1. Actual PostgreSQL server/driver absent in current runtime. PostgreSQL trigger DDL and the dedicated CI concurrency test have been authored but not run. Do not certify PostgreSQL or deploy this code on real books until that test and complete app regression against PostgreSQL pass.
2. Multi-tenant and multi-entity architecture, relational operational subledgers, granular roles and all-source maker/checker are incomplete; broad admin is intentionally retained for existing workflows. Global advisory lock remains; no concurrency throughput qualification.
3. Separate least-privilege runtime/migration roles, tamper-evident audit anchoring, secrets management, backup/restore rehearsal, security review, and private remote CI still open.
4. GST/TDS, statutory payroll, live bank and payment providers, migration of verified actual records, advanced FP&A, complete CFO Studio, Hues and global accounting remain open.

No remote GitHub repository was created or updated. The downloadable history bundle is the durable local source history. R09 is not a production release.
