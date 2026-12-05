"""Durable PostgreSQL persistence helpers for EOD/filing receipts and Time Machine."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date
from pathlib import Path
from typing import Any, Literal, Protocol

from sanjaya.core.object_store import ObjectStore
from sanjaya.ingest.exchange.acceptance import BAR_FACT_FORMAT, AcceptanceError
from sanjaya.ingest.exchange.eod import EodBatch, loads_strict_json
from sanjaya.ingest.exchange.filings import FILING_FACT_FORMAT
from sanjaya.ingest.exchange.receipts import PARSER_REVISION, restore
from sanjaya.ledger.audit import AuditEntry, AuditLog
from sanjaya.restore import ExpectedCommit, ManifestObject, RestoreManifest
from sanjaya.time_machine import Snapshot

_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_REQUIRED_SCHEMA_TOKENS = (
    "CREATE TABLE IF NOT EXISTS raw.objects",
    "CREATE TABLE IF NOT EXISTS raw.development_checks",
    "CREATE TABLE IF NOT EXISTS raw.eod_receipts",
    "CREATE TABLE IF NOT EXISTS raw.filing_receipts",
    "CREATE TABLE IF NOT EXISTS timemachine.snapshots",
    "CREATE TABLE IF NOT EXISTS timemachine.source_versions",
    "CREATE TABLE IF NOT EXISTS market.securities",
    "CREATE TABLE IF NOT EXISTS market.security_identifiers",
    "CREATE TABLE IF NOT EXISTS market.corporate_actions",
    "CREATE TABLE IF NOT EXISTS market.prices_daily",
    "CREATE TABLE IF NOT EXISTS ledger.audit_log",
    "CREATE TABLE IF NOT EXISTS ledger.restore_reports",
    "ledger.forbid_mutation()",
)


@dataclass(frozen=True)
class PersistedSnapshotResult:
    """Snapshot digest plus optional prepared AuditEntry to commit after DB commit."""

    snapshot_digest: str
    prepared_audit_entry: AuditEntry | None = None


class CursorProtocol(Protocol):
    """Minimal DBAPI cursor subset shared by psycopg and offline test doubles."""

    def execute(self, query: str, params: Sequence[Any] | None = None) -> Any: ...
    def fetchone(self) -> tuple[Any, ...] | None: ...
    def fetchall(self) -> list[tuple[Any, ...]]: ...
    def __enter__(self) -> CursorProtocol: ...
    def __exit__(self, *args: object) -> object: ...


class ConnectionProtocol(Protocol):
    """Minimal DBAPI connection subset for durable persistence helpers."""

    def cursor(self) -> CursorProtocol: ...


def default_schema_path() -> Path:
    return Path(__file__).resolve().parents[4] / "config" / "postgres-init.sql"


def load_postgres_schema(path: Path | None = None) -> str:
    """Load and structurally validate the repository PostgreSQL initialization DDL."""
    target = default_schema_path() if path is None else path
    ddl = target.read_text(encoding="utf-8")
    missing = [token for token in _REQUIRED_SCHEMA_TOKENS if token not in ddl]
    if missing:
        raise ValueError(f"PostgreSQL schema missing required tables: {', '.join(missing)}")
    return ddl


def _ensure_raw_object(cursor: CursorProtocol, digest: str, byte_size: int) -> None:
    cursor.execute(
        "INSERT INTO raw.objects (digest, byte_size) VALUES (%s, %s) "
        "ON CONFLICT (digest) DO NOTHING",
        (digest, byte_size),
    )


def persist_eod_receipt(
    conn: ConnectionProtocol,
    store: ObjectStore,
    receipt_digest: str,
) -> EodBatch:
    """Verify an ObjectStore receipt before registering its immutable rows in Postgres."""
    batch = restore(store, receipt_digest)
    receipt_size = len(store.get(receipt_digest))
    raw_size = len(store.get(batch.raw_sha256))
    with conn.cursor() as cursor:
        # Object verification and raw.objects registration always precede manifest rows.
        _ensure_raw_object(cursor, batch.raw_sha256, raw_size)
        _ensure_raw_object(cursor, receipt_digest, receipt_size)
        cursor.execute(
            """
            INSERT INTO raw.eod_receipts (
                receipt_digest, raw_sha256, provider, exchange, isin, symbol,
                window_start, window_end, observed_at, raw_size, parser_revision,
                timestamp_convention, adjustment
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (receipt_digest) DO NOTHING
            """,
            (
                receipt_digest,
                batch.raw_sha256,
                batch.provider,
                batch.query.exchange,
                batch.query.isin,
                batch.query.symbol,
                batch.query.start,
                batch.query.end,
                batch.observed_at.astimezone(UTC),
                raw_size,
                PARSER_REVISION,
                batch.timestamp_convention,
                batch.adjustment,
            ),
        )
    return batch


def _persist_audit_entry(cursor: CursorProtocol, entry: AuditEntry) -> None:
    cursor.execute(
        """
        INSERT INTO ledger.audit_log (
            seq, at, actor, action, payload_json, payload, prev_hash, hash
        )
        VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s)
        """,
        (
            entry.seq,
            entry.at.astimezone(UTC),
            entry.actor,
            entry.action,
            entry.payload_json,
            entry.payload_json,
            entry.prev_hash,
            entry.hash,
        ),
    )


def persist_snapshot(
    conn: ConnectionProtocol,
    store: ObjectStore,
    snapshot: Snapshot,
    *,
    audit_log: AuditLog | None = None,
    actor: str = "eod-acceptance",
) -> PersistedSnapshotResult:
    """Verify and write one committed snapshot to Postgres without pre-commit audit mutation.

    When ``audit_log`` is supplied, the next ``AuditEntry`` is prepared *before* any SQL
    statement executes and written to ``ledger.audit_log``, then returned in
    ``PersistedSnapshotResult.prepared_audit_entry`` so the caller calls
    ``audit_log.commit_entry(result.prepared_audit_entry)`` only after the database
    transaction commits cleanly.
    """
    if not snapshot.accepted:
        raise AcceptanceError("cannot persist an empty acceptance snapshot")
    snapshot_digest = snapshot.digest()
    manifest_json = json.dumps(
        snapshot.manifest.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )

    pinned_receipts = {
        item.removeprefix("receipt:")
        for item in snapshot.manifest.transformations
        if item.startswith("receipt:")
    }
    verified_objects: list[tuple[str, int, str, Literal["eod", "filing"], str]] = []
    for version in snapshot.accepted:
        if not isinstance(version.value, str):
            raise AcceptanceError("snapshot version value must be canonical JSON text")
        content = store.get(version.content_digest)
        try:
            content_text = content.decode("utf-8")
            fact_obj = loads_strict_json(content)
        except (ValueError, ArithmeticError, UnicodeError, RecursionError) as error:
            raise AcceptanceError("stored snapshot fact object is invalid JSON") from error
        if content_text != version.value or not isinstance(fact_obj, dict):
            raise AcceptanceError("stored fact object differs from snapshot version value")
        fmt = fact_obj.get("format")
        if fmt == BAR_FACT_FORMAT:
            receipt_kind: Literal["eod", "filing"] = "eod"
        elif fmt == FILING_FACT_FORMAT:
            receipt_kind = "filing"
        else:
            raise AcceptanceError("unsupported fact object format in snapshot")
        receipt_digest = fact_obj.get("receipt_digest")
        if not isinstance(receipt_digest, str) or _DIGEST_RE.fullmatch(receipt_digest) is None:
            raise AcceptanceError("fact object lacks valid SHA-256 receipt_digest")
        if pinned_receipts and receipt_digest not in pinned_receipts:
            raise AcceptanceError("fact receipt_digest is not pinned in snapshot manifest")
        verified_objects.append(
            (version.content_digest, len(content), receipt_digest, receipt_kind, content_text)
        )

    # Prepare and validate the audit entry BEFORE executing any SQL statements.
    prepared_entry: AuditEntry | None = None
    if audit_log is not None:
        prepared_entry = audit_log.prepare(
            actor,
            "snapshot.commit",
            {
                "sequence": snapshot.sequence,
                "snapshot_digest": snapshot_digest,
                "fact_count": len(snapshot.accepted),
            },
            at=snapshot.committed_at,
        )

    with conn.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO timemachine.snapshots (sequence, committed_at, snapshot_digest, manifest)
            VALUES (%s, %s, %s, %s::jsonb)
            """,
            (
                snapshot.sequence,
                snapshot.committed_at.astimezone(UTC),
                snapshot_digest,
                manifest_json,
            ),
        )
        for version, (
            content_digest,
            content_size,
            receipt_digest,
            receipt_kind,
            value_text,
        ) in zip(snapshot.accepted, verified_objects, strict=True):
            _ensure_raw_object(cursor, content_digest, content_size)
            cursor.execute(
                """
                INSERT INTO timemachine.source_versions (
                    source_id, fact_id, snapshot_seq, content_digest, receipt_digest,
                    receipt_kind, value, valid_from, valid_to, received_at, known_at,
                    quality, revision_of, provenance
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    version.source_id,
                    version.fact_id,
                    snapshot.sequence,
                    content_digest,
                    receipt_digest,
                    receipt_kind,
                    value_text,
                    version.valid_from,
                    version.valid_to,
                    version.received_at.astimezone(UTC),
                    version.known_at.astimezone(UTC) if version.known_at is not None else None,
                    version.quality,
                    version.revision_of,
                    version.provenance,
                ),
            )
        if prepared_entry is not None:
            _persist_audit_entry(cursor, prepared_entry)

    return PersistedSnapshotResult(
        snapshot_digest=snapshot_digest,
        prepared_audit_entry=prepared_entry,
    )


def capture_db_manifest(conn: ConnectionProtocol, *, as_of: date) -> RestoreManifest:
    """Read committed snapshot and linked raw-object inventory from Postgres (single snapshot).

    Callers running against live PostgreSQL should invoke this inside a REPEATABLE READ
    read-only transaction so snapshot rows, source versions and object rows agree.
    """
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT sequence, snapshot_digest, committed_at
            FROM timemachine.snapshots
            ORDER BY sequence ASC
            """
        )
        commit_rows = cursor.fetchall()
        cursor.execute(
            """
            SELECT o.digest, o.byte_size
            FROM raw.objects o
            WHERE EXISTS (
                SELECT 1 FROM timemachine.source_versions v
                WHERE v.content_digest = o.digest OR v.receipt_digest = o.digest
            ) OR EXISTS (
                SELECT 1
                FROM timemachine.source_versions v
                JOIN raw.eod_receipts r ON r.receipt_digest = v.receipt_digest
                WHERE r.raw_sha256 = o.digest
            ) OR EXISTS (
                SELECT 1
                FROM timemachine.source_versions v
                JOIN raw.filing_receipts f ON f.receipt_digest = v.receipt_digest
                WHERE f.raw_sha256 = o.digest
            )
            ORDER BY o.digest ASC
            """
        )
        object_rows = cursor.fetchall()
        cursor.execute("SELECT COUNT(*) FROM timemachine.source_versions")
        count_row = cursor.fetchone()

    expected_facts = int(count_row[0]) if count_row is not None else 0
    commits = tuple(
        ExpectedCommit(sequence=int(seq), snapshot_digest=str(digest), committed_at=committed_at)
        for seq, digest, committed_at in commit_rows
    )
    objects = tuple(
        ManifestObject(digest=str(digest), byte_size=int(size)) for digest, size in object_rows
    )
    return RestoreManifest(
        as_of=as_of,
        commits=commits,
        objects=objects,
        expected_facts=expected_facts,
    )
