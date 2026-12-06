"""Unit tests for Chapter 33.2 M89 frozen reference classes and partial pooling."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from sanjaya.odds.reference_classes import (
    CohortMemberRecord,
    ReferenceClassCohort,
    ReferenceClassError,
    check_group_split_overlap,
    compare_pooling_estimators,
    query_reference_group,
    reclassify_member_new_version,
)

T0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def _member(
    issuer_id: str,
    group: str,
    *,
    business_group: str | None = None,
    matured: bool = True,
    outcome: bool | None = True,
) -> CohortMemberRecord:
    return CohortMemberRecord(
        issuer_id=issuer_id,
        business_group_id=business_group or f"bg-{issuer_id}",
        reference_group=group,
        joined_at=T0 - timedelta(days=30),
        matured=matured,
        outcome=outcome if matured else None,
    )


def test_m89_sparse_one_of_one_retains_uncertainty_and_shrinks_toward_pool() -> None:
    members = (
        # Well-observed group "mature_ind": 4 successes out of 10 (40%).
        *(_member(f"m-{i}", "mature_ind", outcome=(i < 4)) for i in range(10)),
        # Sparse group "new_chem": 1 success out of 1 (100% raw rate!).
        _member("s-0", "new_chem", outcome=True),
    )
    cohort = ReferenceClassCohort(
        cohort_id="rc-2026-v1",
        version=1,
        membership_rules="Ind AS non-financial cash equities classified by lifecycle stage",
        decision_time=T0,
        maturity_cutoff=T0 + timedelta(days=365),
        source_coverage=Decimal("0.95"),
        borrowing_rationale="Hierarchical shrinkage across lifecycle classes",
        fallback_policy="abstain",
        prior_strength=Decimal("4"),
        members=members,
    )
    orig_digest = cohort.cohort_sha256
    report = compare_pooling_estimators(cohort)
    by_grp = {g.reference_group: g for g in report.group_estimates}

    sparse = by_grp["new_chem"]
    assert sparse.matured_count == 1
    assert sparse.success_count == 1
    assert sparse.raw_rate == Decimal("1")
    # 1-of-1 MUST shrink toward pooled mean and keep wide uncertainty (never 100% certain).
    assert sparse.partial_pooled_mean < Decimal("0.8")
    assert sparse.shrinkage_weight == Decimal("0.8")
    assert sparse.ci_low < sparse.partial_pooled_mean < sparse.ci_high
    assert sparse.ci_high - sparse.ci_low > Decimal("0.3")

    # Reclassification creates a NEW versioned cohort without mutating the original frozen cohort.
    reclassified = reclassify_member_new_version(
        cohort,
        new_cohort_id="rc-2026-v2",
        issuer_id="s-0",
        new_reference_group="mature_ind",
        new_decision_time=T0 + timedelta(days=400),
        new_maturity_cutoff=T0 + timedelta(days=765),
    )
    assert cohort.cohort_sha256 == orig_digest
    assert reclassified.version == 2
    assert reclassified.prior_cohort_id == "rc-2026-v1"
    assert any(m.issuer_id == "s-0" and m.reference_group == "new_chem" for m in cohort.members)
    assert any(
        m.issuer_id == "s-0" and m.reference_group == "mature_ind" for m in reclassified.members
    )


def test_m89_unseen_group_fallback_and_business_group_split_overlap() -> None:
    members = (*(_member(f"m-{i}", "core", outcome=(i < 5)) for i in range(10)),)
    abstain_cohort = ReferenceClassCohort(
        cohort_id="rc-abstain",
        version=1,
        membership_rules="rule",
        decision_time=T0,
        maturity_cutoff=T0 + timedelta(days=365),
        source_coverage=Decimal("1"),
        borrowing_rationale="rationale",
        fallback_policy="abstain",
        members=members,
    )
    rep_abs = compare_pooling_estimators(abstain_cohort)
    unseen_abs = query_reference_group(abstain_cohort, rep_abs, reference_group="unseen_sector")
    assert unseen_abs.status == "abstained"
    assert unseen_abs.estimate is None
    assert unseen_abs.can_bypass_maturity_gate is False

    fallback_cohort = abstain_cohort.model_copy(
        update={"cohort_id": "rc-fallback", "fallback_policy": "global_prior_only"}
    )
    rep_fb = compare_pooling_estimators(fallback_cohort)
    unseen_fb = query_reference_group(fallback_cohort, rep_fb, reference_group="unseen_sector")
    assert unseen_fb.status == "fallback_prior"
    assert unseen_fb.borrowed_only is True
    assert unseen_fb.can_bypass_maturity_gate is False
    assert unseen_fb.estimate == Decimal("0.5")

    # Train/test overlap catches shared business_group_id even when issuer_ids are distinct!
    train = (_member("iss-1", "core", business_group="tata-group"),)
    test = (_member("iss-2", "core", business_group="tata-group"),)
    overlap = check_group_split_overlap(train, test)
    assert overlap.leakage_free is False
    assert overlap.overlapping_issuers == ()
    assert overlap.overlapping_business_groups == ("tata-group",)

    # Member joined after decision_time is refused.
    with pytest.raises(ValueError, match="decision_time"):
        ReferenceClassCohort(
            cohort_id="bad",
            version=1,
            membership_rules="rule",
            decision_time=T0,
            maturity_cutoff=T0 + timedelta(days=365),
            source_coverage=Decimal("1"),
            borrowing_rationale="rationale",
            members=(
                CohortMemberRecord(
                    issuer_id="late",
                    business_group_id="bg-late",
                    reference_group="core",
                    joined_at=T0 + timedelta(seconds=1),
                    matured=False,
                ),
            ),
        )

    # Mismatched cohort/report pair is refused in query_reference_group.
    with pytest.raises(ReferenceClassError, match="does not match"):
        query_reference_group(fallback_cohort, rep_abs, reference_group="unseen_sector")

    # Large prior_strength avoids float64 overflow and keeps strictly non-degenerate CI.
    huge_prior = fallback_cohort.model_copy(
        update={"cohort_id": "rc-huge-prior", "prior_strength": Decimal("1e160")}
    )
    huge_rep = compare_pooling_estimators(huge_prior)
    assert huge_rep.group_estimates[0].ci_low < huge_rep.group_estimates[0].ci_high
    assert huge_rep.group_estimates[0].ci_high - huge_rep.group_estimates[0].ci_low < Decimal(
        "0.01"
    )
