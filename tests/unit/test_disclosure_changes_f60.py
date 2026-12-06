"""Unit tests for Chapter 31.2 semantic disclosure changes (F60)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from sanjaya.engines.disclosure_changes import (
    SCALE_MULTIPLIERS,
    AnnotatedMaterialChange,
    ChangeKind,
    DisclosedMetric,
    DisclosureComparisonError,
    DocumentDiffEvaluationInput,
    FactAnchor,
    FilingDisclosureSnapshot,
    SegmentDefinition,
    compare_filing_versions,
    evaluate_disclosure_diff_annotations,
)


def _base_snapshot(
    *,
    filing_id: str = "AR-FY25-V1",
    entity_id: str = "INE002A01018",
    reporting_scope: str = "consolidated",
    default_unit_scale: str = "crores",
    audit_opinion: str = "unmodified",
    revenue_val: Decimal = Decimal("1000"),
    revenue_scale: str = "crores",
    revenue_page: int = 12,
    include_ebitda: bool = True,
) -> FilingDisclosureSnapshot:
    metrics = [
        DisclosedMetric(
            metric_key="revenue",
            fact_id=f"{filing_id}:rev",
            page_number=revenue_page,
            value=revenue_val,
            unit_scale=revenue_scale,  # type: ignore[arg-type]
        )
    ]
    if include_ebitda:
        metrics.append(
            DisclosedMetric(
                metric_key="ebitda",
                fact_id=f"{filing_id}:ebitda",
                page_number=revenue_page,
                value=Decimal("220"),
                unit_scale="crores",
            )
        )
    return FilingDisclosureSnapshot(
        filing_id=filing_id,
        entity_id=entity_id,
        period_start=date(2024, 4, 1),
        period_end=date(2025, 3, 31),
        period_kind="annual",
        reporting_scope=reporting_scope,  # type: ignore[arg-type]
        default_unit_scale=default_unit_scale,  # type: ignore[arg-type]
        scope_fact_id=f"{filing_id}:scope",
        scope_page_number=1,
        audit_opinion=audit_opinion,  # type: ignore[arg-type]
        audit_fact_id=f"{filing_id}:audit",
        audit_page_number=5,
        audit_qualification_clauses=(),
        metrics=tuple(metrics),
        segments=(
            SegmentDefinition(
                segment_key="chemicals",
                fact_id=f"{filing_id}:seg-chem",
                page_number=42,
                included_activities=("polymers", "intermediates"),
            ),
        ),
        related_party_categories=(
            FactAnchor(
                key="promoter_leases",
                fact_id=f"{filing_id}:rpt-lease",
                page_number=61,
                summary="Office lease with promoter group entity",
            ),
        ),
        contingent_liabilities=(
            DisclosedMetric(
                metric_key="tax_dispute",
                fact_id=f"{filing_id}:cl-tax",
                page_number=74,
                value=Decimal("15"),
                unit_scale="crores",
            ),
        ),
    )


def test_table_moved_to_another_page_preserves_facts_without_false_alert() -> None:
    """Moving a table from page 12 to page 29 with identical value raises zero value alerts."""
    old = _base_snapshot(filing_id="AR-V1", revenue_val=Decimal("1000"), revenue_page=12)
    new = _base_snapshot(filing_id="AR-V2", revenue_val=Decimal("1000"), revenue_page=29)

    report = compare_filing_versions(old, new, comparison_kind="revision")
    assert report.growth_calculation_permitted is True
    assert report.differences == ()
    assert len(report.relocated_unchanged_facts) == 2
    assert {f.item_key for f in report.relocated_unchanged_facts} == {"revenue", "ebitda"}
    assert report.metric_growth_rates["revenue"] == Decimal("0")


def test_consolidated_to_standalone_blocks_misleading_growth_calculation() -> None:
    """Changing from consolidated to standalone emits critical diff and blocks growth rates."""
    old = _base_snapshot(
        filing_id="AR-FY24",
        reporting_scope="consolidated",
        revenue_val=Decimal("1000"),
    )
    new = _base_snapshot(
        filing_id="AR-FY25",
        reporting_scope="standalone",
        revenue_val=Decimal("600"),
    )

    report = compare_filing_versions(old, new, comparison_kind="period_over_period")
    assert report.growth_calculation_permitted is False
    assert "reporting_scope_changed" in report.growth_block_reasons
    assert report.metric_growth_rates == {}
    scope_diffs = [d for d in report.differences if d.change_kind == "accounting_scope_changed"]
    assert len(scope_diffs) == 1
    assert scope_diffs[0].old_fact_id == "AR-FY24:scope"
    assert scope_diffs[0].new_fact_id == "AR-FY25:scope"
    assert scope_diffs[0].blocks_growth_calculation is True


def test_detects_all_semantic_disclosure_change_categories_and_scores_annotations() -> None:
    """Detects segment, audit, RPT, contingent liability, unit scale, and omitted metric diffs."""
    old = _base_snapshot(
        filing_id="AR-V1",
        revenue_val=Decimal("1000"),
        revenue_scale="crores",
        include_ebitda=True,
    )
    new = FilingDisclosureSnapshot(
        filing_id="AR-V2",
        entity_id=old.entity_id,
        period_start=old.period_start,
        period_end=old.period_end,
        period_kind="annual",
        reporting_scope="consolidated",
        default_unit_scale="lakhs",
        scope_fact_id="AR-V2:scope",
        scope_page_number=2,
        audit_opinion="qualified",
        audit_fact_id="AR-V2:audit",
        audit_page_number=7,
        audit_qualification_clauses=(
            FactAnchor(
                key="inventory_count",
                fact_id="AR-V2:qual-1",
                page_number=7,
                summary="Physical verification of overseas warehouse inventory incomplete",
            ),
        ),
        metrics=(
            # Same 1000 crores expressed as 100000 lakhs -> unit scale changed, value unchanged!
            DisclosedMetric(
                metric_key="revenue",
                fact_id="AR-V2:rev",
                page_number=18,
                value=Decimal("100000"),
                unit_scale="lakhs",
            ),
            # ebitda intentionally omitted
        ),
        segments=(
            SegmentDefinition(
                segment_key="chemicals",
                fact_id="AR-V2:seg-chem",
                page_number=45,
                included_activities=("polymers", "intermediates", "specialty_coatings"),
            ),
        ),
        related_party_categories=(
            FactAnchor(
                key="promoter_leases",
                fact_id="AR-V2:rpt-lease",
                page_number=66,
                summary="Office lease plus warehouse guarantee with promoter group entity",
            ),
        ),
        contingent_liabilities=(
            DisclosedMetric(
                metric_key="tax_dispute",
                fact_id="AR-V2:cl-tax",
                page_number=79,
                value=Decimal("45"),
                unit_scale="crores",
            ),
        ),
    )

    report = compare_filing_versions(old, new, comparison_kind="revision")
    kinds = {d.change_kind for d in report.differences}
    assert {
        "unit_scale_changed",
        "audit_qualification_changed",
        "segment_definition_changed",
        "related_party_category_changed",
        "contingent_liability_changed",
        "metric_omitted",
    }.issubset(kinds)
    # Normalised revenue (1000 crores == 100000 lakhs) must NOT raise a false value-change alert!
    assert "metric_value_changed" not in kinds
    assert any(f.item_key == "revenue" for f in report.relocated_unchanged_facts)

    # Evaluate predicted changes against annotated gold labels.
    predicted: tuple[tuple[ChangeKind, str], ...] = tuple(
        (d.change_kind, d.item_key) for d in report.differences
    )
    gold = (
        AnnotatedMaterialChange(
            document_id="doc-1",
            change_kind="audit_qualification_changed",
            item_key="audit_opinion",
        ),
        AnnotatedMaterialChange(
            document_id="doc-1",
            change_kind="metric_omitted",
            item_key="ebitda",
        ),
        AnnotatedMaterialChange(
            document_id="doc-1",
            change_kind="contingent_liability_changed",
            item_key="tax_dispute",
        ),
    )
    summary = evaluate_disclosure_diff_annotations(
        [
            DocumentDiffEvaluationInput(
                document_id="doc-1",
                predicted_keys=predicted,
                gold_changes=gold,
                reviewer_seconds=Decimal("45"),
            )
        ]
    )
    assert summary.matched_material_changes == 3
    assert summary.missed_material_changes == 0
    assert summary.false_alert_count == len(set(predicted)) - 3
    assert summary.mean_reviewer_seconds_per_document == Decimal("45")

    # Different entities must be refused upfront.
    other_entity = _base_snapshot(entity_id="INE999Z01019")
    with pytest.raises(DisclosureComparisonError, match="different entities"):
        compare_filing_versions(old, other_entity)

    # Report growth map and SCALE_MULTIPLIERS must be immutable.
    with pytest.raises(TypeError):
        report.metric_growth_rates["injected"] = Decimal("9.99")  # type: ignore[index]
    with pytest.raises(TypeError):
        SCALE_MULTIPLIERS["crores"] = Decimal("1")  # type: ignore[index]

    # Per-metric currency mismatch must block growth_calculation_permitted consistently.
    usd_new = _base_snapshot(filing_id="AR-USD").model_copy(
        update={
            "metrics": (
                DisclosedMetric(
                    metric_key="revenue",
                    fact_id="AR-USD:rev",
                    page_number=12,
                    value=Decimal("1000"),
                    unit_scale="crores",
                    currency="USD",
                ),
            )
        }
    )
    curr_rep = compare_filing_versions(old, usd_new, comparison_kind="revision")
    assert curr_rep.growth_calculation_permitted is False
    assert curr_rep.metric_growth_rates == {}
    assert any(r.startswith("metric_currency_mismatch:") for r in curr_rep.growth_block_reasons)

    # Duplicate predicted false alerts are counted rather than silently deduplicated.
    dup_summary = evaluate_disclosure_diff_annotations(
        [
            DocumentDiffEvaluationInput(
                document_id="doc-dup",
                predicted_keys=(
                    ("metric_omitted", "ebitda"),
                    ("metric_omitted", "ebitda"),
                    ("metric_omitted", "ebitda"),
                ),
                gold_changes=(
                    AnnotatedMaterialChange(
                        document_id="doc-dup",
                        change_kind="metric_omitted",
                        item_key="ebitda",
                    ),
                ),
                reviewer_seconds=Decimal("10"),
            )
        ]
    )
    assert dup_summary.matched_material_changes == 1
    assert dup_summary.false_alert_count == 2
