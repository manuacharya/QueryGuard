#!/bin/sh
psql -X -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv reader_password QUERYGUARD_READER_PASSWORD
CREATE ROLE queryguard_reader LOGIN PASSWORD :'reader_password';
REVOKE CONNECT, TEMPORARY ON DATABASE queryguard FROM PUBLIC;
GRANT CONNECT ON DATABASE queryguard TO queryguard_reader;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
CREATE SCHEMA retail;
GRANT USAGE ON SCHEMA retail TO queryguard_reader;
ALTER ROLE queryguard_reader IN DATABASE queryguard SET search_path = pg_catalog, retail;
ALTER ROLE queryguard_reader SET default_transaction_read_only = on;
ALTER ROLE queryguard_reader SET statement_timeout = '3s';
ALTER ROLE queryguard_reader SET lock_timeout = '500ms';
ALTER ROLE queryguard_reader SET idle_in_transaction_session_timeout = '5s';
ALTER ROLE queryguard_reader SET work_mem = '4MB';
ALTER ROLE queryguard_reader SET temp_file_limit = '64MB';
ALTER ROLE queryguard_reader SET max_parallel_workers_per_gather = 0;
SQL
