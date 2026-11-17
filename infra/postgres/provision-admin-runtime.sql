-- Operator-only, after migrations. Never invoked automatically on development.
-- psql -v runtime_role=naijanews_runtime -f provision-admin-runtime.sql
-- Run as the schema owner/migrator. Runtime receives no ownership or memberships.
\set ON_ERROR_STOP on
BEGIN;
SELECT format('CREATE ROLE %I NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS NOREPLICATION', :'runtime_role')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'runtime_role') \gexec
SELECT set_config('naijanews.runtime_role', :'runtime_role', true);
DO $$
DECLARE r record;
BEGIN
  SELECT * INTO STRICT r FROM pg_roles WHERE rolname = current_setting('naijanews.runtime_role');
  IF r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolbypassrls OR r.rolinherit OR r.rolreplication
     OR r.rolname = current_user
     OR EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid)
     -- Includes database, schema, relation, function and type ownership. A database
     -- owner implicitly controls pg_database_owner even without a membership row.
     OR EXISTS (SELECT FROM pg_shdepend WHERE refclassid = 'pg_authid'::regclass
                AND refobjid = r.oid AND deptype = 'o')
  THEN RAISE EXCEPTION 'Runtime role must be unprivileged, non-owning and have no memberships'; END IF;
END $$;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SELECT format('REVOKE ALL ON SCHEMA public FROM %I', :'runtime_role') \gexec
SELECT format('GRANT USAGE ON SCHEMA public TO %I', :'runtime_role') \gexec
SELECT format('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO %I', :'runtime_role') \gexec
SELECT format('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO %I', :'runtime_role') \gexec
REVOKE ALL ON audit_log FROM PUBLIC;
SELECT format('REVOKE ALL ON audit_log FROM %I', :'runtime_role') \gexec
SELECT format('GRANT SELECT, INSERT ON audit_log TO %I', :'runtime_role') \gexec
COMMIT;
