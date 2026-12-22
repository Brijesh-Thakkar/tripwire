-- Creates the database and its roles (SEC-15, SEC-25). Postgres runs this once, as the superuser,
-- when its volume is empty. Tables come later, from migrations.
\set ON_ERROR_STOP on

-- Keeps a failed statement, which may hold a password, out of the server log.
SET log_min_error_statement = panic;
SET password_encryption = 'scram-sha-256';

\set migrator_password `cat /run/secrets/postgres-migrator.password`
\set pipeline_password `cat /run/secrets/postgres-pipeline.password`
\set api_password `cat /run/secrets/postgres-api.password`

CREATE ROLE migrator LOGIN PASSWORD :'migrator_password'
    NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS;
CREATE ROLE pipeline LOGIN PASSWORD :'pipeline_password'
    NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS;
CREATE ROLE api LOGIN PASSWORD :'api_password'
    NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS;

CREATE DATABASE tripwire;

-- By default anyone may connect to every database and create temporary tables.
REVOKE ALL ON DATABASE postgres, template1, tripwire FROM PUBLIC;
GRANT CONNECT ON DATABASE tripwire TO migrator, pipeline, api;

\connect tripwire

REVOKE ALL ON SCHEMA public FROM PUBLIC;

-- Migrator owns the schema, so only it can create objects there. Each migration grants the other
-- roles what they need on its tables.
CREATE SCHEMA app AUTHORIZATION migrator;
GRANT USAGE ON SCHEMA app TO pipeline, api;

ALTER ROLE migrator IN DATABASE tripwire SET search_path = app;
ALTER ROLE pipeline IN DATABASE tripwire SET search_path = app;
ALTER ROLE api IN DATABASE tripwire SET search_path = app;
