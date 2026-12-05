"""RED tests for the bitemporal source history (T0.11)."""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from sanjaya.time_machine import (
    HistoryError,
    Snapshot,
    SnapshotError,
    SnapshotManifest,
    SourceVersion,
    TimeMachine,
)

TZ = timezone(timedelta(hours=5, minutes=30))


def moment(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 5, hour, minute, tzinfo=TZ)


def digest_of(source_id: str) -> str:
    return hashlib.sha256(source_id.encode()).hexdigest()


def version(
    source_id: str,
    value: str,
    known: datetime | None,
    received: datetime,
    *,
    revision_of: str | None = None,
    quality: str = "exact",
    fact_id: str = "revenue-q2",
) -> SourceVersion:
    return SourceVersion(
        source_id=source_id,
        fact_id=fact_id,
        value=value,
        valid_from=date(2026, 7, 1),
        valid_to=date(2026, 9, 30),
        known_at=known,
        received_at=received,
        quality=quality,  # type: ignore[arg-type]
        revision_of=revision_of,
        provenance="synthetic filing",
        content_digest=digest_of(source_id),
    )


def manifest(*versions: SourceVersion) -> SnapshotManifest:
    return SnapshotManifest(
        parser="xbrl-1",
        taxonomy="in-2026",
        schema_version="1",
        configuration="cfg-1",
        universe="nifty-50",
        calendar="nse-2026",
        cost_schedule="costs-2026-12",
        source_objects=tuple(sorted(item.content_digest for item in versions)),
    )


def snapshot(sequence: int, committed_at: datetime, *accepted: SourceVersion) -> Snapshot:
    return Snapshot(
        sequence=sequence,
        committed_at=committed_at,
        manifest=manifest(*accepted),
        accepted=accepted,
    )


@pytest.fixture
def filings() -> TimeMachine:
    machine = TimeMachine()
    original = version("original", "1240", moment(10), moment(10, 12))
    correction = version("correction", "1228", moment(11), moment(11, 20), revision_of="original")
    machine.register(original)
    machine.register(correction)
    machine.commit(snapshot(1, moment(10, 12), original))
    machine.commit(snapshot(2, moment(11, 20), correction))
    return machine


def test_public_and_observed_history_disagree_on_the_fixture(filings: TimeMachine) -> None:
    public_early = filings.as_of(moment(10, 5), "public")
    observed_early = filings.as_of(moment(10, 5), "observed")
    assert [item.value for item in public_early.facts] == ["1240"]
    assert public_early.snapshot_id is None
    assert public_early.local_snapshot_id is None
    assert observed_early.facts == ()
    assert observed_early.snapshot_id is None
    assert observed_early.local_snapshot_id is None

    public_middle = filings.as_of(moment(11, 5), "public")
    observed_middle = filings.as_of(moment(11, 5), "observed")
    assert [item.value for item in public_middle.facts] == ["1228"]
    assert [item.value for item in observed_middle.facts] == ["1240"]
    assert observed_middle.snapshot_id == filings.snapshots[0].digest()
    assert observed_middle.local_snapshot_id == filings.snapshots[0].digest()
    assert public_middle.local_snapshot_id == filings.snapshots[0].digest()

    public_late = filings.as_of(moment(11, 20), "public")
    observed_late = filings.as_of(moment(11, 20), "observed")
    assert [item.value for item in public_late.facts] == ["1228"]
    assert [item.value for item in observed_late.facts] == ["1228"]
    assert observed_late.snapshot_id == filings.snapshots[1].digest()
    assert observed_late.local_snapshot_id == filings.snapshots[1].digest()


def test_replaying_an_observed_decision_after_a_correction_is_stable(
    filings: TimeMachine,
) -> None:
    decision = filings.as_of(moment(11, 5), "observed")
    replay = filings.as_of(moment(11, 5), "observed")
    assert replay == decision
    assert [item.source_id for item in replay.facts] == ["original"]


def test_a_query_records_its_mode_and_local_snapshot(filings: TimeMachine) -> None:
    result = filings.as_of(moment(11, 5), "observed")
    assert result.mode == "observed"
    assert result.at == moment(11, 5).astimezone(UTC)
    with pytest.raises(ValidationError, match="public"):
        result.__class__(
            mode="public",
            at=result.at,
            snapshot_id="a" * 64,
            local_snapshot_id=result.local_snapshot_id,
            facts=result.facts,
            quarantined=result.quarantined,
        )


def test_public_history_sees_a_filing_the_observed_mode_has_not_accepted() -> None:
    machine = TimeMachine()
    original = version("original", "1240", moment(10), moment(10, 12))
    correction = version("correction", "1228", moment(11), moment(11, 15), revision_of="original")
    machine.register(original)
    machine.register(correction)
    machine.commit(snapshot(1, moment(10, 12), original))
    assert [item.value for item in machine.as_of(moment(11, 5), "public").facts] == ["1228"]
    assert [item.value for item in machine.as_of(moment(11, 5), "observed").facts] == ["1240"]


def test_equal_time_revisions_follow_the_explicit_relationship() -> None:
    machine = TimeMachine()
    first = version("first", "1240", moment(10), moment(10, 1))
    second = version("second", "1228", moment(10), moment(10, 2), revision_of="first")
    machine.register(first)
    machine.register(second)
    machine.commit(snapshot(1, moment(10, 1), first))
    machine.commit(snapshot(2, moment(10, 2), second))
    assert [item.source_id for item in machine.as_of(moment(10), "public").facts] == ["second"]


def test_independent_equal_time_conflicts_are_quarantined() -> None:
    machine = TimeMachine()
    first = version("first", "1240", moment(10), moment(10, 1))
    second = version("second", "1228", moment(10), moment(10, 2))
    machine.register(first)
    machine.register(second)
    machine.commit(snapshot(1, moment(10, 2), first, second))
    result = machine.as_of(moment(10), "public")
    assert result.facts == ()
    assert result.quarantined == ("revenue-q2",)


def test_an_ambiguous_dissemination_time_is_ineligible() -> None:
    machine = TimeMachine()
    unclear = version("unclear", "1240", None, moment(10, 5), quality="ambiguous")
    machine.register(unclear)
    result = machine.as_of(moment(23), "public")
    assert result.facts == ()
    assert result.quarantined == ()


def test_a_conservative_bound_is_eligible_at_its_bound() -> None:
    machine = TimeMachine()
    bounded = version("bounded", "1240", moment(10), moment(10, 5), quality="bounded")
    machine.register(bounded)
    assert machine.as_of(moment(10), "public").facts[0].value == "1240"


def test_naive_timestamps_are_refused() -> None:
    with pytest.raises(ValidationError, match="timezone"):
        version("naive", "1240", datetime(2026, 12, 5, 10), moment(10, 5))


def test_receipt_cannot_precede_dissemination() -> None:
    with pytest.raises(ValidationError, match="receipt"):
        version("early", "1240", moment(10), moment(9, 59))


def test_the_manifest_digest_is_stable_and_sensitive_to_every_pin() -> None:
    first = version("first", "1240", moment(10), moment(10, 1))
    one = manifest(first)
    two = manifest(first)
    assert one.digest() == two.digest()
    changed = one.model_copy(update={"parser": "xbrl-2"})
    assert changed.digest() != one.digest()


def test_a_snapshot_cannot_accept_unpinned_content() -> None:
    first = version("first", "1240", moment(10), moment(10, 1))
    with pytest.raises(ValidationError, match="pinned"):
        Snapshot(
            sequence=1,
            committed_at=moment(10, 2),
            manifest=manifest(),
            accepted=(first,),
        )


def test_snapshots_must_be_sequential_and_accept_content_once() -> None:
    machine = TimeMachine()
    first = version("first", "1240", moment(10), moment(10, 1))
    machine.register(first)
    assert machine.registered("first") == first
    assert machine.registered("missing") is None
    machine.commit(snapshot(1, moment(10, 2), first))
    with pytest.raises(SnapshotError, match="sequence"):
        machine.commit(snapshot(3, moment(10, 3), first))
    with pytest.raises(SnapshotError, match="accepted"):
        machine.commit(snapshot(2, moment(10, 3), first))
    assert machine.acceptance("first").sequence == 1
    assert machine.registered("first") == first
    with pytest.raises(HistoryError, match="accepted"):
        machine.acceptance("missing")


def test_a_supersession_chain_hides_only_what_is_visible() -> None:
    machine = TimeMachine()
    first = version("first", "1240", moment(10), moment(10, 1))
    second = version("second", "1230", moment(11), moment(11, 1), revision_of="first")
    third = version("third", "1228", moment(12), moment(12, 1), revision_of="second")
    for item in (first, second, third):
        machine.register(item)
    machine.commit(snapshot(1, moment(10, 1), first))
    machine.commit(snapshot(2, moment(11, 1), second))
    assert [item.source_id for item in machine.as_of(moment(11, 30), "observed").facts] == [
        "second"
    ]
    assert [item.source_id for item in machine.as_of(moment(12, 30), "public").facts] == ["third"]
    machine.commit(snapshot(3, moment(12, 1), third))
    assert [item.source_id for item in machine.as_of(moment(12, 30), "observed").facts] == ["third"]


def test_a_backfill_is_visible_publicly_before_it_is_accepted_locally() -> None:
    machine = TimeMachine()
    late = version("late", "late", moment(10), moment(10, 30))
    backfill = version("backfill", "old", moment(9), moment(13), fact_id="other")
    machine.register(late)
    machine.register(backfill)
    machine.commit(snapshot(1, moment(10, 30), late))
    public = machine.as_of(moment(11), "public")
    observed = machine.as_of(moment(11), "observed")
    assert {item.source_id for item in public.facts} == {"late", "backfill"}
    assert {item.source_id for item in observed.facts} == {"late"}
    machine.commit(snapshot(2, moment(13), backfill))
    assert {item.source_id for item in machine.as_of(moment(13), "observed").facts} == {
        "late",
        "backfill",
    }


def test_a_revision_must_name_the_same_fact() -> None:
    machine = TimeMachine()
    first = version("first", "1240", moment(10), moment(10, 1))
    machine.register(first)
    with pytest.raises(ValueError, match="same fact"):
        machine.register(
            version(
                "second",
                "1228",
                moment(11),
                moment(11, 1),
                revision_of="first",
                fact_id="other",
            )
        )


def test_a_revision_cycle_is_refused() -> None:
    machine = TimeMachine()
    first = version("first", "1240", moment(10), moment(10, 1), revision_of="second")
    second = version("second", "1228", moment(10), moment(10, 2), revision_of="first")
    machine.register(first)
    with pytest.raises(ValueError, match="cycle"):
        machine.register(second)


def test_a_snapshot_cannot_accept_content_it_did_not_receive() -> None:
    first = version("first", "1240", moment(10), moment(10, 5))
    with pytest.raises(ValidationError, match="received later"):
        snapshot(1, moment(10, 4), first)


def test_a_visible_revision_hides_an_older_ancestor_when_the_middle_is_unaccepted() -> None:
    machine = TimeMachine()
    first = version("first", "1240", moment(10), moment(10, 1))
    middle = version("middle", "1230", moment(11), moment(11, 1), revision_of="first")
    last = version("last", "1228", moment(12), moment(12, 1), revision_of="middle")
    for item in (first, middle, last):
        machine.register(item)
    machine.commit(snapshot(1, moment(10, 1), first))
    machine.commit(snapshot(2, moment(12, 1), last))
    assert [item.source_id for item in machine.as_of(moment(10, 30), "observed").facts] == ["first"]
    assert [item.source_id for item in machine.as_of(moment(12, 30), "observed").facts] == ["last"]
