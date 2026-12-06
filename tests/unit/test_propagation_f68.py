"""Unit tests for Chapter 31 F68 evidence correction propagation and generation guards."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta

import pytest

from sanjaya.ingest.exchange.eod import IST
from sanjaya.ledger.propagation import (
    ArtifactNode,
    CyclicLineageError,
    EvidenceCorrection,
    EvidencePropagationGraph,
    MissingDependencyError,
    PropagationError,
    StaleGenerationError,
)


def test_generation_clock_cannot_regress_or_commit_future_corrections() -> None:
    start = datetime(2026, 5, 1, 10, 0, tzinfo=IST)
    graph = EvidencePropagationGraph(created_at=start)
    later = start + timedelta(hours=1)
    graph.register_artifact(artifact_id="source", kind="raw_fact", value="1", committed_at=later)
    with pytest.raises(PropagationError, match="predates"):
        graph.register_artifact(
            artifact_id="late-write", kind="claim", value="x", committed_at=start
        )
    change = EvidenceCorrection(
        correction_id="correct-source",
        target_artifact_id="source",
        new_value="2",
        reason="synthetic correction",
        corrected_at=later,
    )
    with pytest.raises(PropagationError, match="predates"):
        graph.apply_corrections((change,), committed_at=start)
    future = EvidenceCorrection(
        correction_id="future-source",
        target_artifact_id="source",
        new_value="3",
        reason="synthetic correction",
        corrected_at=later + timedelta(minutes=1),
    )
    with pytest.raises(PropagationError, match="future correction"):
        graph.apply_corrections((future,), committed_at=later)
    assert graph.replay_generation(1).committed_at == later
    assert tuple(graph.replay_generation(1).nodes) == ("source",)
    assert graph.correction_history == ()


def _recompute_join(node: ArtifactNode, parents: Mapping[str, ArtifactNode]) -> str:
    joined = "+".join(f"{pid}={parents[pid].value}" for pid in node.derived_from)
    return f"{node.kind}({joined})"


def _build_sample_graph(t0: datetime) -> EvidencePropagationGraph:
    g = EvidencePropagationGraph(created_at=t0)
    g.register_artifact(artifact_id="fact-rev", kind="raw_fact", value="100", committed_at=t0)
    g.register_artifact(artifact_id="fact-capex", kind="raw_fact", value="20", committed_at=t0)
    g.register_artifact(
        artifact_id="claim-growth",
        kind="claim",
        value="claim(fact-rev=100)",
        derived_from=("fact-rev",),
        committed_at=t0,
    )
    g.register_artifact(
        artifact_id="feat-oe",
        kind="feature",
        value="feature(fact-rev=100+fact-capex=20)",
        derived_from=("fact-rev", "fact-capex"),
        committed_at=t0,
    )
    g.register_artifact(
        artifact_id="model-val",
        kind="model",
        value="model(claim-growth+feat-oe)",
        derived_from=("claim-growth", "feat-oe"),
        committed_at=t0,
    )
    g.register_artifact(
        artifact_id="decision-paper-1",
        kind="paper_decision",
        value="paper_decision(model-val)",
        derived_from=("model-val",),
        committed_at=t0,
    )
    return g


def test_f68_correction_mid_dossier_blocks_stale_commit_and_marks_descendants_stale() -> None:
    t0 = datetime(2026, 5, 1, 10, 0, tzinfo=IST)
    g = _build_sample_graph(t0)

    # Start generating a dossier on generation 1.
    handle = g.begin_dossier_generation(
        dossier_id="dossier-1",
        dependency_ids=("claim-growth", "model-val"),
    )

    # Evidence correction arrives BEFORE dossier finishes generating (without recompute yet).
    corr = EvidenceCorrection(
        correction_id="corr-1",
        target_artifact_id="fact-rev",
        new_value="90",
        reason="Restated XBRL revenue filing",
        corrected_at=t0 + timedelta(minutes=5),
    )
    report = g.apply_corrections(
        (corr,),
        recompute=None,
        committed_at=t0 + timedelta(minutes=5),
    )
    assert report.previous_generation == 1
    assert report.committed_generation == 2
    assert set(report.affected_artifacts) == {
        "claim-growth",
        "feat-oe",
        "model-val",
        "decision-paper-1",
    }
    assert report.affected_decisions == ("decision-paper-1",)

    # Stale descendants cannot feed a new decision, and in-flight dossier commit is blocked!
    with pytest.raises(StaleGenerationError, match="stale"):
        g.get_current("decision-paper-1")
    with pytest.raises(StaleGenerationError, match="started on generation 1"):
        g.commit_dossier_generation(
            handle,
            value="dossier(gen1-stale)",
            committed_at=t0 + timedelta(minutes=6),
        )
    with pytest.raises(StaleGenerationError):
        g.verify_consistent_view(("fact-rev", "model-val"))


def test_f68_simultaneous_corrections_recompute_in_order_and_restore_preserves_history() -> None:
    t0 = datetime(2026, 5, 1, 10, 0, tzinfo=IST)
    g = _build_sample_graph(t0)

    # Two simultaneous corrections applied atomically and recomputed in topological order.
    c1 = EvidenceCorrection(
        correction_id="corr-rev",
        target_artifact_id="fact-rev",
        new_value="120",
        reason="XBRL revenue correction",
        corrected_at=t0 + timedelta(hours=1),
    )
    c2 = EvidenceCorrection(
        correction_id="corr-capex",
        target_artifact_id="fact-capex",
        new_value="25",
        reason="Annual report capex correction",
        corrected_at=t0 + timedelta(hours=1),
    )
    rep = g.apply_corrections(
        (c1, c2),
        recompute=_recompute_join,
        committed_at=t0 + timedelta(hours=1),
    )
    assert rep.committed_generation == 2
    assert rep.recomputation_cost_units == 4
    order = rep.recomputation_order
    # Topological ordering: claim & feature precede model; model precedes paper_decision.
    assert order.index("claim-growth") < order.index("model-val")
    assert order.index("feat-oe") < order.index("model-val")
    assert order.index("model-val") < order.index("decision-paper-1")
    assert g.verify_consistent_view(("fact-rev", "fact-capex", "decision-paper-1")) == 2

    # Generation 1 remains intact for replay!
    gen1 = g.replay_generation(1)
    assert gen1.nodes["fact-rev"].value == "100"
    assert gen1.nodes["fact-capex"].value == "20"

    # Restoring superseded gen 1 value creates generation 3 without erasing correction history.
    restore_corr = EvidenceCorrection(
        correction_id="corr-restore-rev",
        target_artifact_id="fact-rev",
        new_value="100",
        reason="Exchange withdrew erroneous restatement; restoring gen 1 value",
        corrected_at=t0 + timedelta(hours=2),
        restores_generation=1,
    )
    rep3 = g.apply_corrections(
        (restore_corr,),
        recompute=_recompute_join,
        committed_at=t0 + timedelta(hours=2),
    )
    assert rep3.committed_generation == 3
    assert g.get_current("fact-rev").value == "100"
    assert g.replay_generation(2).nodes["fact-rev"].value == "120"
    assert [c.correction_id for c in g.correction_history] == [
        "corr-rev",
        "corr-capex",
        "corr-restore-rev",
    ]


def test_f68_missing_dependency_and_cyclic_lineage_are_refused() -> None:
    t0 = datetime(2026, 5, 1, 10, 0, tzinfo=IST)
    g = _build_sample_graph(t0)

    with pytest.raises(MissingDependencyError, match="missing dependency"):
        g.register_artifact(
            artifact_id="bad-node",
            kind="feature",
            value="v",
            derived_from=("does-not-exist",),
            committed_at=t0,
        )

    # Adding an edge from downstream decision back to upstream raw_fact creates a cycle -> refused.
    with pytest.raises(CyclicLineageError, match="cyclic lineage"):
        g.add_derivation_edge(parent_id="decision-paper-1", child_id="fact-rev")

    # Self-cycle is refused.
    with pytest.raises(CyclicLineageError, match="self-cycle"):
        g.add_derivation_edge(parent_id="fact-rev", child_id="fact-rev")


def test_f68_hardening_transitive_stale_guard_simultaneous_order_and_digest_integrity() -> None:
    t0 = datetime(2026, 5, 1, 10, 0, tzinfo=IST)
    g = _build_sample_graph(t0)

    # 1. Partial recomputation over a still-stale sibling parent must NOT promote descendants.
    g.apply_corrections(
        (
            EvidenceCorrection(
                correction_id="c-stale-rev",
                target_artifact_id="fact-rev",
                new_value="  95  ",
                reason="Whitespace-padded correction",
                corrected_at=t0 + timedelta(minutes=1),
            ),
        ),
        recompute=None,
        committed_at=t0 + timedelta(minutes=1),
    )
    # Stripped value_sha256 matches stored value cleanly.
    rev_node = g.get_current("fact-rev")
    assert rev_node.value == "95"

    # Recomputing via fact-capex while fact-rev's descendants (claim-growth) are stale keeps
    # model-val and decision-paper-1 stale instead of mixing generations.
    rep2 = g.apply_corrections(
        (
            EvidenceCorrection(
                correction_id="c-capex-2",
                target_artifact_id="fact-capex",
                new_value="22",
                reason="Capex update",
                corrected_at=t0 + timedelta(minutes=2),
            ),
        ),
        recompute=_recompute_join,
        committed_at=t0 + timedelta(minutes=2),
    )
    # feat-oe has only current parents (fact-rev@gen2, fact-capex@gen3), so it recomputes;
    # model-val still has stale parent claim-growth, so model-val & decision-paper-1 stay stale!
    assert rep2.recomputation_order == ("feat-oe",)
    with pytest.raises(StaleGenerationError):
        g.get_current("model-val")
    with pytest.raises(StaleGenerationError):
        g.verify_consistent_view(("decision-paper-1",))

    # 2. Simultaneous parent+child corrections in reverse order stay generation-consistent.
    g2 = _build_sample_graph(t0)
    g2.apply_corrections(
        (
            EvidenceCorrection(
                correction_id="sim-child",
                target_artifact_id="claim-growth",
                new_value="claim(fact-rev=150)",
                reason="Child first",
                corrected_at=t0 + timedelta(minutes=1),
            ),
            EvidenceCorrection(
                correction_id="sim-parent",
                target_artifact_id="fact-rev",
                new_value="150",
                reason="Parent second",
                corrected_at=t0 + timedelta(minutes=1),
            ),
        ),
        recompute=_recompute_join,
        committed_at=t0 + timedelta(minutes=1),
    )
    assert g2.verify_consistent_view(("fact-rev", "claim-growth", "decision-paper-1")) == 2
