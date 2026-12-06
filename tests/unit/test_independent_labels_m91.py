from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from sanjaya.research.independent_labels import (
    CandidateBatch,
    CandidateLabel,
    Endpoint,
    EvidenceLineage,
    ReferenceLabel,
    Trial,
    freeze_reference,
    score_independent_labels,
)

START = datetime(2026, 12, 6, 4, tzinfo=UTC)
LABELLED = START + timedelta(minutes=1)
FREEZE = START + timedelta(minutes=2)
RELEASE = START + timedelta(minutes=3)
TURNOVER = Endpoint(
    endpoint_id="fy25-turnover",
    issuer_ref="synthetic-issuer",
    metric="turnover",
    scope="consolidated",
    currency="INR",
    unit_scale="units",
    rule_ref="frozen-rule-1",
    period_start=date(2024, 4, 1),
    period_end=date(2025, 3, 31),
)


def trial(*endpoints: Endpoint) -> Trial:
    return Trial(trial_id="m91-synthetic", registered_at=START, endpoints=endpoints or (TURNOVER,))


def lineage(stage: str, *, extraction: str) -> EvidenceLineage:
    return EvidenceLineage(
        raw_refs=("canonical-filing-version",),
        extraction_ref=extraction,
        transformations=(stage,),
    )


def label(**changes: object) -> ReferenceLabel:
    return ReferenceLabel.model_validate(
        {
            "endpoint": TURNOVER,
            "value": Decimal(1000),
            "adjudicator_ref": "reviewer-1",
            "lineage": lineage(
                "independent-reference-arithmetic", extraction="manual-header-reading"
            ),
            "method": "independent_calculation",
            "evidence_known_at": START,
            "labelled_at": LABELLED,
            "candidate_identity_visible": False,
            "candidate_output_visible": False,
            **changes,
        }
    )


def candidate(**changes: object) -> CandidateLabel:
    return CandidateLabel.model_validate(
        {
            "endpoint": TURNOVER,
            "value": Decimal(1000),
            "lineage": lineage("candidate-unit-normaliser", extraction="candidate-parser"),
            **changes,
        }
    )


def test_shared_unit_multiplier_agreement_cannot_score() -> None:
    prediction = candidate(value=1)
    common_bug = label(value=1, lineage=prediction.lineage)
    seal = freeze_reference(trial(), (common_bug,), frozen_at=FREEZE)
    result = score_independent_labels(
        seal,
        CandidateBatch(
            candidate_ref="fixture-candidate",
            freeze_sha256=seal.digest,
            released_at=RELEASE,
            labels=(prediction,),
        ),
    )
    assert (result.expected_count, result.scored_count) == (1, 0)
    assert result.outcomes[0].status == "shared_pipeline"
    independent_seal = freeze_reference(trial(), (label(),), frozen_at=FREEZE)
    report = score_independent_labels(
        independent_seal,
        CandidateBatch(
            candidate_ref="fixture-candidate",
            freeze_sha256=independent_seal.digest,
            released_at=RELEASE,
            labels=(prediction,),
        ),
    )
    assert report.outcomes[0].absolute_error == 999
    assert report.outcomes[0].shared_raw_refs == ("canonical-filing-version",)


@pytest.mark.parametrize(
    "field,value",
    [
        ("metric", "profit"),
        ("scope", "standalone"),
        ("period_end", date(2025, 4, 30)),
    ],
)
def test_transposed_header_or_wrong_scope_does_not_score(field: str, value: str | date) -> None:
    seal = freeze_reference(trial(), (label(),), frozen_at=FREEZE)
    result = score_independent_labels(
        seal,
        CandidateBatch(
            candidate_ref="fixture-candidate",
            freeze_sha256=seal.digest,
            released_at=RELEASE,
            labels=(candidate(endpoint=TURNOVER.model_copy(update={field: value})),),
        ),
    )
    assert result.outcomes[0].status == "candidate_basis_mismatch"
    assert result.expected_count == 1 and result.scored_count == 0


def test_blinded_disagreement_and_late_inputs_remain_in_denominator() -> None:
    second = TURNOVER.model_copy(update={"endpoint_id": "second-year"})
    plan = trial(TURNOVER, second)
    seal = freeze_reference(
        plan,
        (
            label(),
            label(value=1100, adjudicator_ref="reviewer-2"),
            label(endpoint=second, labelled_at=RELEASE),
        ),
        frozen_at=FREEZE,
    )
    result = score_independent_labels(
        seal,
        CandidateBatch(
            candidate_ref="fixture-candidate",
            freeze_sha256=seal.digest,
            released_at=RELEASE,
            labels=(candidate(), candidate(endpoint=second)),
        ),
    )
    assert result.expected_count == 2 and result.scored_count == 0
    assert {row.endpoint_id: row.status for row in result.outcomes} == {
        "fy25-turnover": "reference_disagreement",
        "second-year": "reference_missing",
    }


def test_unblinded_label_stays_unresolved_and_early_release_is_refused() -> None:
    seal = freeze_reference(trial(), (label(candidate_output_visible=True),), frozen_at=FREEZE)
    batch = CandidateBatch(
        candidate_ref="fixture-candidate",
        freeze_sha256=seal.digest,
        released_at=RELEASE,
        labels=(candidate(),),
    )
    assert score_independent_labels(seal, batch).outcomes[0].status == "reference_unblinded"
    with pytest.raises(ValueError, match="released after"):
        score_independent_labels(seal, batch.model_copy(update={"released_at": FREEZE}))
    with pytest.raises(ValueError, match="receipt digest"):
        score_independent_labels(seal.model_copy(update={"labels": (label(),)}), batch)


def test_adjudicator_who_sees_candidate_identity_alone_is_unblinded() -> None:
    seal = freeze_reference(trial(), (label(candidate_identity_visible=True),), frozen_at=FREEZE)
    result = score_independent_labels(
        seal,
        CandidateBatch(
            candidate_ref="fixture-candidate",
            freeze_sha256=seal.digest,
            released_at=RELEASE,
            labels=(candidate(),),
        ),
    )
    assert result.outcomes[0].status == "reference_unblinded"


def test_reference_input_cannot_alias_a_candidate_transformation_output() -> None:
    ref = label(
        lineage=EvidenceLineage(
            raw_refs=("candidate-unit-normaliser",),
            extraction_ref="manual-worksheet",
            transformations=("independent-calculation",),
        )
    )
    seal = freeze_reference(trial(), (ref,), frozen_at=FREEZE)
    result = score_independent_labels(
        seal,
        CandidateBatch(
            candidate_ref="fixture-candidate",
            freeze_sha256=seal.digest,
            released_at=RELEASE,
            labels=(candidate(),),
        ),
    )
    assert result.outcomes[0].status == "shared_pipeline"
    assert result.outcomes[0].shared_processing_refs == ("candidate-unit-normaliser",)


def test_disagreement_still_reports_common_sources_and_processing() -> None:
    prediction = candidate()
    seal = freeze_reference(
        trial(),
        (
            label(value=1200, lineage=prediction.lineage),
            label(value=1000, adjudicator_ref="reviewer-2"),
        ),
        frozen_at=FREEZE,
    )
    result = score_independent_labels(
        seal,
        CandidateBatch(
            candidate_ref="fixture-candidate",
            freeze_sha256=seal.digest,
            released_at=RELEASE,
            labels=(prediction,),
        ),
    ).outcomes[0]
    assert result.status == "reference_disagreement"
    assert result.shared_raw_refs == ("canonical-filing-version",)
    assert result.shared_processing_refs == ("candidate-parser", "candidate-unit-normaliser")


def test_registration_must_precede_adjudication() -> None:
    with pytest.raises(ValueError, match="registered endpoint"):
        freeze_reference(trial(), (label(labelled_at=START),), frozen_at=FREEZE)


def test_naive_labelled_at_fails_before_cutoff_filter() -> None:
    bad_label = label().model_copy(update={"labelled_at": datetime(2026, 12, 6, 10, 0)})
    with pytest.raises(ValueError):
        freeze_reference(trial(), (bad_label,), frozen_at=FREEZE)
