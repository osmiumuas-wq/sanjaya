"""Synthetic claim-level provenance and independence tests."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from sanjaya.research.evidence_origins import (
    ClaimEvidence,
    Derivation,
    EvidenceGraph,
    LineageReview,
    Origin,
    Trace,
    analyse_origins,
)

T0 = datetime(2026, 12, 6, 8, tzinfo=UTC)
LATER = T0 + timedelta(minutes=5)


def source(trace_id: str, key: str, group: str | None) -> Trace:
    return Trace(
        trace_id=trace_id,
        source_ref=f"fixture:{trace_id}",
        observed_at=T0,
        origin=Origin(key=key, group=group, group_evidence=f"checked:{group}" if group else None),
    )


def document(trace_id: str, *parents: str, reviewed_at: datetime = T0) -> Trace:
    return Trace(
        trace_id=trace_id,
        source_ref=f"fixture:{trace_id}",
        observed_at=T0,
        lineage=LineageReview(
            parent_ids=parents,
            reviewed_at=reviewed_at,
            evidence_ref=f"review:{trace_id}",
        )
        if parents
        else None,
    )


def edge(child: str, parent: str, *, at: datetime = T0) -> Derivation:
    return Derivation(
        child=child,
        parent=parent,
        kind="quotation",
        evidence_ref=f"edition:{child}",
        observed_at=at,
        preserves_claim=True,
    )


def cited(trace_id: str) -> ClaimEvidence:
    return ClaimEvidence(trace_id=trace_id, stance="supports", observed_at=T0)


def test_ten_issuer_reproductions_are_one_origin_and_one_evidenced_group() -> None:
    root = source("issuer-release", "release-1", "issuer")
    articles = tuple(document(f"article-{i}", "issuer-release") for i in range(10))
    graph = EvidenceGraph(
        claim_ref="reported-total",
        traces=(root, *articles),
        edges=tuple(edge(item.trace_id, root.trace_id) for item in articles),
        citations=tuple(cited(item.trace_id) for item in articles),
    )
    report = analyse_origins(graph, as_of=T0)
    assert len(report.supporting_documents) == 10
    assert report.supporting_origins == ("release-1",)
    assert report.independent_support == ("issuer",)
    assert report.unresolved_documents == ()
    duplicate = document("syndicated-copy", articles[0].trace_id)
    copied = EvidenceGraph(
        claim_ref=graph.claim_ref,
        traces=(*graph.traces, duplicate),
        edges=(*graph.edges, edge(duplicate.trace_id, articles[0].trace_id)),
        citations=(*graph.citations, cited(duplicate.trace_id)),
    )
    expanded = analyse_origins(copied, as_of=T0)
    assert len(expanded.supporting_documents) == 11
    assert expanded.independent_support == report.independent_support


def test_distinct_records_aliases_and_shared_datasets() -> None:
    traces = (
        source("official-a", "record-a", "register-one"),
        source("official-a-alias", "record-a", "register-one"),
        source("official-b", "record-b", "register-two"),
        source("known-unchecked", "record-c", None),
        document("derived", "official-a", "official-b"),
    )
    graph = EvidenceGraph(
        claim_ref="claim-1",
        traces=traces,
        edges=(edge("derived", "official-a"), edge("derived", "official-b")),
        citations=tuple(cited(item.trace_id) for item in traces),
    )
    report = analyse_origins(graph, as_of=T0)
    assert report.supporting_origins == ("record-a", "record-b", "record-c")
    assert report.independent_support == ("register-one", "register-two")
    assert report.unresolved_documents == ("derived", "known-unchecked")
    derivative_only = EvidenceGraph(
        claim_ref=graph.claim_ref,
        traces=graph.traces,
        edges=graph.edges,
        citations=(cited("derived"),),
    )
    composite = analyse_origins(derivative_only, as_of=T0)
    assert composite.independent_support == ()
    assert composite.supporting_origins == ("record-a", "record-b")


def test_unknown_and_late_lineage_never_pad_independent_support() -> None:
    graph = EvidenceGraph(
        claim_ref="score",
        traces=(
            source("archive", "key", "verified"),
            document("late", "archive", reviewed_at=LATER),
            document("unknown"),
        ),
        edges=(edge("late", "archive", at=LATER),),
        citations=(cited("late"), cited("unknown")),
    )
    early = analyse_origins(graph, as_of=T0)
    assert early.independent_support == ()
    assert early.unresolved_documents == ("late", "unknown")
    late = analyse_origins(graph, as_of=LATER)
    assert late.independent_support == ("verified",)
    assert late.unresolved_documents == ("unknown",)
    assert analyse_origins(graph, as_of=T0) == early


def test_conflicting_group_does_not_inflate_support_or_opposition() -> None:
    graph = EvidenceGraph(
        claim_ref="mixed",
        traces=(source("first", "key-a", "upstream"), source("second", "key-b", "upstream")),
        edges=(),
        citations=(
            cited("first"),
            ClaimEvidence(trace_id="second", stance="opposes", observed_at=T0),
        ),
    )
    report = analyse_origins(graph, as_of=T0)
    assert report.independent_support == report.independent_opposition == ()
    assert report.contested_groups == ("upstream",)
    assert report.supporting_origins == ("key-a",)
    assert report.opposing_origins == ("key-b",)


def test_derivation_without_claim_preservation_establishes_lineage_only() -> None:
    graph = EvidenceGraph(
        claim_ref="projection",
        traces=(source("dataset", "primary", "register"), document("forecast", "dataset")),
        edges=(
            Derivation(
                child="forecast",
                parent="dataset",
                kind="shared_dataset",
                evidence_ref="dataset-citation",
                observed_at=T0,
            ),
        ),
        citations=(
            cited("dataset"),
            ClaimEvidence(trace_id="forecast", stance="opposes", observed_at=T0),
        ),
    )
    report = analyse_origins(graph, as_of=T0)
    assert report.supporting_origins == report.opposing_origins == ("primary",)
    assert report.independent_support == ("register",)
    assert report.independent_opposition == report.contested_groups == ()
    assert report.unresolved_documents == ("forecast",)


def test_partial_lineage_has_no_credit_before_dated_review() -> None:
    graph = EvidenceGraph(
        claim_ref="partial",
        traces=(
            source("one", "key-a", "register-a"),
            source("two", "key-b", "register-b"),
            document("article", "one", "two", reviewed_at=LATER),
        ),
        edges=(edge("article", "one"), edge("article", "two", at=LATER)),
        citations=(cited("article"),),
    )
    early = analyse_origins(graph, as_of=T0)
    assert early.supporting_origins == ("key-a",)
    assert early.independent_support == ()
    assert early.unresolved_documents == ("article",)


def test_conflicting_alias_changes_only_later_group_attribution() -> None:
    graph = EvidenceGraph(
        claim_ref="aliases",
        traces=(
            source("a", "same", None),
            source("consistent", "same", "g1"),
            source("conflict", "same", "g2").model_copy(update={"observed_at": LATER}),
        ),
        edges=(),
        citations=(cited("a"),),
    )
    assert analyse_origins(graph, as_of=T0).independent_support == ("g1",)
    late = analyse_origins(graph, as_of=LATER)
    assert late.independent_support == ()
    assert late.unresolved_documents == ("a",)


def test_repeated_local_hour_compares_absolute_time() -> None:
    zone = ZoneInfo("America/New_York")
    cut = datetime(2026, 11, 1, 1, 35, tzinfo=zone, fold=0)
    future = datetime(2026, 11, 1, 1, 30, tzinfo=zone, fold=1)
    graph = EvidenceGraph(
        claim_ref="time",
        traces=(source("a", "key", "g").model_copy(update={"observed_at": future}),),
        edges=(),
        citations=(ClaimEvidence(trace_id="a", stance="supports", observed_at=future),),
    )
    assert analyse_origins(graph, as_of=cut).supporting_documents == ()
    assert analyse_origins(graph, as_of=future).independent_support == ("g",)


@pytest.mark.parametrize("problem", ["cycle", "missing", "duplicate-citation"])
def test_invalid_graphs_fail_closed(problem: str) -> None:
    traces = (document("a"), document("b"))
    edges = (edge("a", "b"),)
    citations = (cited("a"),)
    if problem == "cycle":
        edges = (*edges, edge("b", "a"))
    elif problem == "missing":
        edges = (edge("a", "missing"),)
    else:
        citations = (*citations, cited("a"))
    with pytest.raises(ValueError):
        EvidenceGraph(claim_ref="invalid", traces=traces, edges=edges, citations=citations)


def test_dangling_review_parent_and_pre_parent_review_are_blocked() -> None:
    # Dangling LineageReview.parent_ids fails closed on graph validation.
    dangling = Trace(
        trace_id="child",
        source_ref="s",
        observed_at=T0,
        lineage=LineageReview(parent_ids=("ghost",), evidence_ref="rev", reviewed_at=T0),
    )
    with pytest.raises(ValueError, match="unknown or self trace"):
        EvidenceGraph(claim_ref="c", traces=(dangling,), edges=(), citations=())

    # Review signed BEFORE parent trace was observed keeps child unresolved.
    late_parent = Trace(
        trace_id="p",
        source_ref="sp",
        observed_at=T0 + timedelta(minutes=10),
        origin=Origin(key="orig-p", group="G", group_evidence="ev-g"),
    )
    early_child = Trace(
        trace_id="c",
        source_ref="sc",
        observed_at=T0,
        lineage=LineageReview(parent_ids=("p",), evidence_ref="rev", reviewed_at=T0),
    )
    graph = EvidenceGraph(
        claim_ref="claim-1",
        traces=(late_parent, early_child),
        edges=(
            Derivation(
                child="c",
                parent="p",
                kind="reproduction",
                evidence_ref="e1",
                observed_at=T0,
                preserves_claim=True,
            ),
        ),
        citations=(ClaimEvidence(trace_id="c", stance="supports", observed_at=T0),),
    )
    report = analyse_origins(graph, as_of=T0 + timedelta(minutes=10))
    assert "c" in report.unresolved_documents
    assert report.independent_support == ()
