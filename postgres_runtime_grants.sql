-- Run with psql as the dedicated schema owner AFTER offline provisioning.
-- :runtime_role is a role created by the operator, NOT owner/superuser/CREATEROLE/BYPASSRLS.
-- Use a database dedicated to ONE entity; revoke CONNECT from PUBLIC separately.
-- No passwords or role creation in this file. Verify all inherited memberships.
\set ON_ERROR_STOP on
BEGIN;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM :"runtime_role";
GRANT USAGE ON SCHEMA public TO :"runtime_role";
GRANT SELECT ON finance_instance,finance_records,finance_blobs,finance_security,finance_journals,finance_journal_lines,finance_journal_seal_domain,finance_chart_accounts TO :"runtime_role";
GRANT INSERT ON finance_records,finance_blobs,finance_security,finance_journals,finance_journal_lines TO :"runtime_role";
GRANT UPDATE (data) ON finance_records TO :"runtime_role";
GRANT UPDATE (sealed) ON finance_journals TO :"runtime_role";
GRANT DELETE ON finance_security TO :"runtime_role";
COMMIT;
