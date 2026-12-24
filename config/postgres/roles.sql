-- Adds the roles that came after init.sql. Runs as the superuser at every start, because init.sql
-- runs only on an empty volume. Running it again changes nothing.
\set ON_ERROR_STOP on
SET log_min_error_statement = panic;
SET password_encryption = 'scram-sha-256';

\set storage_password `cat /run/secrets/postgres-storage.password`

SELECT 'CREATE ROLE storage' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'storage')
\gexec
ALTER ROLE storage LOGIN PASSWORD :'storage_password'
    NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS;
GRANT CONNECT ON DATABASE tripwire TO storage;
GRANT USAGE ON SCHEMA app TO storage;
ALTER ROLE storage IN DATABASE tripwire SET search_path = app;
