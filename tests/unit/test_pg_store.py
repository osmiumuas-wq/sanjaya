"""Offline tests for Postgres schema, hash-chained audit log and ledger persistence."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sanjaya.core.object_store import ObjectStore
from sanjaya.ingest.exchange.acceptance import (
    AcceptanceError,
    accept_eod_receipt,
    export_time_machine,
)
from sanjaya.ingest.exchange.eod import EodQuery
from sanjaya.ingest.exchange.pg_store import (
    capture_db_manifest,
    load_postgres_schema,
    persist_eod_receipt,
    persist_snapshot,
)
from sanjaya.ingest.exchange.receipts import archive
from sanjaya.ledger.audit import GENESIS_HASH, AuditChainError, AuditEntry, AuditLog
from sanjaya.restore import verify_restore
from sanjaya.secmaster import (
    LifecycleEvent,
    NamePeriod,
    Security,
    SecurityMaster,
    SymbolPeriod,
    TradingCalendar,
)
from sanjaya.time_machine import TimeMachine

ISIN = "INE002A01018"


class _FakeCursor:
    def __init__(self, conn: _FakePgConnection) -> None:
        self._conn = conn
        self._rows: list[tuple[Any, ...]] = []

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, query: str, params: Sequence[Any] | None = None) -> None:
        if self._conn.fail_on_audit and "INSERT INTO ledger.audit_log" in query:
            raise RuntimeError("simulated audit write failure")
        normalized = " ".join(query.split())
        if normalized.startswith("INSERT INTO raw.objects"):
            assert params is not None
            digest, byte_size = params
            self._conn.objects.setdefault(digest, int(byte_size))
        elif normalized.startswith("INSERT INTO raw.eod_receipts"):
            assert params is not None
            receipt_digest, raw_sha256 = params[0], params[1]
            assert receipt_digest in self._conn.objects
            assert raw_sha256 in self._conn.objects
            self._conn.receipts.setdefault(receipt_digest, tuple(params))
        elif normalized.startswith("INSERT INTO timemachine.snapshots"):
            assert params is not None
            seq, committed_at, snap_digest, manifest_json = params
            assert int(seq) not in self._conn.snapshots
            self._conn.snapshots[int(seq)] = (
                int(seq),
                committed_at,
                str(snap_digest),
                manifest_json,
            )
        elif normalized.startswith("INSERT INTO timemachine.source_versions"):
            assert params is not None
            source_id = params[0]
            content_digest = params[3]
            receipt_digest = params[4]
            assert content_digest in self._conn.objects
            assert receipt_digest in self._conn.receipts
            self._conn.source_versions[str(source_id)] = tuple(params)
        elif normalized.startswith("INSERT INTO ledger.audit_log"):
            assert params is not None
            self._conn.audit_rows.append(tuple(params))
        elif normalized.startswith("SELECT sequence, snapshot_digest, committed_at"):
            self._rows = [
                (row[0], row[2], row[1])
                for row in sorted(self._conn.snapshots.values(), key=lambda item: item[0])
            ]
        elif normalized.startswith("SELECT o.digest, o.byte_size"):
            referenced: set[str] = set()
            linked_receipts: set[str] = set()
            for row in self._conn.source_versions.values():
                referenced.add(str(row[3]))
                referenced.add(str(row[4]))
                linked_receipts.add(str(row[4]))
            for r_digest, rec in self._conn.receipts.items():
                if r_digest in linked_receipts:
                    referenced.add(str(rec[1]))
            self._rows = [(digest, self._conn.objects[digest]) for digest in sorted(referenced)]
        elif normalized.startswith("SELECT COUNT(*) FROM timemachine.source_versions"):
            self._rows = [(len(self._conn.source_versions),)]
        else:
            raise AssertionError(f"unexpected SQL query: {query}")

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)


class _FakePgConnection:
    def __init__(self, *, fail_on_audit: bool = False) -> None:
        self.fail_on_audit = fail_on_audit
        self.objects: dict[str, int] = {}
        self.receipts: dict[str, tuple[Any, ...]] = {}
        self.snapshots: dict[int, tuple[Any, ...]] = {}
        self.source_versions: dict[str, tuple[Any, ...]] = {}
        self.audit_rows: list[tuple[Any, ...]] = []

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self)


def _master() -> SecurityMaster:
    return SecurityMaster(
        [
            Security(
                isin=ISIN,
                names=(NamePeriod(name="Synthetic Holdings Ltd", valid_from=date(2020, 1, 1)),),
                symbols=(
                    SymbolPeriod(
                        symbol="SYNTH",
                        exchange="NSE",
                        series="EQ",
                        valid_from=date(2024, 1, 1),
                        valid_to=date(2026, 12, 31),
                    ),
                ),
                events=(
                    LifecycleEvent(kind="listed", exchange="NSE", effective_on=date(2024, 1, 1)),
                ),
            )
        ]
    )


def test_postgres_init_sql_contains_all_required_tables(tmp_path: Path) -> None:
    ddl = load_postgres_schema()
    assert "raw.eod_receipts" in ddl
    assert "timemachine.source_versions" in ddl
    assert "ledger.audit_log" in ddl
    assert "CHECK (exchange IN ('NSE', 'BSE'))" in ddl

    broken = tmp_path / "broken.sql"
    broken.write_text("CREATE TABLE raw.objects (digest text PRIMARY KEY);", encoding="utf-8")
    with pytest.raises(ValueError, match="missing required tables"):
        load_postgres_schema(broken)


def test_audit_log_hash_chain_detects_tampering_and_roundtrips() -> None:
    log = AuditLog()
    t0 = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    e1 = log.append("worker", "step.one", {"count": 1}, at=t0)
    e2 = log.append("worker", "step.two", {"count": 2}, at=t0 + timedelta(seconds=10))
    assert e1.prev_hash == GENESIS_HASH
    assert e2.prev_hash == e1.hash
    assert log.verify(require_nonempty=True) == 2

    raw = log.export_json()
    reloaded = AuditLog.from_json(raw, require_nonempty=True)
    assert reloaded.entries == log.entries

    with pytest.raises(AuditChainError, match="cannot precede"):
        log.append("worker", "step.back", {"count": 3}, at=t0)

    # Floats are forbidden in audit payloads (preventing IEEE-754/Decimal hash failures).
    with pytest.raises(AuditChainError, match="floats are forbidden"):
        log.append("worker", "step.float", {"x": 1.5}, at=t0 + timedelta(seconds=20))

    # Tamper serialized payload_json directly -> AuditEntry self-hash fails on load.
    doc = json.loads(raw)
    doc["entries"][1]["payload_json"] = '{"count":99}'
    with pytest.raises(AuditChainError, match="invalid audit entry"):
        AuditLog.from_json(json.dumps(doc).encode("utf-8"))

    # Empty log fails when require_nonempty=True.
    with pytest.raises(AuditChainError, match="empty"):
        AuditLog().verify(require_nonempty=True)

    # Broken prev_hash link in AuditLog fails immediately in __init__.
    alt = AuditLog()
    alt.append("worker", "step.one", {"count": 99}, at=t0)
    solo_e1 = alt.entries[0]
    with pytest.raises(AuditChainError, match=r"sequence|prev_hash"):
        AuditLog(entries=(e1, solo_e1))

    # Check direct AuditEntry strictness against naive timestamp.
    with pytest.raises(ValueError):
        AuditEntry(
            seq=1,
            at=datetime(2026, 12, 5, 10, 0),  # type: ignore[arg-type]
            actor="worker",
            action="test",
            payload_json="{}",
            prev_hash=GENESIS_HASH,
            hash="0" * 64,
        )


def test_persist_receipt_and_snapshot_feeds_db_restore_manifest(tmp_path: Path) -> None:
    store_root = tmp_path / "store"
    store_root.mkdir()
    store = ObjectStore(store_root)
    query = EodQuery(
        exchange="NSE",
        isin=ISIN,
        symbol="SYNTH",
        start=date(2026, 12, 4),
        end=date(2026, 12, 4),
        identity_reference="sec-1",
    )
    obs = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    com = datetime(2026, 12, 5, 10, 5, tzinfo=UTC)
    raw_bytes = json.dumps(
        {
            "status": "success",
            "data": {"candles": [["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1000, 0]]},
        }
    ).encode("utf-8")
    ref = archive(
        store,
        raw_bytes,
        provider="upstox",
        query=query,
        observed_at=obs,
        timestamp_convention="offset",
    )

    conn = _FakePgConnection()
    persist_eod_receipt(conn, store, ref.digest)
    # Exact retry is idempotent.
    persist_eod_receipt(conn, store, ref.digest)
    assert len(conn.objects) == 2
    assert len(conn.receipts) == 1

    machine = TimeMachine()
    snapshot = accept_eod_receipt(
        store,
        machine,
        ref.digest,
        master=_master(),
        calendar=TradingCalendar(),
        committed_at=com,
        master_reference="synthetic-master-v1",
    )
    audit = AuditLog()
    result = persist_snapshot(conn, store, snapshot, audit_log=audit)
    assert result.snapshot_digest == snapshot.digest()
    assert result.prepared_audit_entry is not None
    # AuditLog stays unchanged until the caller commits after DB transaction commit.
    assert audit.entries == ()
    audit.commit_entry(result.prepared_audit_entry)
    assert len(conn.objects) == 3
    assert len(conn.snapshots) == 1
    assert len(conn.source_versions) == 1
    assert len(conn.audit_rows) == 1
    assert audit.verify(require_nonempty=True) == 1

    manifest = capture_db_manifest(conn, as_of=date(2026, 12, 5))
    report = verify_restore(
        store,
        export_time_machine(machine),
        manifest,
        restore_started_at=com + timedelta(seconds=10),
        restore_completed_at=com + timedelta(seconds=12),
    )
    assert report.status == "passed"
    assert report.verified_objects == 3
    assert report.recovered_snapshots == 1
    assert report.ledger_reconciled is True


def test_persist_snapshot_does_not_mutate_audit_log_on_sql_failure(tmp_path: Path) -> None:
    store_root = tmp_path / "store"
    store_root.mkdir()
    store = ObjectStore(store_root)
    query = EodQuery(
        exchange="NSE",
        isin=ISIN,
        symbol="SYNTH",
        start=date(2026, 12, 4),
        end=date(2026, 12, 4),
        identity_reference="sec-1",
    )
    obs = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    com = datetime(2026, 12, 5, 10, 5, tzinfo=UTC)
    raw_bytes = json.dumps(
        {
            "status": "success",
            "data": {"candles": [["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1000, 0]]},
        }
    ).encode("utf-8")
    ref = archive(
        store,
        raw_bytes,
        provider="upstox",
        query=query,
        observed_at=obs,
        timestamp_convention="offset",
    )
    machine = TimeMachine()
    snapshot = accept_eod_receipt(
        store,
        machine,
        ref.digest,
        master=_master(),
        calendar=TradingCalendar(),
        committed_at=com,
        master_reference="synthetic-master-v1",
    )

    failing_conn = _FakePgConnection(fail_on_audit=True)
    persist_eod_receipt(failing_conn, store, ref.digest)
    audit = AuditLog()
    with pytest.raises(RuntimeError, match="simulated audit write failure"):
        persist_snapshot(failing_conn, store, snapshot, audit_log=audit)
    assert audit.entries == ()

    # Missing ObjectStore blob refuses missing receipt before DB writes.
    with pytest.raises(FileNotFoundError):
        persist_eod_receipt(failing_conn, store, "f" * 64)

    # Empty snapshot refused explicitly.
    with pytest.raises(AcceptanceError, match="empty"):
        persist_snapshot(
            failing_conn,
            store,
            snapshot.model_copy(update={"accepted": ()}),
        )
