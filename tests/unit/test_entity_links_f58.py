"""Synthetic F58 acceptance fixtures."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, cast

import pytest

from sanjaya.ledger.propagation import (
    EvidencePropagationGraph,
    MissingDependencyError,
    StaleGenerationError,
)
from sanjaya.secmaster.entity_links import (
    EntityLink,
    EntityRef,
    IdentifierComparison,
    IdentityLabel,
    IdentityLinks,
    LinkEvidence,
    LinkReview,
    correct_identity,
    publish_identity,
    read_identity,
    score_identity,
)

T0 = datetime(2026, 12, 6, 8, tzinfo=UTC)
FIRST = date(2016, 1, 1)
CHANGE = date(2020, 1, 1)
CUT = date(2026, 12, 4)
PERSON = EntityRef(kind="person", identifier="source-1:two-similar-names")
ISSUER = EntityRef(kind="legal_entity", identifier="company-a")
SECOND = EntityRef(kind="legal_entity", identifier="company-b")
SECURITY = EntityRef(kind="security", identifier="NSE:recycled-example")
IDS = IdentifierComparison(namespace="synthetic-din", subject_value="DIN-1", target_value="DIN-2")


def link(
    key: str,
    *,
    evidence_kind: str = "direct_assertion",
    reviewed: bool = True,
    **overrides: object,
) -> EntityLink:
    evidence = LinkEvidence.model_validate(
        {
            "source_ref": key,
            "kind": evidence_kind,
            "observed_at": T0,
            "identifiers": IDS if evidence_kind == "identifier_conflict" else None,
        }
    )
    return EntityLink.model_validate(
        {
            "link_id": key,
            "subject": SECURITY,
            "target": ISSUER,
            "relation": "issued_by",
            "valid_from": FIRST,
            "evidence": (evidence,),
            "review": LinkReview(
                verdict="confirmed",
                reviewer_ref="synthetic-reviewer",
                evidence_refs=(key,),
                reviewed_at=T0,
            )
            if reviewed
            else None,
            **overrides,
        }
    )


def test_high_score_and_matching_names_leave_both_director_links_unconfirmed() -> None:
    a = link(
        "name-a",
        evidence_kind="name_similarity",
        reviewed=False,
        subject=PERSON,
        relation="director_of",
        probability=Decimal("0.99"),
        calibration_ref="synthetic-v1",
    )
    b = link(
        "conflict-b",
        evidence_kind="identifier_conflict",
        reviewed=False,
        subject=PERSON,
        target=SECOND,
        relation="director_of",
    )
    choices = IdentityLinks(resolver_version="offline-v1", links=(a, b)).candidates(
        PERSON, "director_of", on=CUT
    )
    assert {choice.link_id: choice.status for choice in choices} == {
        "name-a": "proposed",
        "conflict-b": "needs_review",
    }
    with pytest.raises(ValueError, match="direct evidence"):
        link("names-only", evidence_kind="name_similarity", subject=PERSON, relation="director_of")
    conflict = LinkEvidence(
        source_ref="conflicting-din", kind="identifier_conflict", observed_at=T0, identifiers=IDS
    )
    with pytest.raises(ValueError, match="identifier conflict"):
        link(
            "direct",
            evidence=(
                a.evidence[0],
                conflict,
                LinkEvidence(
                    source_ref="direct",
                    kind="direct_assertion",
                    observed_at=T0,
                ),
            ),
            subject=PERSON,
            relation="director_of",
        )


def test_dated_links_keep_recycled_symbols_and_corporate_succession_separate() -> None:
    former = link("old-issuer", valid_to=date(2019, 12, 31))
    later = link("new-issuer", target=SECOND, valid_from=CHANGE)
    renamed = link(
        "renamed-company",
        subject=EntityRef(kind="legal_entity", identifier="old-name"),
        relation="canonical_identity",
    )
    merged = link("merger", relation="successor_of", subject=SECOND, valid_from=CHANGE)
    spun_off = link(
        "demerger",
        relation="demerged_from",
        subject=EntityRef(kind="legal_entity", identifier="company-c"),
        valid_from=CHANGE,
    )
    links = IdentityLinks(
        resolver_version="offline-v1", links=(later, former, renamed, merged, spun_off)
    )
    assert links.candidates(SECURITY, "issued_by", on=FIRST) == (former,)
    assert links.candidates(SECURITY, "issued_by", on=CHANGE) == (later,)
    assert links.candidates(renamed.subject, "canonical_identity", on=CUT) == (renamed,)
    assert links.candidates(SECOND, "canonical_identity", on=CUT) == ()
    assert links.candidates(spun_off.subject, "demerged_from", on=CUT) == (spun_off,)
    with pytest.raises(ValueError, match="conflicting confirmed"):
        IdentityLinks(resolver_version="v1", links=(later, link("overlap")))
    with pytest.raises(ValueError, match="canonical identity target must be terminal"):
        IdentityLinks(
            resolver_version="v1",
            links=(
                renamed,
                link(
                    "cycle",
                    subject=renamed.target,
                    target=renamed.subject,
                    relation="canonical_identity",
                ),
            ),
        )


def test_ownership_uses_dated_legal_entities_and_group_records() -> None:
    group = EntityRef(kind="business_group", identifier="synthetic-group")
    owner_link = link(
        "group-shareholding",
        relation="owns",
        subject=group,
        target=ISSUER,
        valid_from=CHANGE,
        valid_to=CUT,
    )
    record = IdentityLinks(resolver_version="v1", links=(owner_link,))
    assert record.candidates(group, "owns", on=FIRST) == ()
    assert record.candidates(group, "owns", on=CUT) == (owner_link,)
    assert record.candidates(group, "owns", on=CUT + timedelta(days=1)) == ()
    with pytest.raises(ValueError, match="ownership"):
        link(
            "invalid-owner",
            relation="owns",
            subject=EntityRef(kind="plant", identifier="fixture-plant"),
            target=PERSON,
        )


def test_correction_keeps_old_generation_and_blocks_dependent_graph_results() -> None:
    graph = EvidencePropagationGraph(created_at=T0)
    initial = IdentityLinks(resolver_version="v1", links=(link("original"),))
    artifact = publish_identity(graph, "identity:fixture", initial, committed_at=T0)
    graph.register_artifact(
        artifact_id="graph-result",
        kind="claim",
        value="synthetic graph",
        derived_from=(artifact.artifact_id,),
        committed_at=T0,
    )
    updated = IdentityLinks(resolver_version="v2", links=(link("correction", target=SECOND),))
    later = T0 + timedelta(minutes=5)
    report = correct_identity(
        graph,
        artifact.artifact_id,
        updated,
        expected_digest=artifact.value_sha256,
        expected_generation=artifact.generation,
        correction_id="split-reviewed-link",
        reason="A similar name belonged to a different issuer",
        committed_at=later,
    )
    assert report.affected_artifacts == ("graph-result",)
    with pytest.raises(StaleGenerationError):
        graph.get_current("graph-result")
    assert read_identity(graph.replay_generation(1), artifact.artifact_id) == initial
    assert read_identity(graph.replay_generation(2), artifact.artifact_id) == updated
    assert graph.correction_history[0].correction_id == "split-reviewed-link"
    with pytest.raises(TypeError):
        cast(Any, graph.replay_generation(1).nodes)[artifact.artifact_id] = graph.get_current(
            artifact.artifact_id
        )
    current = graph.get_current(artifact.artifact_id)
    correct_identity(
        graph,
        artifact.artifact_id,
        initial,
        expected_digest=current.value_sha256,
        expected_generation=current.generation,
        correction_id="restore-example",
        reason="synthetic restoration",
        committed_at=later,
    )
    assert graph.get_current(artifact.artifact_id).value_sha256 == artifact.value_sha256
    with pytest.raises(StaleGenerationError):
        correct_identity(
            graph,
            artifact.artifact_id,
            initial,
            expected_digest=artifact.value_sha256,
            expected_generation=artifact.generation,
            correction_id="stale-attempt",
            reason="stale write",
            committed_at=later,
        )


def test_future_evidence_and_future_review_cannot_enter_earlier_generation() -> None:
    graph = EvidencePropagationGraph(created_at=T0)
    evidence = LinkEvidence(
        source_ref="e1", kind="direct_assertion", observed_at=T0 + timedelta(minutes=1)
    )
    with pytest.raises(ValueError, match="evidence must precede review"):
        link("e1", evidence=(evidence,))
    future = IdentityLinks(
        resolver_version="v1", links=(link("e1", evidence=(evidence,), reviewed=False),)
    )
    with pytest.raises(ValueError, match="future"):
        publish_identity(graph, "identity:fixture", future, committed_at=T0)
    with pytest.raises(ValueError, match="calibration"):
        link("unlabelled-score", reviewed=False, probability=Decimal("0.99"))


def test_labelled_evaluation_counts_false_merges_and_misses_separately() -> None:
    other_security = EntityRef(kind="security", identifier="BSE:subject-two")
    links = IdentityLinks(
        resolver_version="v1",
        links=(
            link("false-assignment"),
            link("pending-correct", subject=other_security, reviewed=False),
        ),
    )
    labels = (
        IdentityLabel(subject=SECURITY, target=ISSUER, relation="issued_by", on=CUT, matches=False),
        IdentityLabel(
            subject=other_security, target=ISSUER, relation="issued_by", on=CUT, matches=True
        ),
    )
    score = score_identity(links, labels)
    assert score.false_merges == 1
    assert score.missed_matches == 1
    assert (score.positive_labels, score.negative_labels) == (1, 1)
    with pytest.raises(ValueError, match="duplicate"):
        score_identity(links, (labels[0], labels[0]))


def test_publication_revalidates_unchecked_pydantic_copies() -> None:
    graph = EvidencePropagationGraph(created_at=T0)
    proposed = link("similar-name", evidence_kind="name_similarity", reviewed=False)
    unchecked = proposed.model_copy(
        update={
            "review": LinkReview(
                verdict="confirmed",
                reviewer_ref="synthetic-reviewer",
                evidence_refs=("similar-name",),
                reviewed_at=T0,
            )
        }
    )
    draft = IdentityLinks(resolver_version="v1", links=(proposed,)).model_copy(
        update={"links": (unchecked,)}
    )
    with pytest.raises(ValueError, match="direct evidence"):
        publish_identity(graph, "identity:fixture", draft, committed_at=T0)
    with pytest.raises(ValueError, match="direct evidence"):
        score_identity(
            draft,
            (
                IdentityLabel(
                    subject=SECURITY, target=ISSUER, relation="issued_by", on=CUT, matches=True
                ),
            ),
        )
    assert not graph.replay_generation(1).nodes


def test_held_snapshot_excludes_later_registrations_in_same_generation() -> None:
    graph = EvidencePropagationGraph(created_at=T0)
    before = graph.replay_generation(1)
    record = IdentityLinks(resolver_version="v1", links=(link("after"),))
    publish_identity(graph, "identity:later", record, committed_at=T0)
    with pytest.raises(MissingDependencyError):
        read_identity(before, "identity:later")
    assert read_identity(graph.replay_generation(1), "identity:later") == record


def test_read_rejects_untyped_claims_and_future_evidence_in_imported_identity() -> None:
    graph = EvidencePropagationGraph(created_at=T0)
    future_evidence = LinkEvidence(
        source_ref="future-ref", kind="name_similarity", observed_at=T0 + timedelta(minutes=1)
    )
    record = IdentityLinks(
        resolver_version="v1",
        links=(link("proposed", evidence=(future_evidence,), reviewed=False),),
    )
    graph.register_artifact(
        artifact_id="claim",
        kind="claim",
        value=record.model_dump_json(),
        committed_at=T0,
    )
    graph.register_artifact(
        artifact_id="future",
        kind="identity_links",
        value=record.model_dump_json(),
        committed_at=T0,
    )
    graph.register_artifact(
        artifact_id="clock-advances",
        kind="raw_fact",
        value="later",
        committed_at=T0 + timedelta(minutes=2),
    )
    snapshot = graph.replay_generation(1)
    with pytest.raises(ValueError, match="invalid identity artifact"):
        read_identity(snapshot, "claim")
    with pytest.raises(ValueError, match="future"):
        read_identity(snapshot, "future")


def test_dst_repeated_hour_evidence_cannot_bypass_review_ordering() -> None:
    from zoneinfo import ZoneInfo

    ny = ZoneInfo("America/New_York")
    # 01:30 fold=1 is 06:30 UTC (LATER than 01:35 fold=0 which is 05:35 UTC).
    later_evidence = LinkEvidence(
        source_ref="dst-ev",
        kind="direct_assertion",
        observed_at=datetime(2026, 11, 1, 1, 30, fold=1, tzinfo=ny),
    )
    earlier_review = LinkReview(
        verdict="confirmed",
        reviewer_ref="rev",
        evidence_refs=("dst-ev",),
        reviewed_at=datetime(2026, 11, 1, 1, 35, fold=0, tzinfo=ny),
    )
    with pytest.raises(ValueError, match="precede review"):
        link("dst-link", evidence=(later_evidence,), review=earlier_review)
