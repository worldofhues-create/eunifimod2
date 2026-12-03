#!/usr/bin/env bash
# ONLY for a disposable CI VM, never a connected business database.
set -euo pipefail
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
for suffix in a b; do
  sudo -u postgres psql -v ON_ERROR_STOP=1 -c "CREATE ROLE hcf_owner_${suffix} LOGIN PASSWORD 'disposable-owner-only'; CREATE ROLE hcf_runtime_${suffix} LOGIN PASSWORD 'disposable-runtime-only';"
  sudo -u postgres createdb -O "hcf_owner_${suffix}" "hcf_test_entity_${suffix}"
  sudo -u postgres psql -v ON_ERROR_STOP=1 -c "REVOKE CONNECT ON DATABASE hcf_test_entity_${suffix} FROM PUBLIC; GRANT CONNECT ON DATABASE hcf_test_entity_${suffix} TO hcf_runtime_${suffix};"
  export HCF_ORG_ID=hue-cycle-labs HCF_ENTITY_ID=studio-${suffix} HCF_DOCUMENT_SERIES="HCL${suffix^^}" PUBLIC_ORIGIN="http://${suffix}.example.test"
  export HCF_INSTANCE_ID
  HCF_INSTANCE_ID=$(python -c 'import uuid; print(uuid.uuid4())')
  export DATABASE_URL="postgresql+psycopg://hcf_owner_${suffix}:disposable-owner-only@127.0.0.1:5432/hcf_test_entity_${suffix}"
  python provision_entity.py --apply
  PGPASSWORD=disposable-owner-only psql -h 127.0.0.1 -U "hcf_owner_${suffix}" -d "hcf_test_entity_${suffix}" -v runtime_role="hcf_runtime_${suffix}" -f postgres_runtime_grants.sql
  export DATABASE_URL="postgresql+psycopg://hcf_runtime_${suffix}:disposable-runtime-only@127.0.0.1:5432/hcf_test_entity_${suffix}"
  # Runtime startup and full posting/portal flow must not require DDL privileges.
  if [ "$suffix" = a ]; then
    python tests/instance_fixture.py first unused "$scratch/a.json"
  else
    python tests/instance_fixture.py second "$scratch/a.json" "$scratch/b.json"
  fi
  # Confirm the restricted role cannot create tables, truncate books, or alter guards.
  python - <<'PY'
from store import tx
from sqlalchemy.exc import DBAPIError
for sql in ('CREATE TABLE prohibited_fixture(id int)','TRUNCATE finance_records','ALTER TABLE finance_journals DISABLE TRIGGER ALL','DELETE FROM finance_blobs'):
    try:
        with tx() as c:c.exec_driver_sql(sql)
    except DBAPIError:pass
    else:raise AssertionError('Runtime accepted forbidden SQL: '+sql)
print('PostgreSQL runtime DDL and delete restrictions PASS')
PY
  # Cross-database connection must be forbidden before the application even starts.
  other=a; if [ "$suffix" = a ]; then other=b; fi
  # Test against the existing other database once both have been provisioned.
  if [ "$suffix" = b ]; then
    if PGPASSWORD=disposable-runtime-only psql -h 127.0.0.1 -U hcf_runtime_b -d hcf_test_entity_a -c 'SELECT 1'; then echo 'Unexpected cross-entity database access' >&2; exit 1; fi
  fi
done
