-- Fresh local volumes only. Versioned migrations follow in later tasks.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS raw;
CREATE TABLE IF NOT EXISTS raw.objects (
    digest text PRIMARY KEY CHECK (digest ~ '^[0-9a-f]{64}$'),
    byte_size bigint NOT NULL CHECK (byte_size >= 0),
    published_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS raw.development_checks (
    check_id text PRIMARY KEY,
    digest text NOT NULL REFERENCES raw.objects(digest),
    dagster_run_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
