"""Unit tests for Chapter 32.3 continuous prerequisite readiness assessment (A77)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from sanjaya.autopilot.prerequisite_assessment import (
    ConsumerScopeSpec,
    ContinuousReadinessMonitor,
    DependencyStatusSnapshot,
    PrerequisiteAssessmentError,
)

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def test_a77_stale_sector_feed_isolates_failure_and_licence_expiry_or_clock_suspends() -> None:
    """Broken sector parser suspends only its consumer while independent workflows continue."""
    mon = ContinuousReadinessMonitor()
    consumers = (
        ConsumerScopeSpec(
            consumer_scope="pharma_research",
            dependency_ids=("dep-pharma-feed", "dep-clock", "dep-nse-licence"),
            is_portfolio_path=False,
        ),
        ConsumerScopeSpec(
            consumer_scope="banking_research",
            dependency_ids=("dep-bank-feed", "dep-clock", "dep-nse-licence"),
            is_portfolio_path=False,
        ),
        ConsumerScopeSpec(
            consumer_scope="a1_portfolio_decision",
            dependency_ids=("dep-bank-feed", "dep-clock", "dep-nse-licence"),
            is_portfolio_path=True,
        ),
    )

    # 1. Stale pharma sector feed suspends ONLY pharma_research; banking + portfolio stay active!
    r1 = mon.assess(
        consumers=consumers,
        dependencies=(
            DependencyStatusSnapshot(
                dependency_id="dep-pharma-feed",
                prerequisite_kind="data_freshness",
                passed=False,
                detail="Pharma XBRL feed 48h stale",
            ),
            DependencyStatusSnapshot(
                dependency_id="dep-bank-feed",
                prerequisite_kind="data_freshness",
                passed=True,
                detail="Fresh",
            ),
            DependencyStatusSnapshot(
                dependency_id="dep-clock",
                prerequisite_kind="clock_health",
                passed=True,
                portfolio_wide_invariant=True,
                detail="NTP synced",
            ),
            DependencyStatusSnapshot(
                dependency_id="dep-nse-licence",
                prerequisite_kind="source_rights",
                passed=True,
                detail="Licence valid through 2026-12-31",
            ),
        ),
        assessed_at=T0,
    )
    assert r1.consumers["pharma_research"].state == "suspended"
    assert r1.consumers["banking_research"].state == "active"
    assert r1.consumers["a1_portfolio_decision"].state == "active"

    # 2. Licence expiry (owner wait) + clock discontinuity (portfolio-wide invariant):
    r2 = mon.assess(
        consumers=consumers,
        dependencies=(
            DependencyStatusSnapshot(
                dependency_id="dep-pharma-feed",
                prerequisite_kind="data_freshness",
                passed=True,
                detail="Fresh again",
            ),
            DependencyStatusSnapshot(
                dependency_id="dep-bank-feed",
                prerequisite_kind="data_freshness",
                passed=True,
                detail="Fresh",
            ),
            DependencyStatusSnapshot(
                dependency_id="dep-clock",
                prerequisite_kind="clock_health",
                passed=False,
                portfolio_wide_invariant=True,
                detail="Clock jumped backward 90s",
            ),
            DependencyStatusSnapshot(
                dependency_id="dep-nse-licence",
                prerequisite_kind="source_rights",
                passed=False,
                waiting_on_owner=True,
                detail="NSE data licence renewal awaits owner sign-off",
            ),
        ),
        assessed_at=T0 + timedelta(minutes=10),
    )
    assert r2.consumers["a1_portfolio_decision"].state == "suspended"
    assert r2.consumers["a1_portfolio_decision"].portfolio_invariant_triggered is True
    assert r2.consumers["banking_research"].state == "waiting_on_owner"


def test_a77_database_recovery_requires_fresh_passing_assessment_and_explicit_reason() -> None:
    """Suspended scope stays held after outage until fresh check passes and reason is recorded."""
    mon = ContinuousReadinessMonitor()
    cons = (
        ConsumerScopeSpec(
            consumer_scope="a1_portfolio_decision",
            dependency_ids=("dep-db-gen",),
            is_portfolio_path=True,
        ),
    )

    # DB outage triggers suspension.
    mon.assess(
        consumers=cons,
        dependencies=(
            DependencyStatusSnapshot(
                dependency_id="dep-db-gen",
                prerequisite_kind="accepted_generation",
                passed=False,
                portfolio_wide_invariant=True,
                detail="Postgres WAL recovery pending",
            ),
        ),
        assessed_at=T0,
    )
    with pytest.raises(PrerequisiteAssessmentError, match="still failing"):
        mon.resume_scope("a1_portfolio_decision", resumed_at=T0, reason="premature")

    # Fresh assessment passes -> scope waits for explicit resume_scope(..., reason=...)!
    r_ok = mon.assess(
        consumers=cons,
        dependencies=(
            DependencyStatusSnapshot(
                dependency_id="dep-db-gen",
                prerequisite_kind="accepted_generation",
                passed=True,
                portfolio_wide_invariant=True,
                detail="DB recovered and manifests verified",
            ),
        ),
        assessed_at=T0 + timedelta(minutes=5),
    )
    assert r_ok.consumers["a1_portfolio_decision"].state == "suspended"
    assert r_ok.consumers["a1_portfolio_decision"].resume_pending_explicit_clearance is True

    res = mon.resume_scope(
        "a1_portfolio_decision",
        resumed_at=T0 + timedelta(minutes=6),
        reason="Postgres WAL restore verified and T0.11 manifests reconciled",
    )
    assert mon.current_states["a1_portfolio_decision"] == "active"
    assert res.reason.startswith("Postgres WAL restore verified")
