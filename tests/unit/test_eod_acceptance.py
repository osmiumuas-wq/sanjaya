"""Historical identity binding, Time Machine acceptance and replay tests (T0.8/T0.10/T0.11)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from sanjaya.core.object_store import IntegrityError, ObjectStore
from sanjaya.ingest.exchange import upstox
from sanjaya.ingest.exchange.acceptance import (
    AcceptanceError,
    accept_eod_receipt,
    bars_from_as_of,
    export_time_machine,
    plan_queries,
    replay_time_machine,
    verify_batch_identity,
)
from sanjaya.ingest.exchange.eod import IST, EodBatch, EodQuery
from sanjaya.ingest.exchange.receipts import ReceiptError, archive
from sanjaya.quality import Bar, check_bars
from sanjaya.reconciliation import reconcile
from sanjaya.secmaster import (
    LifecycleEvent,
    NamePeriod,
    Security,
    SecurityMaster,
    SymbolPeriod,
    TradingCalendar,
    TradingSession,
    UnknownSecurity,
)
from sanjaya.time_machine import SourceVersion, TimeMachine

ISIN = "INE002A01018"
OBSERVED = datetime(2026, 12, 10, 3, tzinfo=UTC)
COMMITTED = datetime(2026, 12, 10, 3, 5, tzinfo=UTC)


@pytest.fixture
def master() -> SecurityMaster:
    return SecurityMaster(
        [
            Security(
                isin=ISIN,
                names=(NamePeriod(name="Synthetic Holdings Ltd", valid_from=date(2020, 1, 1)),),
                symbols=(
                    SymbolPeriod(
                        symbol="OLDHOLD",
                        exchange="NSE",
                        series="EQ",
                        valid_from=date(2024, 1, 1),
                        valid_to=date(2025, 6, 30),
                    ),
                    SymbolPeriod(
                        symbol="NEWHOLD",
                        exchange="NSE",
                        series="EQ",
                        valid_from=date(2025, 7, 1),
                        valid_to=date(2026, 12, 20),
                    ),
                ),
                events=(
                    LifecycleEvent(kind="listed", exchange="NSE", effective_on=date(2024, 1, 1)),
                    LifecycleEvent(
                        kind="suspended", exchange="NSE", effective_on=date(2026, 5, 10)
                    ),
                    LifecycleEvent(kind="resumed", exchange="NSE", effective_on=date(2026, 5, 15)),
                    LifecycleEvent(
                        kind="delisted", exchange="NSE", effective_on=date(2026, 12, 21)
                    ),
                ),
            )
        ]
    )


@pytest.fixture
def calendar() -> TradingCalendar:
    return TradingCalendar(
        holidays={date(2026, 12, 3): "Synthetic Holiday"},
        special_sessions={
            date(2026, 12, 6): (
                TradingSession(
                    kind="special",
                    opens=datetime(2026, 12, 6, 18, 15).time(),
                    closes=datetime(2026, 12, 6, 19, 15).time(),
                    reason="Muhurat",
                ),
            )
        },
    )


def test_plan_queries_splits_symbol_changes_suspensions_and_window_bounds(
    master: SecurityMaster,
) -> None:
    plan = plan_queries(
        master,
        isin=ISIN,
        exchange="NSE",
        start=date(2025, 1, 1),
        end=date(2026, 12, 25),
        master_reference="secmaster-v1",
    )
    assert [(q.symbol, q.start, q.end) for q in plan.queries] == [
        ("OLDHOLD", date(2025, 1, 1), date(2025, 6, 30)),
        ("NEWHOLD", date(2025, 7, 1), date(2026, 5, 9)),
        ("NEWHOLD", date(2026, 5, 15), date(2026, 12, 20)),
    ]
    assert plan.unlisted_spans == (
        (date(2026, 5, 10), date(2026, 5, 14)),
        (date(2026, 12, 21), date(2026, 12, 25)),
    )
    assert all(q.identity_reference.startswith("secmaster-v1:") for q in plan.queries)

    long_plan = plan_queries(
        master,
        isin=ISIN,
        exchange="NSE",
        start=date(2024, 1, 1),
        end=date(2025, 6, 30),
        master_reference="secmaster-v1",
    )
    assert [(q.start, q.end) for q in long_plan.queries] == [
        (date(2024, 1, 1), date(2024, 12, 31)),
        (date(2025, 1, 1), date(2025, 6, 30)),
    ]
    assert all((q.end - q.start).days < 366 for q in long_plan.queries)


def test_plan_queries_rejects_unknown_isin_and_handles_unlisted_exchange(
    master: SecurityMaster,
) -> None:
    with pytest.raises(UnknownSecurity):
        plan_queries(
            master,
            isin="INE009A01021",
            exchange="NSE",
            start=date(2026, 12, 1),
            end=date(2026, 12, 4),
            master_reference="secmaster-v1",
        )
    bse = plan_queries(
        master,
        isin=ISIN,
        exchange="BSE",
        start=date(2026, 12, 1),
        end=date(2026, 12, 4),
        master_reference="secmaster-v1",
    )
    assert bse.queries == ()
    assert bse.unlisted_spans == ((date(2026, 12, 1), date(2026, 12, 4)),)
    with pytest.raises(AcceptanceError):
        plan_queries(
            master,
            isin=ISIN,
            exchange="NSE",
            start=date(2026, 12, 5),
            end=date(2026, 12, 1),
            master_reference="secmaster-v1",
        )


def test_verify_batch_identity_enforces_single_symbol_listing_and_calendar(
    master: SecurityMaster, calendar: TradingCalendar
) -> None:
    good_query = EodQuery(
        isin=ISIN,
        exchange="NSE",
        symbol="NEWHOLD",
        identity_reference="secmaster-v1",
        start=date(2026, 12, 1),
        end=date(2026, 12, 6),
    )
    good_raw = json.dumps(
        {
            "status": "success",
            "data": {
                "candles": [
                    ["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1000, 0],
                    ["2026-12-06T00:00:00+05:30", 104, 106, 103, 105, 500, 0],
                ]
            },
        }
    ).encode()
    good_batch = upstox.decode(good_raw, good_query, observed_at=OBSERVED)
    verify_batch_identity(good_batch, master, calendar=calendar)

    holiday_raw = json.dumps(
        {
            "status": "success",
            "data": {"candles": [["2026-12-03T00:00:00+05:30", 100, 105, 99, 104, 1000, 0]]},
        }
    ).encode()
    holiday_batch = upstox.decode(holiday_raw, good_query, observed_at=OBSERVED)
    with pytest.raises(AcceptanceError, match="trading day"):
        verify_batch_identity(holiday_batch, master, calendar=calendar)

    wrong_symbol = good_query.model_copy(update={"symbol": "WRONG"})
    with pytest.raises(AcceptanceError, match="symbol"):
        verify_batch_identity(upstox.decode(good_raw, wrong_symbol, observed_at=OBSERVED), master)

    cross_rename = EodQuery(
        isin=ISIN,
        exchange="NSE",
        symbol="NEWHOLD",
        identity_reference="secmaster-v1",
        start=date(2025, 6, 25),
        end=date(2025, 7, 5),
    )
    rename_raw = json.dumps(
        {
            "status": "success",
            "data": {"candles": [["2025-07-02T00:00:00+05:30", 100, 105, 99, 104, 1000, 0]]},
        }
    ).encode()
    with pytest.raises(AcceptanceError, match="symbol"):
        verify_batch_identity(upstox.decode(rename_raw, cross_rename, observed_at=OBSERVED), master)

    cross_suspension = EodQuery(
        isin=ISIN,
        exchange="NSE",
        symbol="NEWHOLD",
        identity_reference="secmaster-v1",
        start=date(2026, 5, 8),
        end=date(2026, 5, 18),
    )
    susp_raw = json.dumps(
        {
            "status": "success",
            "data": {"candles": [["2026-05-08T00:00:00+05:30", 100, 105, 99, 104, 1000, 0]]},
        }
    ).encode()
    with pytest.raises(AcceptanceError, match="not listed"):
        verify_batch_identity(
            upstox.decode(susp_raw, cross_suspension, observed_at=OBSERVED), master
        )


def test_accept_eod_receipt_pins_time_machine_without_fabricating_public_history(
    tmp_path: Path, master: SecurityMaster, calendar: TradingCalendar
) -> None:
    store = ObjectStore(tmp_path)
    machine = TimeMachine()
    plan = plan_queries(
        master,
        isin=ISIN,
        exchange="NSE",
        start=date(2026, 12, 1),
        end=date(2026, 12, 4),
        master_reference="secmaster-v1",
    )
    query = plan.queries[0]
    up_raw = json.dumps(
        {
            "status": "success",
            "data": {
                "candles": [
                    ["2026-12-01T00:00:00+05:30", 98, 101, 97, 100, 900, 0],
                    ["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1000, 0],
                ]
            },
        }
    ).encode()
    up_ref = archive(
        store,
        up_raw,
        provider="upstox",
        query=query,
        observed_at=OBSERVED,
        timestamp_convention="offset",
    )
    snap1 = accept_eod_receipt(
        store,
        machine,
        up_ref.digest,
        master=master,
        committed_at=COMMITTED,
        master_reference="secmaster-v1",
        calendar=calendar,
        calendar_reference="cal-v1",
    )
    assert snap1.sequence == 1
    assert f"receipt:{up_ref.digest}" in snap1.manifest.transformations
    assert machine.as_of(COMMITTED, mode="public").facts == ()

    observed = machine.as_of(COMMITTED, mode="observed")
    up_bars = bars_from_as_of(observed, provider="upstox", exchange="NSE")
    assert [bar.on for bar in up_bars] == [date(2026, 12, 1), date(2026, 12, 4)]
    quality = check_bars(up_bars, as_of=date(2026, 12, 4), calendar=calendar)
    assert quality.status == "degraded"  # Dec 2 is missing session, Dec 3 is holiday

    td_raw = (
        b"timestamp,open,high,low,close,volume\n"
        b"2026-12-01T15:30:00,98,101,97,100,900\n"
        b"2026-12-04T15:30:00,100,105,99,104,1000\n"
    )
    td_ref = archive(
        store,
        td_raw,
        provider="truedata",
        query=query,
        observed_at=OBSERVED,
        timestamp_convention="Asia/Kolkata",
    )
    known = datetime(2026, 12, 4, 18, 0, tzinfo=IST)
    snap2 = accept_eod_receipt(
        store,
        machine,
        td_ref.digest,
        master=master,
        committed_at=COMMITTED + timedelta(minutes=1),
        master_reference="secmaster-v1",
        calendar=calendar,
        calendar_reference="cal-v1",
        known_at=known,
        quality="exact",
    )
    assert snap2.sequence == 2
    assert len(bars_from_as_of(machine.as_of(known, mode="public"), provider="truedata")) == 2

    reconciled = reconcile(
        bars_from_as_of(
            machine.as_of(COMMITTED + timedelta(minutes=1), mode="observed"), provider="truedata"
        ),
        bars_from_as_of(
            machine.as_of(COMMITTED + timedelta(minutes=1), mode="observed"), provider="upstox"
        ),
        as_of=date(2026, 12, 4),
    )
    assert reconciled.coverage == 1 and reconciled.issues == ()


@pytest.mark.parametrize(
    ("provider", "vendor_identifier", "timestamp_convention", "payload"),
    [
        (
            "angelone",
            "321",
            "offset",
            b'{"status":true,"errorcode":"","data":'
            b'[["2026-12-04T00:00:00+05:30",100,105,99,104,1000]]}',
        ),
        (
            "fyers",
            "NSE:NEWHOLD-EQ",
            "seconds",
            b'{"s":"ok","code":200,"candles":[[1796322600,100,105,99,104,1000]]}',
        ),
    ],
)
def test_comparator_requires_historical_identity_before_snapshot(
    tmp_path: Path,
    master: SecurityMaster,
    provider: str,
    vendor_identifier: str,
    timestamp_convention: str,
    payload: bytes,
) -> None:
    store = ObjectStore(tmp_path)
    machine = TimeMachine()
    query = plan_queries(
        master,
        isin=ISIN,
        exchange="NSE",
        start=date(2026, 12, 4),
        end=date(2026, 12, 4),
        master_reference="secmaster-v1",
    ).queries[0]

    def save(identifier: str) -> str:
        return archive(
            store,
            payload,
            provider=provider,
            query=EodQuery.model_validate({**query.model_dump(), "vendor_identifier": identifier}),
            observed_at=OBSERVED,
            timestamp_convention=timestamp_convention,
        ).digest

    if provider == "angelone":
        with pytest.raises(AcceptanceError, match="dated symbol-token binding"):
            accept_eod_receipt(
                store,
                machine,
                save(vendor_identifier),
                master=master,
                committed_at=COMMITTED,
                master_reference="secmaster-v1",
            )
        assert machine.snapshots == ()
        return

    with pytest.raises(AcceptanceError, match="series"):
        accept_eod_receipt(
            store,
            machine,
            save("NSE:NEWHOLD-BE"),
            master=master,
            committed_at=COMMITTED,
            master_reference="secmaster-v1",
        )

    snapshot = accept_eod_receipt(
        store,
        machine,
        save(vendor_identifier),
        master=master,
        committed_at=COMMITTED,
        master_reference="secmaster-v1",
    )
    assert snapshot.sequence == 1
    replayed = replay_time_machine(ObjectStore(tmp_path), export_time_machine(machine))
    result = replayed.as_of(COMMITTED, mode="observed")
    assert [bar.close for bar in bars_from_as_of(result, provider=provider, exchange="NSE")] == [
        104
    ]
    assert replayed.as_of(COMMITTED, mode="public").facts == ()


def test_fyers_bse_series_is_accepted_against_historical_master(tmp_path: Path) -> None:
    day = date(2026, 12, 4)
    with pytest.raises(ValueError, match="BSE equity groups"):
        SymbolPeriod(symbol="FIXTURE", exchange="NSE", series="A", valid_from=day)
    master = SecurityMaster(
        [
            Security(
                isin=ISIN,
                names=(NamePeriod(name="Synthetic Holdings Ltd", valid_from=day),),
                symbols=(
                    SymbolPeriod(symbol="FIXTURE", exchange="BSE", series="A", valid_from=day),
                ),
                events=(LifecycleEvent(kind="listed", exchange="BSE", effective_on=day),),
            )
        ]
    )
    query = plan_queries(
        master, isin=ISIN, exchange="BSE", start=day, end=day, master_reference="bse-master"
    ).queries[0]
    store = ObjectStore(tmp_path)
    ref = archive(
        store,
        b'{"s":"ok","code":200,"candles":[[1796322600,100,105,99,104,1000]]}',
        provider="fyers",
        query=EodQuery.model_validate({**query.model_dump(), "vendor_identifier": "BSE:FIXTURE-A"}),
        observed_at=OBSERVED,
        timestamp_convention="seconds",
    )
    machine = TimeMachine()
    accept_eod_receipt(
        store,
        machine,
        ref.digest,
        master=master,
        committed_at=COMMITTED,
        master_reference="bse-master",
    )
    result = replay_time_machine(store, export_time_machine(machine)).as_of(
        COMMITTED, mode="observed"
    )
    assert [bar.close for bar in bars_from_as_of(result, provider="fyers", exchange="BSE")] == [104]


def test_accept_eod_receipt_supports_revisions_and_quarantines_unlinked_conflicts(
    tmp_path: Path, master: SecurityMaster
) -> None:
    store = ObjectStore(tmp_path)
    machine = TimeMachine()
    query = plan_queries(
        master,
        isin=ISIN,
        exchange="NSE",
        start=date(2026, 12, 4),
        end=date(2026, 12, 4),
        master_reference="secmaster-v1",
    ).queries[0]
    first_raw = b"timestamp,open,high,low,close,volume\n2026-12-04T15:30:00,100,105,99,104,1000\n"
    first_ref = archive(
        store,
        first_raw,
        provider="truedata",
        query=query,
        observed_at=OBSERVED,
        timestamp_convention="Asia/Kolkata",
    )
    snap1 = accept_eod_receipt(
        store,
        machine,
        first_ref.digest,
        master=master,
        committed_at=COMMITTED,
        master_reference="secmaster-v1",
    )
    first_source_id = snap1.accepted[0].source_id

    corrected_raw = (
        b"timestamp,open,high,low,close,volume\n2026-12-04T15:30:00,100,105,99,103,1000\n"
    )
    corrected_ref = archive(
        store,
        corrected_raw,
        provider="truedata",
        query=query,
        observed_at=OBSERVED + timedelta(hours=1),
        timestamp_convention="Asia/Kolkata",
    )
    accept_eod_receipt(
        store,
        machine,
        corrected_ref.digest,
        master=master,
        committed_at=COMMITTED + timedelta(hours=1),
        master_reference="secmaster-v1",
        revision_of={date(2026, 12, 4): first_source_id},
    )
    assert bars_from_as_of(machine.as_of(COMMITTED, mode="observed"))[0].close == 104
    assert (
        bars_from_as_of(machine.as_of(COMMITTED + timedelta(hours=1), mode="observed"))[0].close
        == 103
    )

    conflict_raw = (
        b"timestamp,open,high,low,close,volume\n2026-12-04T15:30:00,100,105,99,102,1000\n"
    )
    conflict_ref = archive(
        store,
        conflict_raw,
        provider="truedata",
        query=query,
        observed_at=OBSERVED + timedelta(hours=2),
        timestamp_convention="Asia/Kolkata",
    )
    accept_eod_receipt(
        store,
        machine,
        conflict_ref.digest,
        master=master,
        committed_at=COMMITTED + timedelta(hours=2),
        master_reference="secmaster-v1",
    )
    quarantined = machine.as_of(COMMITTED + timedelta(hours=2), mode="observed")
    assert quarantined.facts == ()
    assert len(quarantined.quarantined) == 1


def test_accept_eod_receipt_is_atomic_on_error_and_replays_from_index(
    tmp_path: Path, master: SecurityMaster
) -> None:
    store = ObjectStore(tmp_path)
    machine = TimeMachine()
    query = plan_queries(
        master,
        isin=ISIN,
        exchange="NSE",
        start=date(2026, 12, 4),
        end=date(2026, 12, 4),
        master_reference="secmaster-v1",
    ).queries[0]
    raw = json.dumps(
        {
            "status": "success",
            "data": {"candles": [["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1000, 0]]},
        }
    ).encode()
    ref = archive(
        store,
        raw,
        provider="upstox",
        query=query,
        observed_at=OBSERVED,
        timestamp_convention="offset",
    )

    with pytest.raises(AcceptanceError):
        accept_eod_receipt(
            store,
            machine,
            ref.digest,
            master=master,
            committed_at=OBSERVED - timedelta(minutes=1),
            master_reference="secmaster-v1",
        )
    assert machine.snapshots == ()
    assert machine.as_of(COMMITTED, mode="observed").facts == ()

    with pytest.raises(AcceptanceError):
        accept_eod_receipt(
            store,
            machine,
            ref.digest,
            master=master,
            committed_at=COMMITTED,
            master_reference="secmaster-v1",
            revision_of={date(2026, 12, 4): "missing-parent"},
        )
    assert machine.snapshots == ()

    snap = accept_eod_receipt(
        store,
        machine,
        ref.digest,
        master=master,
        committed_at=COMMITTED,
        master_reference="secmaster-v1",
    )
    index_bytes = export_time_machine(machine)
    reopened = ObjectStore(tmp_path)
    replayed = replay_time_machine(reopened, index_bytes)
    assert replayed.snapshots == machine.snapshots
    assert replayed.as_of(COMMITTED, mode="observed") == machine.as_of(COMMITTED, mode="observed")

    # Tampered index digest or corrupted object in ObjectStore must fail closed.
    tampered = index_bytes.replace(snap.accepted[0].source_id.encode(), b"tampered-source-id")
    with pytest.raises((AcceptanceError, ReceiptError)):
        replay_time_machine(reopened, tampered)

    obj_digest = snap.accepted[0].content_digest
    (tmp_path / "sha256" / obj_digest[:2] / obj_digest).write_bytes(b"corrupt")
    with pytest.raises(IntegrityError):
        replay_time_machine(reopened, index_bytes)


def test_accept_prechecks_uncommitted_versions_and_dissemination_date(
    tmp_path: Path, master: SecurityMaster
) -> None:
    store = ObjectStore(tmp_path)
    machine = TimeMachine()
    query = plan_queries(
        master,
        isin=ISIN,
        exchange="NSE",
        start=date(2026, 12, 1),
        end=date(2026, 12, 4),
        master_reference="secmaster-v1",
    ).queries[0]
    raw = json.dumps(
        {
            "status": "success",
            "data": {
                "candles": [
                    ["2026-12-01T00:00:00+05:30", 98, 101, 97, 100, 900, 0],
                    ["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1000, 0],
                ]
            },
        }
    ).encode()
    ref = archive(
        store,
        raw,
        provider="upstox",
        query=query,
        observed_at=OBSERVED,
        timestamp_convention="offset",
    )

    # Dissemination date before the latest bar's trading date must fail without public leakage.
    with pytest.raises(AcceptanceError, match="bar trading date"):
        accept_eod_receipt(
            store,
            machine,
            ref.digest,
            master=master,
            committed_at=COMMITTED,
            master_reference="secmaster-v1",
            known_at=datetime(2026, 12, 3, 18, 0, tzinfo=IST),
            quality="exact",
        )
    assert machine.as_of(COMMITTED, mode="public").facts == ()

    # Pre-registered uncommitted collision on bar 2 must not leak bar 1 into public mode.
    second_fact_id = f"eod:upstox:NSE:{ISIN}:2026-12-04:unknown"
    colliding_id = f"{second_fact_id}@{ref.digest}"
    machine.register(
        SourceVersion(
            source_id=colliding_id,
            fact_id=second_fact_id,
            value="pre-registered",
            valid_from=date(2026, 12, 4),
            valid_to=date(2026, 12, 4),
            known_at=None,
            received_at=OBSERVED,
            quality="ambiguous",
            provenance="synthetic",
            content_digest="0" * 64,
        )
    )
    with pytest.raises(AcceptanceError, match="already"):
        accept_eod_receipt(
            store,
            machine,
            ref.digest,
            master=master,
            committed_at=COMMITTED,
            master_reference="secmaster-v1",
            known_at=datetime(2026, 12, 4, 18, 0, tzinfo=IST),
            quality="exact",
        )
    assert machine.as_of(COMMITTED, mode="public").facts == ()
    assert machine.snapshots == ()


def test_replay_rejects_recomputed_forgeries_and_strict_type_tricks(
    tmp_path: Path, master: SecurityMaster
) -> None:
    store = ObjectStore(tmp_path)
    machine = TimeMachine()
    query = plan_queries(
        master,
        isin=ISIN,
        exchange="NSE",
        start=date(2026, 12, 1),
        end=date(2026, 12, 4),
        master_reference="secmaster-v1",
    ).queries[0]
    raw = json.dumps(
        {
            "status": "success",
            "data": {
                "candles": [
                    ["2026-12-01T00:00:00+05:30", 98, 101, 97, 100, 900, 0],
                    ["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1000, 0],
                ]
            },
        }
    ).encode()
    ref = archive(
        store,
        raw,
        provider="upstox",
        query=query,
        observed_at=OBSERVED,
        timestamp_convention="offset",
    )
    snap = accept_eod_receipt(
        store,
        machine,
        ref.digest,
        master=master,
        committed_at=COMMITTED,
        master_reference="secmaster-v1",
    )
    payload = json.loads(export_time_machine(machine))

    def _with_recomputed_digest(mutated: dict[str, object]) -> bytes:
        from sanjaya.time_machine import Snapshot

        snaps = mutated["snapshots"]
        assert isinstance(snaps, list)
        mutated["snapshot_digests"] = [Snapshot.model_validate(item).digest() for item in snaps]
        return json.dumps(mutated).encode()

    # 1. Forged fact_id with recomputed snapshot digest must be refused.
    forged_fact = json.loads(json.dumps(payload))
    forged_fact["snapshots"][0]["accepted"][0]["fact_id"] = (
        "eod:other:NSE:INE002A01018:2026-12-01:unknown"
    )
    with pytest.raises(AcceptanceError):
        replay_time_machine(store, _with_recomputed_digest(forged_fact))

    # 2. Partial receipt (dropping bar 2) with recomputed digest must be refused.
    partial = json.loads(json.dumps(payload))
    first_only = partial["snapshots"][0]["accepted"][:1]
    partial["snapshots"][0]["accepted"] = first_only
    partial["snapshots"][0]["manifest"]["source_objects"] = [first_only[0]["content_digest"]]
    with pytest.raises(AcceptanceError):
        replay_time_machine(store, _with_recomputed_digest(partial))

    # 3. Empty snapshot with recomputed digest must be refused.
    empty_snap = json.loads(json.dumps(payload))
    empty_snap["snapshots"][0]["accepted"] = []
    empty_snap["snapshots"][0]["manifest"]["source_objects"] = []
    with pytest.raises(AcceptanceError):
        replay_time_machine(store, _with_recomputed_digest(empty_snap))

    # 4. Dangling revision_of with recomputed digest must be refused.
    dangling = json.loads(json.dumps(payload))
    dangling["snapshots"][0]["accepted"][0]["revision_of"] = "missing-parent"
    with pytest.raises(AcceptanceError):
        replay_time_machine(store, _with_recomputed_digest(dangling))

    # 5. Bool sequence (`True` -> 1) must be refused as AcceptanceError.
    bool_seq = json.loads(json.dumps(payload))
    bool_seq["snapshots"][0]["sequence"] = True
    with pytest.raises(AcceptanceError):
        replay_time_machine(store, _with_recomputed_digest(bool_seq))

    # 6. Manipulated manifest parser with recomputed digest must be refused.
    bad_manifest = json.loads(json.dumps(payload))
    bad_manifest["snapshots"][0]["manifest"]["parser"] = "forged-parser"
    with pytest.raises(AcceptanceError):
        replay_time_machine(store, _with_recomputed_digest(bad_manifest))

    # 7. Look-ahead known_at and numeric committed_at with recomputed digest must be refused.
    lookahead = json.loads(json.dumps(payload))
    lookahead["snapshots"][0]["accepted"][0]["quality"] = "exact"
    lookahead["snapshots"][0]["accepted"][0]["known_at"] = "2026-11-30T10:00:00Z"
    with pytest.raises(AcceptanceError):
        replay_time_machine(store, _with_recomputed_digest(lookahead))

    numeric_time = json.loads(json.dumps(payload))
    numeric_time["snapshots"][0]["committed_at"] = 1796871900
    with pytest.raises(AcceptanceError):
        replay_time_machine(store, json.dumps(numeric_time).encode())

    # 8. Out-of-range JSON float exponent in index payload must raise AcceptanceError.
    with pytest.raises(AcceptanceError):
        replay_time_machine(store, b'{"a":1e9999999999999999999999999999}')

    assert len(snap.accepted) == 2


def test_bars_from_as_of_and_identity_edge_boundaries(tmp_path: Path) -> None:
    # Mixed TimeMachine: plain-text non-JSON fact alongside a real accepted Global Datafeeds bar.
    store = ObjectStore(tmp_path)
    machine = TimeMachine()
    machine.register(
        SourceVersion(
            source_id="plain-text-note",
            fact_id="note-1",
            value="plain text, not json",
            valid_from=date(2026, 12, 4),
            valid_to=date(2026, 12, 4),
            known_at=None,
            received_at=OBSERVED,
            quality="ambiguous",
            provenance="synthetic",
            content_digest="1" * 64,
        )
    )
    machine.register(
        SourceVersion(
            source_id="huge-float-note",
            fact_id="note-2",
            value="[1e9999999999999999999999999999]",
            valid_from=date(2026, 12, 4),
            valid_to=date(2026, 12, 4),
            known_at=None,
            received_at=OBSERVED,
            quality="ambiguous",
            provenance="synthetic",
            content_digest="3" * 64,
        )
    )
    from sanjaya.time_machine import Snapshot, SnapshotManifest

    note_version = machine.registered("plain-text-note")
    huge_version = machine.registered("huge-float-note")
    assert note_version is not None and huge_version is not None
    machine.commit(
        Snapshot(
            sequence=1,
            committed_at=COMMITTED,
            manifest=SnapshotManifest(
                parser="p",
                taxonomy="t",
                schema_version="s",
                configuration="c",
                universe="u",
                calendar="cal",
                cost_schedule="cost",
                source_objects=("1" * 64, "3" * 64),
            ),
            accepted=(note_version, huge_version),
        )
    )
    series_master = SecurityMaster(
        [
            Security(
                isin=ISIN,
                names=(
                    NamePeriod(
                        name="First Name",
                        valid_from=date(2026, 1, 1),
                        valid_to=date(2026, 12, 2),
                    ),
                    NamePeriod(
                        name="Second Name",
                        valid_from=date(2026, 12, 3),
                        valid_to=date.max,
                    ),
                ),
                symbols=(
                    SymbolPeriod(
                        symbol="SERCO",
                        exchange="NSE",
                        series="EQ",
                        valid_from=date(2026, 1, 1),
                        valid_to=date(2026, 12, 2),
                    ),
                    SymbolPeriod(
                        symbol="SERCO",
                        exchange="NSE",
                        series="BE",
                        valid_from=date(2026, 12, 3),
                        valid_to=date.max,
                    ),
                ),
                events=(
                    LifecycleEvent(kind="listed", exchange="NSE", effective_on=date(2026, 1, 1)),
                ),
            )
        ]
    )
    split_plan = plan_queries(
        series_master,
        isin=ISIN,
        exchange="NSE",
        start=date(2026, 12, 1),
        end=date(2026, 12, 4),
        master_reference="secmaster-v1",
    )
    assert [(q.start, q.end) for q in split_plan.queries] == [
        (date(2026, 12, 1), date(2026, 12, 2)),
        (date(2026, 12, 3), date(2026, 12, 4)),
    ]
    gd_raw = json.dumps(
        {
            "OHLC": [
                {
                    "OPEN": "100",
                    "HIGH": "105",
                    "LOW": "99",
                    "CLOSE": "104",
                    "TRADEDQTY": 1000,
                    "LASTTRADETIME": int(datetime(2026, 12, 4, 10, tzinfo=UTC).timestamp()) * 1000,
                }
            ]
        }
    ).encode()
    gd_ref = archive(
        store,
        gd_raw,
        provider="globaldatafeeds",
        query=split_plan.queries[1],
        observed_at=OBSERVED,
        timestamp_convention="milliseconds",
    )
    accept_eod_receipt(
        store,
        machine,
        gd_ref.digest,
        master=series_master,
        committed_at=COMMITTED + timedelta(minutes=1),
        master_reference="secmaster-v1",
    )
    extracted = bars_from_as_of(
        machine.as_of(COMMITTED + timedelta(minutes=1), mode="observed"),
        adjustment="unadjusted_requested",
    )
    assert len(extracted) == 1
    assert extracted[0].source == "globaldatafeeds"
    assert extracted[0].on == date(2026, 12, 4)

    with pytest.raises(AcceptanceError, match="SHA-256"):
        accept_eod_receipt(
            store,
            machine,
            "not-a-digest",
            master=series_master,
            committed_at=COMMITTED + timedelta(minutes=2),
            master_reference="secmaster-v1",
        )

    # Malformed bar-fact payload must raise AcceptanceError rather than raw JSON/key errors.
    bad_machine = TimeMachine()
    bad_machine.register(
        SourceVersion(
            source_id="bad-bar-fact",
            fact_id="eod:upstox:NSE:INE002A01018:2026-12-04:unknown",
            value=json.dumps({"format": "sanjaya-eod-bar-fact-v1", "isin": 123}),
            valid_from=date(2026, 12, 4),
            valid_to=date(2026, 12, 4),
            known_at=None,
            received_at=OBSERVED,
            quality="ambiguous",
            provenance="synthetic",
            content_digest="2" * 64,
        )
    )
    bad_ver = bad_machine.registered("bad-bar-fact")
    assert bad_ver is not None
    bad_machine.commit(
        Snapshot(
            sequence=1,
            committed_at=COMMITTED,
            manifest=SnapshotManifest(
                parser="p",
                taxonomy="t",
                schema_version="s",
                configuration="c",
                universe="u",
                calendar="cal",
                cost_schedule="cost",
                source_objects=("2" * 64,),
            ),
            accepted=(bad_ver,),
        )
    )
    with pytest.raises(AcceptanceError):
        bars_from_as_of(bad_machine.as_of(COMMITTED, mode="observed"))

    # NamePeriod mid-window gap and date.max valid_to must fail cleanly with AcceptanceError.
    gap_master = SecurityMaster(
        [
            Security(
                isin=ISIN,
                names=(
                    NamePeriod(
                        name="First Name",
                        valid_from=date(2026, 1, 1),
                        valid_to=date(2026, 12, 2),
                    ),
                    NamePeriod(
                        name="Second Name",
                        valid_from=date(2026, 12, 4),
                        valid_to=date.max,
                    ),
                ),
                symbols=(
                    SymbolPeriod(
                        symbol="GAPCO",
                        exchange="NSE",
                        series="EQ",
                        valid_from=date(2026, 1, 1),
                        valid_to=date.max,
                    ),
                ),
                events=(
                    LifecycleEvent(kind="listed", exchange="NSE", effective_on=date(2026, 1, 1)),
                ),
            )
        ]
    )
    with pytest.raises(AcceptanceError, match="name"):
        plan_queries(
            gap_master,
            isin=ISIN,
            exchange="NSE",
            start=date(2026, 12, 1),
            end=date(2026, 12, 5),
            master_reference="secmaster-v1",
        )
    naive_batch = EodBatch(
        provider="upstox",
        query=EodQuery(
            isin=ISIN,
            exchange="NSE",
            symbol="GAPCO",
            identity_reference="secmaster-v1",
            start=date(2026, 12, 1),
            end=date(2026, 12, 5),
        ),
        bars=(
            Bar(
                isin=ISIN,
                on=date(2026, 12, 1),
                open=Decimal("100"),
                high=Decimal("105"),
                low=Decimal("99"),
                close=Decimal("104"),
                volume=1000,
                source="upstox",
            ),
        ),
        observed_at=datetime(2026, 12, 10, 3),
        raw_sha256="a" * 64,
        adjustment="unknown",
        timestamp_convention="offset",
    )
    with pytest.raises(AcceptanceError, match="timezone"):
        verify_batch_identity(naive_batch, gap_master)
