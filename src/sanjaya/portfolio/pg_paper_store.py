"""Durable Postgres persistence for Phase 3-4 paper journal, outbox, and model trials."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC
from decimal import Decimal
from types import MappingProxyType
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
)

from sanjaya.ingest.exchange.pg_store import ConnectionProtocol, default_schema_path
from sanjaya.models.trial_registry import ModelTrialSpec
from sanjaya.portfolio.paper_journal import ZERO, PaperJournalEntry

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
CleanStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
FrozenPayloadMap = Annotated[
    Mapping[str, Any],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[str, Any]),
]

_REQUIRED_PHASE4_TOKENS = (
    "CREATE TABLE IF NOT EXISTS ledger.paper_journal_entries",
    "CREATE TABLE IF NOT EXISTS ledger.paper_tax_lots",
    "CREATE TABLE IF NOT EXISTS ledger.decision_outbox",
    "CREATE TABLE IF NOT EXISTS ledger.model_trials",
    "CREATE TRIGGER trg_ledger_paper_journal_immutable",
    "CREATE TRIGGER trg_ledger_model_trials_immutable",
)


class PaperStoreError(ValueError):
    """Raised when Postgres schema checks, autonomy mode, or paper persistence fail."""


class PaperOutboxEvent(BaseModel):
    """Transactional outbox record strictly confined to A0/A1 shadow or paper modes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    idempotency_key: CleanStr
    decision_id: CleanStr
    symbol: CleanStr
    mode: Literal["A0_shadow", "A1_paper"]
    action: CleanStr
    status: Literal["pending", "delivered", "vetoed", "executed_paper", "cancelled"] = "pending"
    payload: FrozenPayloadMap = Field(default_factory=lambda: MappingProxyType({}))
    created_at: Clock


def verify_phase4_schema_sql(sql_text: str | None = None) -> None:
    """Verify the SQL schema declares all Phase 3-4 ledger tables and immutability triggers."""
    content = (
        sql_text if sql_text is not None else default_schema_path().read_text(encoding="utf-8")
    )
    missing = [token for token in _REQUIRED_PHASE4_TOKENS if token not in content]
    if missing:
        raise PaperStoreError(f"missing required Phase 3-4 schema definitions: {missing!r}")


def persist_paper_journal_entry(
    conn: ConnectionProtocol,
    entry: PaperJournalEntry,
    *,
    mode: Literal["A0_shadow", "A1_paper"] = "A1_paper",
) -> str:
    """Persist a hash-chained balanced PaperJournalEntry in ``ledger.paper_journal_entries``."""
    if mode not in {"A0_shadow", "A1_paper"}:
        raise PaperStoreError(f"mode must stay A0_shadow or A1_paper, got {mode!r}")

    entry = PaperJournalEntry.model_validate(entry)
    total_debits = sum((line.debit_inr for line in entry.lines), ZERO)
    total_credits = sum((line.credit_inr for line in entry.lines), ZERO)
    if total_debits != total_credits:
        raise PaperStoreError("cannot persist unbalanced PaperJournalEntry")

    lines_json = json.dumps(
        [line.model_dump(mode="json") for line in entry.lines],
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    sql = (
        "INSERT INTO ledger.paper_journal_entries "
        "(seq, entry_id, idempotency_key, mode, posted_at, description, "
        "total_debits_inr, total_credits_inr, payload_sha256, prev_sha256, "
        "entry_sha256, lines_json) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)"
    )
    with conn.cursor() as cur:
        cur.execute(
            sql,
            (
                entry.seq,
                entry.entry_id,
                entry.idempotency_key,
                mode,
                entry.posted_at,
                entry.description,
                Decimal(total_debits),
                Decimal(total_credits),
                entry.payload_sha256,
                entry.prev_sha256,
                entry.entry_sha256,
                lines_json,
            ),
        )
    return entry.entry_sha256


def enqueue_paper_outbox_event(
    conn: ConnectionProtocol,
    event: PaperOutboxEvent,
) -> bool:
    """Idempotently enqueue a shadow/paper decision event in ``ledger.decision_outbox``."""
    event = PaperOutboxEvent.model_validate(event)
    payload_json = json.dumps(
        dict(event.payload),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    sql = (
        "INSERT INTO ledger.decision_outbox "
        "(idempotency_key, decision_id, symbol, mode, action, status, payload, created_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s) "
        "ON CONFLICT (idempotency_key) DO NOTHING "
        "RETURNING idempotency_key"
    )
    with conn.cursor() as cur:
        cur.execute(
            sql,
            (
                event.idempotency_key,
                event.decision_id,
                event.symbol,
                event.mode,
                event.action,
                event.status,
                payload_json,
                event.created_at,
            ),
        )
        inserted = cur.fetchone()
    return inserted is not None


def persist_model_trial(conn: ConnectionProtocol, spec: ModelTrialSpec) -> str:
    """Persist a preregistered Law 4 ModelTrialSpec in ``ledger.model_trials``."""
    spec = ModelTrialSpec.model_validate(spec)
    sql = (
        "INSERT INTO ledger.model_trials "
        "(trial_id, model_family, version, feature_manifest_digest, "
        "training_cutoff_at, registered_at, hypothesis_ref) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)"
    )
    with conn.cursor() as cur:
        cur.execute(
            sql,
            (
                spec.trial_id,
                spec.model_family,
                spec.version,
                spec.feature_manifest_digest,
                spec.training_cutoff_at,
                spec.registered_at,
                spec.hypothesis_ref,
            ),
        )
    return spec.trial_id
