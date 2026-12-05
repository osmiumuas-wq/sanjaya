"""Offline restore-drill verification, fault-matrix and RPO/RTO tests (T0.14)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from sanjaya.core.object_store import ObjectStore
from sanjaya.ingest.exchange.acceptance import accept_eod_receipt, export_time_machine
from sanjaya.ingest.exchange.eod import EodQuery
from sanjaya.ingest.exchange.receipts import archive
from sanjaya.restore import (
    DEFAULT_RPO_LIMIT_SECONDS,
    DEFAULT_RTO_LIMIT_SECONDS,
    ExpectedCommit,
    ManifestObject,
    RestoreManifest,
    RestoreReport,
    capture_restore_manifest,
    main,
    render_text,
    run_restore_drill,
    verify_restore,
)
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
AS_OF = date(2026, 12, 10)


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


def _calendar() -> TradingCalendar:
    return TradingCalendar()


def _seed_store_and_machine(tmp_path: Path) -> tuple[ObjectStore, TimeMachine]:
    source_root = tmp_path / "source-store"
    source_root.mkdir(parents=True, exist_ok=True)
    store = ObjectStore(source_root)
    master = _master()
    calendar = _calendar()
    machine = TimeMachine()

    q1 = EodQuery(
        exchange="NSE",
        isin=ISIN,
        symbol="SYNTH",
        start=date(2026, 12, 4),
        end=date(2026, 12, 4),
        identity_reference="sec-1",
    )
    obs1 = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    com1 = datetime(2026, 12, 5, 10, 1, tzinfo=UTC)
    raw1 = json.dumps(
        {
            "status": "success",
            "data": {"candles": [["2026-12-04T00:00:00+05:30", 100, 105, 99, 104, 1000, 0]]},
        }
    ).encode("utf-8")
    r1 = archive(
        store,
        raw1,
        provider="upstox",
        query=q1,
        observed_at=obs1,
        timestamp_convention="offset",
    )
    accept_eod_receipt(
        store,
        machine,
        r1.digest,
        master=master,
        calendar=calendar,
        committed_at=com1,
        master_reference="synthetic-master-v1",
    )

    q2 = EodQuery(
        exchange="NSE",
        isin=ISIN,
        symbol="SYNTH",
        start=date(2026, 12, 7),
        end=date(2026, 12, 7),
        identity_reference="sec-1",
    )
    obs2 = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
    com2 = datetime(2026, 12, 8, 10, 10, tzinfo=UTC)
    raw2 = json.dumps(
        {
            "status": "success",
            "data": {"candles": [["2026-12-07T00:00:00+05:30", 104, 108, 103, 107, 1200, 0]]},
        }
    ).encode("utf-8")
    r2 = archive(
        store,
        raw2,
        provider="upstox",
        query=q2,
        observed_at=obs2,
        timestamp_convention="offset",
    )
    accept_eod_receipt(
        store,
        machine,
        r2.digest,
        master=master,
        calendar=calendar,
        committed_at=com2,
        master_reference="synthetic-master-v1",
    )
    return store, machine


def _build_fixture(tmp_path: Path) -> tuple[ObjectStore, TimeMachine]:
    return _seed_store_and_machine(tmp_path)


def test_clean_restore_drill_passes_zero_loss_rpo_and_rto(tmp_path: Path) -> None:
    store, machine = _build_fixture(tmp_path)
    report = run_restore_drill(
        store,
        machine,
        tmp_path / "restored-store",
        as_of=AS_OF,
    )
    assert report.status == "passed"
    assert report.ledger_reconciled is True
    assert report.expected_snapshots == 2
    assert report.recovered_snapshots == 2
    assert report.target_commit == 2
    assert report.latest_recovered_commit == 2
    assert report.missing_commits == 0
    assert report.mismatched_commits == 0
    assert report.replayed_facts == 2
    assert report.expected_facts == 2
    # Each batch stores raw payload, receipt JSON and canonical bar-fact JSON.
    assert report.expected_objects == 6
    assert report.verified_objects == 6
    assert report.missing_objects == 0
    assert report.corrupt_objects == 0
    assert report.rpo_loss_seconds == Decimal("0")
    assert report.rpo_within_limit is True
    assert report.rto_within_limit is True
    assert report.issues == ()
    assert "restore status=passed" in render_text(report)


def test_rto_boundary_passes_at_limit_and_fails_beyond(tmp_path: Path) -> None:
    store, machine = _build_fixture(tmp_path)
    manifest, index_payload = capture_restore_manifest(store, machine, as_of=AS_OF)
    started = datetime(2026, 12, 10, 12, 0, 0, tzinfo=UTC)

    exact = verify_restore(
        store,
        index_payload,
        manifest,
        restore_started_at=started,
        restore_completed_at=started + timedelta(seconds=DEFAULT_RTO_LIMIT_SECONDS),
    )
    assert exact.rto_elapsed_seconds == Decimal("3600")
    assert exact.rto_within_limit is True
    assert exact.status == "passed"

    over = verify_restore(
        store,
        index_payload,
        manifest,
        restore_started_at=started,
        restore_completed_at=started + timedelta(seconds=DEFAULT_RTO_LIMIT_SECONDS + 1),
    )
    assert over.rto_elapsed_seconds == Decimal("3601")
    assert over.rto_within_limit is False
    assert over.status == "failed"
    assert any(issue.code == "rto-exceeded" for issue in over.issues)


def test_tail_commit_loss_measures_rpo_and_fails_closed(tmp_path: Path) -> None:
    store, machine = _build_fixture(tmp_path)
    manifest_full, _ = capture_restore_manifest(store, machine, as_of=AS_OF)

    # Simulate pre-failure state having only commit 1 synced 900s vs 901s before commit 2.
    truncated_machine = TimeMachine()
    for version in machine.snapshots[0].accepted:
        truncated_machine.register(version)
    truncated_machine.commit(machine.snapshots[0])
    truncated_index = export_time_machine(truncated_machine)

    started = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    completed = started + timedelta(seconds=5)

    # Full manifest commit 2 is 2026-12-08T10:10Z vs commit 1 2026-12-05T10:01Z (> 900s).
    over_rpo = verify_restore(
        store,
        truncated_index,
        manifest_full,
        restore_started_at=started,
        restore_completed_at=completed,
    )
    assert over_rpo.latest_recovered_commit == 1
    assert over_rpo.target_commit == 2
    assert over_rpo.missing_commits == 1
    assert over_rpo.rpo_within_limit is False
    assert over_rpo.ledger_reconciled is False
    assert over_rpo.status == "failed"
    assert {issue.code for issue in over_rpo.issues} == {"missing-commit", "rpo-exceeded"}

    # With a 900s gap between commit 1 and a commit 2 timestamp, RPO flag is True,
    # while missing_commits still fails closed because committed history was lost.
    c1 = manifest_full.commits[0]
    c2_close = ExpectedCommit(
        sequence=2,
        snapshot_digest=manifest_full.commits[1].snapshot_digest,
        committed_at=c1.committed_at + timedelta(seconds=DEFAULT_RPO_LIMIT_SECONDS),
    )
    close_manifest = RestoreManifest(
        as_of=AS_OF,
        commits=(c1, c2_close),
        objects=manifest_full.objects,
        expected_facts=manifest_full.expected_facts,
    )
    within_rpo_loss = verify_restore(
        store,
        truncated_index,
        close_manifest,
        restore_started_at=started,
        restore_completed_at=completed,
    )
    assert within_rpo_loss.rpo_loss_seconds == Decimal("900")
    assert within_rpo_loss.rpo_within_limit is True
    assert within_rpo_loss.missing_commits == 1
    assert within_rpo_loss.ledger_reconciled is False
    assert within_rpo_loss.status == "failed"


def test_missing_object_fails_completeness_and_replay(tmp_path: Path) -> None:
    store, machine = _build_fixture(tmp_path)
    manifest, index_payload = capture_restore_manifest(store, machine, as_of=AS_OF)
    restored_root = tmp_path / "restored-missing"
    restored_root.mkdir()
    restored_store = ObjectStore(restored_root)
    for entry in manifest.objects[1:]:
        restored_store.put([store.get(entry.digest)])

    started = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    report = verify_restore(
        restored_store,
        index_payload,
        manifest,
        restore_started_at=started,
        restore_completed_at=started + timedelta(seconds=1),
    )
    assert report.status == "failed"
    assert report.verified_objects == 5
    assert report.missing_objects == 1
    assert report.corrupt_objects == 0
    assert report.ledger_reconciled is False
    assert {"missing-object", "replay-failed", "missing-commit"} <= {
        issue.code for issue in report.issues
    }


def test_corrupt_object_fails_checksum_and_replay(tmp_path: Path) -> None:
    store, machine = _build_fixture(tmp_path)
    run_restore_drill(store, machine, tmp_path / "restored-corrupt", as_of=AS_OF)
    manifest, index_payload = capture_restore_manifest(store, machine, as_of=AS_OF)

    corrupt_root = tmp_path / "restored-corrupt"
    target_digest = manifest.objects[0].digest
    target_path = corrupt_root / "sha256" / target_digest[:2] / target_digest
    target_path.write_bytes(b"tampered")

    started = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    report = verify_restore(
        ObjectStore(corrupt_root),
        index_payload,
        manifest,
        restore_started_at=started,
        restore_completed_at=started + timedelta(seconds=1),
    )
    assert report.status == "failed"
    assert report.corrupt_objects == 1
    assert report.missing_objects == 0
    assert report.ledger_reconciled is False
    assert {"corrupt-object", "replay-failed"} <= {issue.code for issue in report.issues}


def test_wal_gap_and_snapshot_mismatch_are_reported(tmp_path: Path) -> None:
    store, machine = _build_fixture(tmp_path)
    manifest, index_payload = capture_restore_manifest(store, machine, as_of=AS_OF)
    # Build a manifest expecting an extra intermediate sequence before seq 2 (WAL gap).
    fake_digest = "a" * 64
    gapped_manifest = RestoreManifest(
        as_of=AS_OF,
        commits=(
            manifest.commits[0],
            ExpectedCommit(
                sequence=2,
                snapshot_digest=fake_digest,
                committed_at=manifest.commits[0].committed_at + timedelta(minutes=1),
            ),
            ExpectedCommit(
                sequence=3,
                snapshot_digest=manifest.commits[1].snapshot_digest,
                committed_at=manifest.commits[1].committed_at,
            ),
        ),
        objects=manifest.objects,
        expected_facts=manifest.expected_facts,
    )
    started = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    report = verify_restore(
        store,
        index_payload,
        gapped_manifest,
        restore_started_at=started,
        restore_completed_at=started + timedelta(seconds=1),
    )
    assert report.status == "failed"
    assert report.mismatched_commits == 1
    assert report.missing_commits == 1
    assert any(issue.code == "snapshot-mismatch" for issue in report.issues)


def test_empty_restore_is_explicitly_empty(tmp_path: Path) -> None:
    root = tmp_path / "empty-store"
    root.mkdir()
    store = ObjectStore(root)
    machine = TimeMachine()
    manifest, index_payload = capture_restore_manifest(store, machine, as_of=AS_OF)
    started = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    report = verify_restore(
        store,
        index_payload,
        manifest,
        restore_started_at=started,
        restore_completed_at=started + timedelta(seconds=1),
    )
    assert report.status == "empty"
    assert report.rpo_within_limit is True
    assert report.rto_within_limit is True
    assert report.ledger_reconciled is True


def test_restore_report_refuses_inconsistent_fields() -> None:
    ts = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    with pytest.raises(ValidationError, match="object counts"):
        RestoreReport(
            as_of=AS_OF,
            rpo_limit_seconds=900,
            rto_limit_seconds=3600,
            target_commit=1,
            target_committed_at=ts,
            latest_recovered_commit=1,
            latest_recovered_at=ts,
            rpo_loss_seconds=Decimal("0"),
            rpo_within_limit=True,
            restore_started_at=ts,
            restore_completed_at=ts,
            rto_elapsed_seconds=Decimal("0"),
            rto_within_limit=True,
            expected_snapshots=1,
            recovered_snapshots=1,
            missing_commits=0,
            mismatched_commits=0,
            expected_facts=1,
            replayed_facts=1,
            expected_objects=3,
            verified_objects=2,
            missing_objects=0,
            corrupt_objects=0,
            ledger_reconciled=True,
            status="passed",
        )

    with pytest.raises(ValueError, match="unique digests"):
        RestoreManifest(
            as_of=AS_OF,
            commits=(),
            objects=(
                ManifestObject(digest="0" * 64, byte_size=1),
                ManifestObject(digest="0" * 64, byte_size=1),
            ),
        )


def test_cli_json_and_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    store, machine = _build_fixture(tmp_path)
    manifest, index_payload = capture_restore_manifest(store, machine, as_of=AS_OF)
    manifest_path = tmp_path / "manifest.json"
    index_path = tmp_path / "index.json"
    manifest_path.write_text(manifest.model_dump_json(), encoding="utf-8")
    index_path.write_bytes(index_payload)

    code = main(
        [
            "--store-root",
            str(store.root),
            "--index",
            str(index_path),
            "--manifest",
            str(manifest_path),
            "--started-at",
            "2026-12-10T12:00:00+00:00",
            "--completed-at",
            "2026-12-10T12:00:05+00:00",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "passed"
    assert payload["verified_objects"] == 6

    bad_code = main(
        [
            "--store-root",
            str(store.root),
            "--index",
            str(index_path),
            "--manifest",
            str(manifest_path),
            "--started-at",
            "2026-12-10T12:00:00+00:00",
            "--completed-at",
            "2026-12-10T13:05:00+00:00",
        ]
    )
    assert bad_code == 1
    assert "restore status=failed" in capsys.readouterr().out

    missing_code = main(
        [
            "--store-root",
            str(store.root),
            "--index",
            str(index_path),
            "--manifest",
            str(tmp_path / "missing.json"),
            "--started-at",
            "2026-12-10T12:00:00+00:00",
            "--completed-at",
            "2026-12-10T12:00:05+00:00",
        ]
    )
    assert missing_code == 2


def test_size_mismatch_and_inverted_commit_time_fail_closed(tmp_path: Path) -> None:
    store, machine = _build_fixture(tmp_path)
    manifest, index_payload = capture_restore_manifest(store, machine, as_of=AS_OF)

    # Corrupt byte_size expectation in manifest and backdate target_committed_at before latest.
    first_obj = manifest.objects[0]
    bad_objects = (
        ManifestObject(digest=first_obj.digest, byte_size=first_obj.byte_size + 1),
        *manifest.objects[1:],
    )
    inverted_commits = (
        manifest.commits[0],
        ExpectedCommit(
            sequence=2,
            snapshot_digest=manifest.commits[1].snapshot_digest,
            committed_at=manifest.commits[1].committed_at - timedelta(minutes=1),
        ),
    )
    broken = RestoreManifest(
        as_of=AS_OF,
        commits=inverted_commits,
        objects=bad_objects,
        expected_facts=manifest.expected_facts,
    )
    started = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    report = verify_restore(
        store,
        index_payload,
        broken,
        restore_started_at=started,
        restore_completed_at=started + timedelta(seconds=1),
    )
    assert report.status == "failed"
    assert report.corrupt_objects == 1
    assert report.rpo_loss_seconds is None
    assert report.rpo_within_limit is False
    assert {"corrupt-object", "inverted-commit-time", "snapshot-mismatch"} <= {
        issue.code for issue in report.issues
    }


def test_hardened_restore_catches_forged_boundary_wal_gap_extra_objects_and_isolation(
    tmp_path: Path,
) -> None:
    store, machine = _build_fixture(tmp_path)
    manifest, index_payload = capture_restore_manifest(store, machine, as_of=AS_OF)

    # Live-store isolation and non-empty directory refusal.
    with pytest.raises(ValueError, match="isolated"):
        run_restore_drill(store, machine, store.root, as_of=AS_OF)
    nonempty = tmp_path / "nonempty"
    nonempty.mkdir()
    (nonempty / "marker.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="empty directory"):
        run_restore_drill(store, machine, nonempty, as_of=AS_OF)

    # Uncommitted objects with 0 snapshots emit an explicit error issue (never issues=()).
    orphan_manifest = RestoreManifest(
        as_of=AS_OF,
        commits=(),
        objects=(manifest.objects[0],),
        expected_facts=0,
    )
    started = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    orphan_report = verify_restore(
        store,
        export_time_machine(TimeMachine()),
        orphan_manifest,
        restore_started_at=started,
        restore_completed_at=started + timedelta(seconds=1),
    )
    assert orphan_report.status == "failed"
    assert orphan_report.ledger_reconciled is False
    assert any(issue.code == "uncommitted-objects" for issue in orphan_report.issues)

    # WAL gap [seq=1, seq=3] emits explicit wal-gap while preserving consistent prefix seq=1.
    index_doc = json.loads(index_payload)
    index_doc["snapshots"][1]["sequence"] = 3
    gapped_index = json.dumps(index_doc).encode("utf-8")
    gapped_report = verify_restore(
        store,
        gapped_index,
        manifest,
        restore_started_at=started,
        restore_completed_at=started + timedelta(seconds=1),
    )
    assert gapped_report.status == "failed"
    assert gapped_report.latest_recovered_commit == 1
    assert any(issue.code == "wal-gap" for issue in gapped_report.issues)

    # Extra unmanifested object in restored store is flagged cleanly.
    store.put([b"unexpected extra payload"])
    extra_report = verify_restore(
        store,
        index_payload,
        manifest,
        restore_started_at=started,
        restore_completed_at=started + timedelta(seconds=1),
    )
    assert extra_report.extra_objects == 1
    assert any(issue.code == "extra-object" for issue in extra_report.issues)

    # Forged RestoreReport with target_commit != latest_recovered_commit cannot pass validation.
    ts = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    with pytest.raises(ValidationError, match="status must be failed"):
        RestoreReport(
            as_of=AS_OF,
            rpo_limit_seconds=900,
            rto_limit_seconds=3600,
            target_commit=5,
            target_committed_at=ts,
            latest_recovered_commit=1,
            latest_recovered_at=ts,
            rpo_loss_seconds=Decimal("0"),
            rpo_within_limit=True,
            restore_started_at=ts,
            restore_completed_at=ts,
            rto_elapsed_seconds=Decimal("0"),
            rto_within_limit=True,
            expected_snapshots=1,
            recovered_snapshots=1,
            missing_commits=0,
            mismatched_commits=0,
            expected_facts=1,
            replayed_facts=1,
            expected_objects=1,
            verified_objects=1,
            missing_objects=0,
            corrupt_objects=0,
            ledger_reconciled=True,
            status="passed",
        )

    # Deeply nested manifest JSON returns exit code 2 instead of RecursionError.
    deep_manifest = tmp_path / "deep.json"
    deep_manifest.write_text("[" * 4000 + "]" * 4000, encoding="utf-8")
    idx_file = tmp_path / "idx.json"
    idx_file.write_bytes(index_payload)
    assert (
        main(
            [
                "--store-root",
                str(store.root),
                "--index",
                str(idx_file),
                "--manifest",
                str(deep_manifest),
                "--started-at",
                "2026-12-10T12:00:00+00:00",
                "--completed-at",
                "2026-12-10T12:00:05+00:00",
            ]
        )
        == 2
    )
