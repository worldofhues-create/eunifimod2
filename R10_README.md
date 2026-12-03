# Hue Cycle Financial OS / R10 — Dedicated entity foundation

Cumulative implementation candidate from canonical R09 commit `597b5f2`. Spectrum design, workflows, financial controls and portal identity are preserved. R10 introduces separately provisioned entity instances, immutable database ownership, explicit schema qualification, and offline SQLite snapshot/restore. **Production mode fails closed.** No shared-database SaaS, legal-entity switching, consolidation, non-INR accounting or statutory qualification is claimed.

## Development and existing workflows

Use the dependency and local-run instructions in `R03_README.md` and the R09 documentation for identity and relational journals. Default development/test settings remain backwards compatible with the legacy Hue Cycle primary instance. Configure a disposable `DATA_DIR`; never point a test at an actual company ledger. `python verify.py --browser` runs isolated synthetic test modules and browser checks. The original UI remains at `/`; Settings displays organisation, entity, document series and accounting currency. Named finance authority remains at `/control`.

## Separately provision a new entity (synthetic local example)

Every independently deployed entity requires its own database, process, domain/origin, owner/staff memberships, session secret, provider credentials and approved issuer details. Use a new, empty database, not a shared schema or another entity's database. A platform operator assigns stable unique organisation/entity slugs, instance UUID and document series; there is no central uniqueness registry or live provisioning API yet. Keep the UUID, origin and series stable and maintain them in secure deployment configuration. Branding remains Hue Cycle, INR only.

```sh
export APP_ENV=development COOKIE_SECURE=0
export DATA_DIR=./data-studio-a
export HCF_ORG_ID=hue-cycle-labs HCF_ENTITY_ID=studio-a HCF_DOCUMENT_SERIES=HCLA
export HCF_INSTANCE_ID=$(python -c 'import uuid; print(uuid.uuid4())')
export PUBLIC_ORIGIN=http://127.0.0.1:8080
# Persist the ID and generate/configure a distinct SESSION_KEY and existing owner settings securely.
python provision_entity.py --apply
uvicorn app:app --host 127.0.0.1 --port 8080
```

Provisioning writes a singleton binding and R10 schema revision, installs the ledger/entity guards, and seeds the fixed chart. New explicit instances do not start before provisioning. Repeat provisioning with identical binding is idempotent; another entity/UUID/series/origin cannot reuse the DB. Run provisioning separately with workers stopped, not during request handling. No automatic rebinding or identifier rewrite is provided. Normal startup of explicitly bound instances only checks schema, chart, binding and required enabled triggers, not DDL. Use an offline repair/review if a guard is missing. Direct DB owner modifications and malicious application code are outside this protection model.

## Adopt the existing Hue Cycle primary R09 database

1. Stop all old web/scheduler workers, take a verified backup and rehearse on a copy. R09 relational ledger migration must already be complete (see `R09_README.md`). Do not mix R09 and R10 workers. Default development mode can recognise the old Hue Cycle tenant; it cannot attach to another explicit instance.
2. Use the original database, `HCF_ORG_ID=hue-cycle-labs`, `HCF_ENTITY_ID=primary`, `HCF_DOCUMENT_SERIES=HCL`, a stable fresh UUIDv4 and canonical `PUBLIC_ORIGIN`. For a PostgreSQL rehearsal use a schema owner on an isolated copy. Run `python provision_entity.py --apply --adopt-legacy`. This operation is restricted to original primary books with no foreign tenant rows and preserves historical records, journal IDs and references. Existing sessions and OTPs are cleared; log in again. It cannot relabel another entity. Issuer/PAN/bank/provider settings are still separately authorised environment settings.
3. Compare historical financial statements, control accounts, opening balances, journals, documents and source evidence in the copy. Restart only R10 after review. The program refuses a mismatch rather than modifying ownership. Do not roll back the app alone after posting new transactions; recovery must restore a consistent database and application version with an intervening-transaction review.

## PostgreSQL staging and least privilege (not yet executed here)

Provision an **empty dedicated database** using an operator-controlled schema owner, then use a fresh distinct runtime role with no superuser, CREATEROLE, CREATEDB, BYPASSRLS, schema ownership or inherited broad grants. Revoke CONNECT from PUBLIC and grant only the entity's owners/runtime roles. `postgres_runtime_grants.sql` sets table/column-level grants for that database's public schema after provisioning. It deliberately permits no chart/binding edits, DDL, record deletes or journal deletes. A runtime must use its own database credentials, not the provisioning credentials. Verify effective privileges and role memberships independently. Staging requires explicit identity, PostgreSQL, secure cookies, HTTPS origin and a 32-byte hex SESSION_KEY; use only synthetic records and disabled external delivery. Railway and any other hosting must route the canonical Host header, not a caller-controlled tenant header. No external infrastructure is provisioned by this package.

The GitHub Actions PostgreSQL qualification workflow installs a disposable server, runs concurrent sealed posting tests, the applicable inherited full application regressions in independent empty `hcf_test_*` databases, and two complete entity workflows under distinct restricted runtime roles with SQL privilege tests. A legacy raw SQLite conversion and SQLite's fractional-storage guard remain SQLite-specific. PostgreSQL BIGINT casts may convert fractional source values; application amount/ledger validation is mandatory. These PostgreSQL jobs **have not been run in this environment**; the server/driver were absent and package hostname resolution failed. The default advisory lock is still database-wide. Actual PostgreSQL migration, concurrency under workload, backup/restore and role validation must pass before commissioning.

## Offline SQLite snapshot and restore rehearsal

With workers stopped, `offline_snapshot.py` provides development-only consistent backup, integrity checks, sealed journal verification, row counts, entity binding and SHA-256 manifest. It creates a **new** private output directory; it excludes session/challenge/rate-limit records from the copy, not the source. It never uploads, encrypts or schedules backups. Snapshots contain confidential financial and personnel records; store only in an appropriately access-controlled encrypted location. SHA-256 checks detect corruption, not an attacker able to rewrite the file and manifest.

```sh
python offline_snapshot.py backup --source ./data-studio-a/finance.db --bundle ./backup-a
python offline_snapshot.py verify --bundle ./backup-a
python offline_snapshot.py restore --bundle ./backup-a --restore-dir ./restore-a
```

Run with the same entity config and no DATABASE_URL. The restore directory must not exist. Verify report balances and original document hashes on restored books before considering recovery. Never use this tool for PostgreSQL; real PostgreSQL point-in-time backup and recovery drills remain open.

## Release boundaries

R10 provides dedicated entity isolation, not multi-tenant SaaS with shared organisation memberships, SSO, tenant switching, central billing, multiple entity access or consolidated financial statements. JSON operational records, fixed chart, global per-database transaction lock, broad admin and partial maker-checker remain. Static Hue branding is intentional. Email/Razorpay tests use test doubles; live providers, GST/TDS, payroll and full FP&A remain unqualified. `APP_ENV=production` rejects startup in this release; changing to development is not a production workaround. See `RELEASE_EVIDENCE.md`, `RELEASE_GATE.json` and the verification logs.
