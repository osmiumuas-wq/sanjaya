-- Fresh local volumes only. Versioned migrations follow in later tasks.
-- Preserves existing raw.objects and raw.development_checks for T0.2 check_stack.py.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS timemachine;
CREATE SCHEMA IF NOT EXISTS market;
CREATE SCHEMA IF NOT EXISTS ledger;

CREATE OR REPLACE FUNCTION ledger.forbid_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'append-only table %.% does not allow %', TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_OP;
END;
$$ LANGUAGE plpgsql;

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
    provider text NOT NULL CHECK (
        provider IN ('truedata', 'globaldatafeeds', 'upstox', 'angelone', 'fyers')
    ),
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

CREATE TABLE IF NOT EXISTS raw.filing_receipts (
    receipt_digest text PRIMARY KEY REFERENCES raw.objects(digest),
    raw_sha256 text NOT NULL REFERENCES raw.objects(digest),
    exchange text NOT NULL CHECK (exchange IN ('NSE', 'BSE')),
    isin text NOT NULL CHECK (isin ~ '^[A-Z]{2}[A-Z0-9]{9}[0-9]$'),
    filing_id text NOT NULL CHECK (length(trim(filing_id)) > 0),
    category text NOT NULL CHECK (length(trim(category)) > 0),
    filing_format text NOT NULL CHECK (filing_format IN ('xbrl', 'pdf', 'html', 'xml', 'text')),
    disseminated_at timestamptz NOT NULL,
    observed_at timestamptz NOT NULL CHECK (observed_at >= disseminated_at),
    raw_size bigint NOT NULL CHECK (raw_size >= 1),
    parser_revision text NOT NULL CHECK (length(trim(parser_revision)) > 0),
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
    receipt_digest text NOT NULL REFERENCES raw.objects(digest),
    receipt_kind text NOT NULL CHECK (receipt_kind IN ('eod', 'filing')),
    value text NOT NULL,
    valid_from date NOT NULL,
    valid_to date CHECK (valid_to IS NULL OR valid_to >= valid_from),
    received_at timestamptz NOT NULL,
    known_at timestamptz,
    quality text NOT NULL CHECK (quality IN ('exact', 'bounded', 'ambiguous')),
    revision_of text REFERENCES timemachine.source_versions(source_id),
    provenance text NOT NULL CHECK (length(trim(provenance)) > 0),
    CHECK (revision_of IS NULL OR revision_of <> source_id),
    CHECK (known_at IS NULL OR received_at >= known_at),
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
    security_id text PRIMARY KEY CHECK (length(trim(security_id)) > 0),
    isin text NOT NULL UNIQUE CHECK (isin ~ '^[A-Z]{2}[A-Z0-9]{9}[0-9]$'),
    issuer_id text NOT NULL CHECK (length(trim(issuer_id)) > 0),
    name text NOT NULL CHECK (length(trim(name)) > 0),
    series text NOT NULL CHECK (series IN ('EQ', 'BE', 'BZ', 'SM', 'A', 'T')),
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
    action_id text PRIMARY KEY CHECK (length(trim(action_id)) > 0),
    security_id text NOT NULL REFERENCES market.securities(security_id),
    action_type text NOT NULL CHECK (
        action_type IN ('split', 'bonus', 'dividend', 'rights', 'merger', 'demerger')
    ),
    ratio numeric(24, 10) CHECK (ratio IS NULL OR ratio > 0),
    amount numeric(24, 10) CHECK (amount IS NULL OR amount >= 0),
    announced_on date NOT NULL,
    ex_date date NOT NULL CHECK (ex_date >= announced_on),
    record_date date CHECK (record_date IS NULL OR record_date >= ex_date),
    known_at timestamptz NOT NULL,
    source_version_id text NOT NULL REFERENCES timemachine.source_versions(source_id)
);

CREATE TABLE IF NOT EXISTS market.prices_daily (
    security_id text NOT NULL REFERENCES market.securities(security_id),
    trade_date date NOT NULL,
    exchange text NOT NULL CHECK (exchange IN ('NSE', 'BSE')),
    provider text NOT NULL CHECK (length(trim(provider)) > 0),
    adjustment text NOT NULL CHECK (adjustment IN ('unknown', 'unadjusted_requested', 'adjusted')),
    open numeric(20, 6) NOT NULL CHECK (open > 0),
    high numeric(20, 6) NOT NULL CHECK (high > 0),
    low numeric(20, 6) NOT NULL CHECK (low > 0),
    close numeric(20, 6) NOT NULL CHECK (close > 0),
    volume bigint NOT NULL CHECK (volume >= 0),
    traded_value numeric(24, 4) CHECK (traded_value IS NULL OR traded_value >= 0),
    delivery_qty bigint CHECK (
        delivery_qty IS NULL OR (delivery_qty >= 0 AND delivery_qty <= volume)
    ),
    adj_factor numeric(24, 12) NOT NULL DEFAULT 1.0 CHECK (adj_factor > 0),
    source_id text NOT NULL REFERENCES timemachine.source_versions(source_id),
    known_at timestamptz,
    CHECK (high >= open AND high >= close AND low <= open AND low <= close AND high >= low),
    PRIMARY KEY (security_id, trade_date, exchange, provider, adjustment)
);

CREATE TABLE IF NOT EXISTS ledger.audit_log (
    seq bigint PRIMARY KEY CHECK (seq >= 1),
    at timestamptz NOT NULL,
    actor text NOT NULL CHECK (length(trim(actor)) > 0),
    action text NOT NULL CHECK (length(trim(action)) > 0),
    payload_json text NOT NULL CHECK (length(payload_json) >= 2),
    payload jsonb NOT NULL,
    prev_hash text NOT NULL UNIQUE CHECK (prev_hash ~ '^[0-9a-f]{64}$'),
    hash text NOT NULL UNIQUE CHECK (hash ~ '^[0-9a-f]{64}$'),
    CHECK (seq > 1 OR prev_hash = repeat('0', 64)),
    CHECK (prev_hash <> hash)
);

CREATE TABLE IF NOT EXISTS ledger.restore_reports (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    as_of date NOT NULL,
    status text NOT NULL CHECK (status IN ('passed', 'failed', 'empty')),
    target_commit bigint CHECK (target_commit IS NULL OR target_commit >= 1),
    latest_recovered_commit bigint CHECK (
        latest_recovered_commit IS NULL OR latest_recovered_commit >= 1
    ),
    rpo_loss_seconds numeric(18, 6) CHECK (rpo_loss_seconds IS NULL OR rpo_loss_seconds >= 0),
    rto_elapsed_seconds numeric(18, 6) NOT NULL CHECK (rto_elapsed_seconds >= 0),
    verified_objects bigint NOT NULL CHECK (verified_objects >= 0),
    expected_objects bigint NOT NULL CHECK (expected_objects >= 0),
    ledger_reconciled boolean NOT NULL,
    report jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (verified_objects <= expected_objects),
    CHECK (
        status <> 'passed'
        OR (
            ledger_reconciled
            AND target_commit IS NOT NULL
            AND latest_recovered_commit = target_commit
            AND verified_objects = expected_objects
        )
    ),
    CHECK (
        status <> 'empty'
        OR (target_commit IS NULL AND latest_recovered_commit IS NULL AND rpo_loss_seconds IS NULL)
    )
);

DROP TRIGGER IF EXISTS trg_raw_objects_immutable ON raw.objects;
CREATE TRIGGER trg_raw_objects_immutable
    BEFORE UPDATE OR DELETE ON raw.objects
    FOR EACH ROW EXECUTE FUNCTION ledger.forbid_mutation();

DROP TRIGGER IF EXISTS trg_raw_eod_receipts_immutable ON raw.eod_receipts;
CREATE TRIGGER trg_raw_eod_receipts_immutable
    BEFORE UPDATE OR DELETE ON raw.eod_receipts
    FOR EACH ROW EXECUTE FUNCTION ledger.forbid_mutation();

DROP TRIGGER IF EXISTS trg_raw_filing_receipts_immutable ON raw.filing_receipts;
CREATE TRIGGER trg_raw_filing_receipts_immutable
    BEFORE UPDATE OR DELETE ON raw.filing_receipts
    FOR EACH ROW EXECUTE FUNCTION ledger.forbid_mutation();

DROP TRIGGER IF EXISTS trg_tm_snapshots_immutable ON timemachine.snapshots;
CREATE TRIGGER trg_tm_snapshots_immutable
    BEFORE UPDATE OR DELETE ON timemachine.snapshots
    FOR EACH ROW EXECUTE FUNCTION ledger.forbid_mutation();

DROP TRIGGER IF EXISTS trg_tm_source_versions_immutable ON timemachine.source_versions;
CREATE TRIGGER trg_tm_source_versions_immutable
    BEFORE UPDATE OR DELETE ON timemachine.source_versions
    FOR EACH ROW EXECUTE FUNCTION ledger.forbid_mutation();

DROP TRIGGER IF EXISTS trg_ledger_audit_log_immutable ON ledger.audit_log;
CREATE TRIGGER trg_ledger_audit_log_immutable
    BEFORE UPDATE OR DELETE ON ledger.audit_log
    FOR EACH ROW EXECUTE FUNCTION ledger.forbid_mutation();

CREATE TABLE IF NOT EXISTS ledger.paper_journal_entries (
    seq bigint PRIMARY KEY CHECK (seq >= 1),
    entry_id text NOT NULL UNIQUE CHECK (length(trim(entry_id)) > 0),
    idempotency_key text NOT NULL UNIQUE CHECK (length(trim(idempotency_key)) > 0),
    mode text NOT NULL CHECK (mode IN ('A0_shadow', 'A1_paper')),
    posted_at timestamptz NOT NULL,
    description text NOT NULL CHECK (length(trim(description)) > 0),
    total_debits_inr numeric(24, 4) NOT NULL CHECK (total_debits_inr >= 0),
    total_credits_inr numeric(24, 4) NOT NULL CHECK (total_credits_inr = total_debits_inr),
    payload_sha256 text NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
    prev_sha256 text NOT NULL UNIQUE CHECK (prev_sha256 ~ '^[0-9a-f]{64}$'),
    entry_sha256 text NOT NULL UNIQUE CHECK (entry_sha256 ~ '^[0-9a-f]{64}$'),
    lines_json jsonb NOT NULL,
    CHECK (seq > 1 OR prev_sha256 = repeat('0', 64)),
    CHECK (prev_sha256 <> entry_sha256)
);

CREATE TABLE IF NOT EXISTS ledger.paper_tax_lots (
    lot_id text PRIMARY KEY CHECK (length(trim(lot_id)) > 0),
    division text NOT NULL CHECK (length(trim(division)) > 0),
    symbol text NOT NULL CHECK (length(trim(symbol)) > 0),
    acquired_on date NOT NULL,
    quantity bigint NOT NULL CHECK (quantity > 0),
    remaining_quantity bigint NOT NULL CHECK (remaining_quantity >= 0 AND remaining_quantity <= quantity),
    cost_basis_per_share_inr numeric(24, 6) NOT NULL CHECK (cost_basis_per_share_inr > 0),
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ledger.decision_outbox (
    idempotency_key text PRIMARY KEY CHECK (length(trim(idempotency_key)) > 0),
    decision_id text NOT NULL CHECK (length(trim(decision_id)) > 0),
    symbol text NOT NULL CHECK (length(trim(symbol)) > 0),
    mode text NOT NULL CHECK (mode IN ('A0_shadow', 'A1_paper')),
    action text NOT NULL CHECK (length(trim(action)) > 0),
    status text NOT NULL CHECK (
        status IN ('pending', 'delivered', 'vetoed', 'executed_paper', 'cancelled')
    ),
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ledger.model_trials (
    trial_id text PRIMARY KEY CHECK (length(trim(trial_id)) > 0),
    model_family text NOT NULL CHECK (length(trim(model_family)) > 0),
    version text NOT NULL CHECK (length(trim(version)) > 0),
    feature_manifest_digest text NOT NULL CHECK (feature_manifest_digest ~ '^[0-9a-f]{64}$'),
    training_cutoff_at timestamptz NOT NULL,
    registered_at timestamptz NOT NULL,
    hypothesis_ref text NOT NULL CHECK (length(trim(hypothesis_ref)) > 0)
);

DROP TRIGGER IF EXISTS trg_ledger_paper_journal_immutable ON ledger.paper_journal_entries;
CREATE TRIGGER trg_ledger_paper_journal_immutable
    BEFORE UPDATE OR DELETE ON ledger.paper_journal_entries
    FOR EACH ROW EXECUTE FUNCTION ledger.forbid_mutation();

DROP TRIGGER IF EXISTS trg_ledger_model_trials_immutable ON ledger.model_trials;
CREATE TRIGGER trg_ledger_model_trials_immutable
    BEFORE UPDATE OR DELETE ON ledger.model_trials
    FOR EACH ROW EXECUTE FUNCTION ledger.forbid_mutation();
