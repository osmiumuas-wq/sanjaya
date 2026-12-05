-- Fresh local volumes only. Versioned migrations follow in later tasks.
-- Preserves existing raw.objects and raw.development_checks for T0.2 check_stack.py.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS timemachine;
CREATE SCHEMA IF NOT EXISTS market;
CREATE SCHEMA IF NOT EXISTS ledger;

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

CREATE TABLE IF NOT EXISTS raw.eod_receipts (
    receipt_digest text PRIMARY KEY REFERENCES raw.objects(digest),
    raw_sha256 text NOT NULL REFERENCES raw.objects(digest),
    provider text NOT NULL CHECK (length(trim(provider)) > 0),
    exchange text NOT NULL CHECK (exchange IN ('NSE', 'BSE')),
    isin text NOT NULL CHECK (isin ~ '^[A-Z]{2}[A-Z0-9]{9}[0-9]$'),
    symbol text NOT NULL CHECK (length(trim(symbol)) > 0),
    window_start date NOT NULL,
    window_end date NOT NULL CHECK (window_end >= window_start),
    observed_at timestamptz NOT NULL,
    raw_size bigint NOT NULL CHECK (raw_size >= 0),
    parser_revision text NOT NULL CHECK (length(trim(parser_revision)) > 0),
    timestamp_convention text NOT NULL CHECK (length(trim(timestamp_convention)) > 0),
    adjustment text NOT NULL CHECK (adjustment IN ('unknown', 'unadjusted_requested')),
    archived_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS timemachine.snapshots (
    sequence bigint PRIMARY KEY CHECK (sequence >= 1),
    committed_at timestamptz NOT NULL,
    snapshot_digest text NOT NULL UNIQUE CHECK (snapshot_digest ~ '^[0-9a-f]{64}$'),
    manifest jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS timemachine.source_versions (
    source_id text PRIMARY KEY CHECK (length(trim(source_id)) > 0),
    fact_id text NOT NULL CHECK (length(trim(fact_id)) > 0),
    snapshot_seq bigint NOT NULL REFERENCES timemachine.snapshots(sequence),
    content_digest text NOT NULL REFERENCES raw.objects(digest),
    receipt_digest text NOT NULL REFERENCES raw.eod_receipts(receipt_digest),
    valid_from date NOT NULL,
    valid_to date CHECK (valid_to IS NULL OR valid_to >= valid_from),
    received_at timestamptz NOT NULL,
    known_at timestamptz,
    quality text NOT NULL CHECK (quality IN ('exact', 'bounded', 'ambiguous')),
    revision_of text REFERENCES timemachine.source_versions(source_id),
    provenance text NOT NULL CHECK (length(trim(provenance)) > 0),
    CHECK (
        (quality = 'ambiguous' AND known_at IS NULL)
        OR (quality IN ('exact', 'bounded') AND known_at IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_tm_source_versions_fact_known
    ON timemachine.source_versions (fact_id, quality, known_at);
CREATE INDEX IF NOT EXISTS idx_tm_source_versions_snapshot
    ON timemachine.source_versions (snapshot_seq);

CREATE TABLE IF NOT EXISTS market.securities (
    security_id text PRIMARY KEY,
    isin text NOT NULL UNIQUE CHECK (isin ~ '^[A-Z]{2}[A-Z0-9]{9}[0-9]$'),
    issuer_id text NOT NULL,
    name text NOT NULL CHECK (length(trim(name)) > 0),
    series text NOT NULL,
    face_value numeric(18, 6) CHECK (face_value IS NULL OR face_value > 0),
    listing_date date,
    delisting_date date CHECK (
        delisting_date IS NULL OR listing_date IS NULL OR delisting_date >= listing_date
    ),
    status text NOT NULL CHECK (status IN ('listed', 'suspended', 'delisted', 'unknown'))
);

CREATE TABLE IF NOT EXISTS market.security_identifiers (
    security_id text NOT NULL REFERENCES market.securities(security_id),
    exchange text NOT NULL CHECK (exchange IN ('NSE', 'BSE')),
    id_type text NOT NULL CHECK (length(trim(id_type)) > 0),
    id_value text NOT NULL CHECK (length(trim(id_value)) > 0),
    valid_from date NOT NULL,
    valid_to date CHECK (valid_to IS NULL OR valid_to >= valid_from),
    PRIMARY KEY (security_id, exchange, id_type, valid_from)
);

CREATE TABLE IF NOT EXISTS market.corporate_actions (
    action_id text PRIMARY KEY,
    security_id text NOT NULL REFERENCES market.securities(security_id),
    action_type text NOT NULL CHECK (length(trim(action_type)) > 0),
    ratio numeric(24, 10) CHECK (ratio IS NULL OR ratio > 0),
    amount numeric(24, 10) CHECK (amount IS NULL OR amount >= 0),
    ex_date date NOT NULL,
    record_date date,
    known_at timestamptz NOT NULL,
    source_version_id text NOT NULL REFERENCES timemachine.source_versions(source_id)
);

CREATE TABLE IF NOT EXISTS market.prices_daily (
    security_id text NOT NULL REFERENCES market.securities(security_id),
    trade_date date NOT NULL,
    exchange text NOT NULL CHECK (exchange IN ('NSE', 'BSE')),
    open numeric(20, 6) NOT NULL CHECK (open > 0),
    high numeric(20, 6) NOT NULL CHECK (high > 0),
    low numeric(20, 6) NOT NULL CHECK (low > 0),
    close numeric(20, 6) NOT NULL CHECK (close > 0),
    volume bigint NOT NULL CHECK (volume >= 0),
    traded_value numeric(24, 4) CHECK (traded_value IS NULL OR traded_value >= 0),
    delivery_qty bigint CHECK (delivery_qty IS NULL OR delivery_qty >= 0),
    adj_factor numeric(24, 12) NOT NULL DEFAULT 1.0 CHECK (adj_factor > 0),
    source_id text NOT NULL REFERENCES timemachine.source_versions(source_id),
    known_at timestamptz,
    CHECK (high >= open AND high >= close AND low <= open AND low <= close AND high >= low),
    PRIMARY KEY (security_id, trade_date, exchange)
);

CREATE TABLE IF NOT EXISTS ledger.audit_log (
    seq bigint PRIMARY KEY CHECK (seq >= 1),
    at timestamptz NOT NULL,
    actor text NOT NULL CHECK (length(trim(actor)) > 0),
    action text NOT NULL CHECK (length(trim(action)) > 0),
    payload jsonb NOT NULL,
    prev_hash text NOT NULL CHECK (prev_hash ~ '^[0-9a-f]{64}$'),
    hash text NOT NULL UNIQUE CHECK (hash ~ '^[0-9a-f]{64}$')
);

CREATE TABLE IF NOT EXISTS ledger.restore_reports (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    as_of date NOT NULL,
    status text NOT NULL CHECK (status IN ('passed', 'failed', 'empty')),
    target_commit bigint,
    latest_recovered_commit bigint,
    rpo_loss_seconds numeric(18, 6) CHECK (rpo_loss_seconds IS NULL OR rpo_loss_seconds >= 0),
    rto_elapsed_seconds numeric(18, 6) NOT NULL CHECK (rto_elapsed_seconds >= 0),
    verified_objects bigint NOT NULL CHECK (verified_objects >= 0),
    expected_objects bigint NOT NULL CHECK (expected_objects >= 0),
    ledger_reconciled boolean NOT NULL,
    report jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
