"""Tests for Postgres Phase 3-4 schema definitions and paper repository helpers."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from sanjaya.models.trial_registry import ModelTrialSpec
from sanjaya.portfolio.paper_journal import PaperPortfolioJournal
from sanjaya.portfolio.pg_paper_store import (
    PaperOutboxEvent,
    PaperStoreError,
    enqueue_paper_outbox_event,
    persist_model_trial,
    persist_paper_journal_entry,
    verify_phase4_schema_sql,
)


class _FakeCursor:
    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state
        self._last_row: tuple[Any, ...] | None = None

    def execute(self, query: str, params: Sequence[Any] | None = None) -> None:
        self.state["queries"].append((query, tuple(params or ())))
        if "INTO ledger.decision_outbox" in query and params is not None:
            idem = str(params[0])
            outbox: set[str] = self.state["outbox_keys"]
            if idem in outbox:
                self._last_row = None
            else:
                outbox.add(idem)
                self._last_row = (idem,)
        else:
            self._last_row = None

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._last_row

    def fetchall(self) -> list[tuple[Any, ...]]:
        return []

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *args: object) -> bool:
        return False


class _FakeConn:
    def __init__(self) -> None:
        self.state: dict[str, Any] = {"queries": [], "outbox_keys": set()}

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self.state)


def test_real_postgres_init_sql_includes_phase4_tables_and_triggers() -> None:
    verify_phase4_schema_sql()
    with pytest.raises(PaperStoreError):
        verify_phase4_schema_sql("CREATE TABLE IF NOT EXISTS raw.objects (digest text);")


def test_persist_journal_outbox_dedup_and_model_trial() -> None:
    conn = _FakeConn()
    ts = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)

    journal = PaperPortfolioJournal()
    entry = journal.deposit_capital(
        amount_inr=Decimal("500000"),
        posted_at=ts,
        idempotency_key="fund:1",
    )
    entry_hash = persist_paper_journal_entry(conn, entry, mode="A1_paper")
    assert entry_hash == entry.entry_sha256

    evt = PaperOutboxEvent(
        idempotency_key="outbox:DEC-1",
        decision_id="DEC-1",
        symbol="TCS",
        mode="A1_paper",
        action="execute",
        status="pending",
        payload={"limit_inr": "3400.00"},
        created_at=ts,
    )
    assert enqueue_paper_outbox_event(conn, evt) is True
    assert enqueue_paper_outbox_event(conn, evt) is False

    spec = ModelTrialSpec(
        trial_id="TRIAL-2026-01",
        model_family="compounder_ranker",
        version="1.0.0",
        feature_manifest_digest="a" * 64,
        training_cutoff_at=ts,
        registered_at=ts,
        hypothesis_ref="hyp:quality_mos",
    )
    assert persist_model_trial(conn, spec) == "TRIAL-2026-01"
    assert len(conn.state["queries"]) == 4


def test_live_or_invalid_mode_is_rejected() -> None:
    conn = _FakeConn()
    ts = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)

    with pytest.raises(ValidationError):
        PaperOutboxEvent(
            idempotency_key="outbox:LIVE",
            decision_id="DEC-LIVE",
            symbol="TCS",
            mode="A3_live",  # type: ignore[arg-type]
            action="execute",
            created_at=ts,
        )

    journal = PaperPortfolioJournal()
    entry = journal.deposit_capital(
        amount_inr=Decimal("1000"),
        posted_at=ts,
        idempotency_key="fund:2",
    )
    with pytest.raises(PaperStoreError):
        persist_paper_journal_entry(conn, entry, mode="live")  # type: ignore[arg-type]
