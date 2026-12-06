"""Structured disagreement attribution and common-input recomputation (Chapter 31.3 / F66).

Implements capability 66 (ADR-070):
- Attributes disagreement among committee / Forecast Exchange models across six structured
  origins: ``source_selection``, ``entity_identity``, ``interpretation`` (units/scope),
  ``model_parameters``, ``objectives``, and ``genuine_prediction_difference``.
- Detects aliased models sharing identical ``weights_sha256`` under different names and
  duplicated source evidence sharing a ``canonical_origin_id`` alongside divergent outputs.
- Normalises unit scales (``units``, ``thousands``, ``lakhs``, ``crores``) and recomputes
  every model on common inputs BEFORE attributing disagreement to judgement.
- Computes Chapter 30 maturity- and coverage-gated ensemble weights without letting aliased
  clones double-count weight, and measures whether resolving classified disagreement
  improves forecast error and reduces review effort.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from fractions import Fraction
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
    model_validator,
)

Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
UnitDecimal = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]
UnitScale = Literal["units", "thousands", "lakhs", "crores"]
DisagreementOrigin = Literal[
    "source_selection",
    "entity_identity",
    "interpretation",
    "model_parameters",
    "objectives",
    "genuine_prediction_difference",
]

_VALID_ORIGINS: frozenset[str] = frozenset(
    {
        "source_selection",
        "entity_identity",
        "interpretation",
        "model_parameters",
        "objectives",
        "genuine_prediction_difference",
    }
)
SCALE_MULTIPLIERS: Mapping[UnitScale, Decimal] = MappingProxyType(
    {
        "units": Decimal("1"),
        "thousands": Decimal("1000"),
        "lakhs": Decimal("100000"),
        "crores": Decimal("10000000"),
    }
)
ZERO = Decimal("0")
ONE = Decimal("1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class DisagreementAttributionError(ValueError):
    """Invalid model submission, conflicting weights contract, or malformed evaluation."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise DisagreementAttributionError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise DisagreementAttributionError(f"{name} cannot be negative")


def _check_int(value: int, name: str, *, minimum: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise DisagreementAttributionError(f"{name} must be an integer >= {minimum}")


class ModelSourceRef(_Record):
    """Single evidentiary source input consumed by a submitting model."""

    source_id: Ref
    canonical_origin_id: Ref
    entity_id: Ref
    unit_scale: UnitScale
    raw_value: FiniteDecimal

    @property
    def normalised_value(self) -> Decimal:
        with localcontext(_CTX):
            return self.raw_value * SCALE_MULTIPLIERS[self.unit_scale]


class ModelSubmission(_Record):
    """One model submission to the committee / Forecast Exchange."""

    model_id: Ref
    weights_sha256: Digest
    objective_id: Ref
    parameter_signature: Ref
    entity_id: Ref
    sources: tuple[ModelSourceRef, ...] = Field(min_length=1)
    reported_prediction: FiniteDecimal
    matured_sample_count: Annotated[StrictInt, Field(ge=0)]
    coverage: UnitDecimal

    @model_validator(mode="after")
    def _unique_source_ids(self) -> Self:
        sids = [s.source_id for s in self.sources]
        if len(set(sids)) != len(sids):
            raise ValueError("duplicate source_id within model submission")
        return self


@dataclass(frozen=True)
class DisagreementReport:
    """Structured committee disagreement diagnosis, shared dependencies, and gated ensemble."""

    submission_count: int
    entity_ids_seen: tuple[str, ...]
    unit_scales_seen: tuple[UnitScale, ...]
    reported_spread: Decimal
    common_input_spread: Decimal
    reported_predictions: Mapping[str, Decimal]
    common_input_predictions: Mapping[str, Decimal]
    origins: tuple[DisagreementOrigin, ...]
    shared_weights_groups: tuple[tuple[str, ...], ...]
    shared_origin_ids: tuple[str, ...]
    duplicated_source_evidence: bool
    resolved_after_common_inputs: bool
    genuine_judgement_disagreement: bool
    ensemble_eligible: bool
    ensemble_prediction: Decimal | None
    ensemble_weights: Mapping[str, Decimal]
    ineligible_for_ensemble_ids: tuple[str, ...]
    detail: str

    def __post_init__(self) -> None:
        _check_int(self.submission_count, "submission_count", minimum=2)
        if not self.detail.strip():
            raise DisagreementAttributionError("detail cannot be empty")
        _check_finite(self.reported_spread, "reported_spread", non_negative=True)
        _check_finite(self.common_input_spread, "common_input_spread", non_negative=True)

        rep_map = dict(self.reported_predictions)
        com_map = dict(self.common_input_predictions)
        w_map = dict(self.ensemble_weights)
        if set(rep_map) != set(com_map) or set(rep_map) != set(w_map):
            raise DisagreementAttributionError(
                "reported_predictions, common_input_predictions, and ensemble_weights "
                "must share exact model_id keys"
            )
        if len(rep_map) != self.submission_count:
            raise DisagreementAttributionError("prediction map length mismatch")
        for m_id, val in rep_map.items():
            _check_finite(val, f"reported_predictions[{m_id!r}]")
        for m_id, val in com_map.items():
            _check_finite(val, f"common_input_predictions[{m_id!r}]")
        for m_id, val in w_map.items():
            _check_finite(val, f"ensemble_weights[{m_id!r}]", non_negative=True)
            if val > ONE:
                raise DisagreementAttributionError("ensemble weight cannot exceed 1")

        object.__setattr__(self, "reported_predictions", MappingProxyType(rep_map))
        object.__setattr__(self, "common_input_predictions", MappingProxyType(com_map))
        object.__setattr__(self, "ensemble_weights", MappingProxyType(w_map))

        origins_t = tuple(self.origins)
        for origin in origins_t:
            if origin not in _VALID_ORIGINS:
                raise DisagreementAttributionError(f"invalid DisagreementOrigin: {origin!r}")
        object.__setattr__(self, "origins", origins_t)
        object.__setattr__(
            self,
            "shared_weights_groups",
            tuple(tuple(g) for g in self.shared_weights_groups),
        )
        object.__setattr__(self, "shared_origin_ids", tuple(self.shared_origin_ids))
        object.__setattr__(self, "entity_ids_seen", tuple(self.entity_ids_seen))
        object.__setattr__(self, "unit_scales_seen", tuple(self.unit_scales_seen))
        for scale in self.unit_scales_seen:
            if scale not in SCALE_MULTIPLIERS:
                raise DisagreementAttributionError(f"invalid unit_scale: {scale!r}")
        inelig_t = tuple(self.ineligible_for_ensemble_ids)
        for mid in inelig_t:
            if w_map.get(mid) != ZERO:
                raise DisagreementAttributionError(
                    f"ineligible model {mid!r} must have ensemble weight 0"
                )
        object.__setattr__(self, "ineligible_for_ensemble_ids", inelig_t)

        for flag in (
            self.duplicated_source_evidence,
            self.resolved_after_common_inputs,
            self.genuine_judgement_disagreement,
            self.ensemble_eligible,
        ):
            if not isinstance(flag, bool):
                raise DisagreementAttributionError("boolean status flags must be bool")

        if self.ensemble_eligible:
            if self.ensemble_prediction is None:
                raise DisagreementAttributionError(
                    "ensemble_eligible=True requires ensemble_prediction"
                )
            _check_finite(self.ensemble_prediction, "ensemble_prediction")
            with localcontext(_CTX):
                w_sum = sum(w_map.values(), ZERO)
                if abs(w_sum - ONE) > Decimal("1e-9"):
                    raise DisagreementAttributionError("eligible ensemble weights must sum to 1")
        elif self.ensemble_prediction is not None:
            raise DisagreementAttributionError(
                "ensemble_eligible=False requires ensemble_prediction=None"
            )


@dataclass(frozen=True)
class ResolutionImpactSummary:
    """Measures whether resolving classified disagreement improved forecasts or review effort."""

    sample_count: int
    pre_resolution_mae: Decimal
    post_resolution_mae: Decimal
    mae_improvement: Decimal
    pre_review_minutes: Decimal
    post_review_minutes: Decimal
    review_minutes_saved: Decimal
    improved_accuracy: bool
    reduced_review_effort: bool

    def __post_init__(self) -> None:
        _check_int(self.sample_count, "sample_count", minimum=1)
        _check_finite(self.pre_resolution_mae, "pre_resolution_mae", non_negative=True)
        _check_finite(self.post_resolution_mae, "post_resolution_mae", non_negative=True)
        _check_finite(self.mae_improvement, "mae_improvement")
        _check_finite(self.pre_review_minutes, "pre_review_minutes", non_negative=True)
        _check_finite(self.post_review_minutes, "post_review_minutes", non_negative=True)
        _check_finite(self.review_minutes_saved, "review_minutes_saved")
        if not isinstance(self.improved_accuracy, bool) or not isinstance(
            self.reduced_review_effort, bool
        ):
            raise DisagreementAttributionError(
                "improved_accuracy and reduced_review_effort must be bool"
            )
        with localcontext(_CTX):
            if self.mae_improvement != self.pre_resolution_mae - self.post_resolution_mae:
                raise DisagreementAttributionError("mae_improvement mismatches pre/post MAE delta")
            if self.review_minutes_saved != self.pre_review_minutes - self.post_review_minutes:
                raise DisagreementAttributionError(
                    "review_minutes_saved mismatches pre/post minutes delta"
                )


def attribute_disagreement(
    submissions: Sequence[ModelSubmission],
    *,
    common_input_recomputer: Callable[[ModelSubmission, Mapping[str, Decimal]], Decimal],
    tolerance: Decimal = Decimal("0.0001"),
    min_matured_samples: int = 20,
    min_coverage: Decimal = Decimal("0.80"),
) -> DisagreementReport:
    """Diagnose disagreement causes after normalising units and recomputing on common inputs."""
    if len(submissions) < 2:
        raise DisagreementAttributionError("at least 2 model submissions are required")
    _check_finite(tolerance, "tolerance", non_negative=True)
    _check_int(min_matured_samples, "min_matured_samples", minimum=1)
    _check_finite(min_coverage, "min_coverage", non_negative=True)
    if min_coverage > ONE:
        raise DisagreementAttributionError("min_coverage cannot exceed 1")

    val_subs = [ModelSubmission.model_validate(s) for s in submissions]
    if len({s.model_id for s in val_subs}) != len(val_subs):
        raise DisagreementAttributionError("duplicate model_id in submissions")

    with localcontext(_CTX):
        # 1. Inspect weight aliases, shared origins, entity identity, unit scales, objectives.
        by_weights: dict[str, list[str]] = {}
        origin_refs: dict[str, set[tuple[str, str]]] = {}
        origin_norm_values: dict[str, list[Decimal]] = {}
        origin_sets_per_model: list[frozenset[str]] = []
        entities: set[str] = set()
        scales: set[UnitScale] = set()

        for sub in val_subs:
            by_weights.setdefault(sub.weights_sha256, []).append(sub.model_id)
            entities.add(sub.entity_id)
            model_origins: set[str] = set()
            for src in sub.sources:
                entities.add(src.entity_id)
                scales.add(src.unit_scale)
                origin_refs.setdefault(src.canonical_origin_id, set()).add(
                    (sub.model_id, src.source_id)
                )
                origin_norm_values.setdefault(src.canonical_origin_id, []).append(
                    src.normalised_value
                )
                model_origins.add(src.canonical_origin_id)
            origin_sets_per_model.append(frozenset(model_origins))

        shared_weights_groups = tuple(
            tuple(sorted(mids)) for mids in by_weights.values() if len(mids) > 1
        )
        shared_origin_ids = tuple(
            sorted(orig for orig, refs in origin_refs.items() if len(refs) > 1)
        )
        duplicated_source_evidence = bool(shared_origin_ids)

        # Build canonical normalised common_inputs per canonical_origin_id.
        common_inputs_dict: dict[str, Decimal] = {}
        conflicting_origin_values = False
        for orig_id, vals in sorted(origin_norm_values.items()):
            spread_o = max(vals) - min(vals)
            if spread_o > tolerance:
                conflicting_origin_values = True
            sorted_vals = sorted(vals)
            mid = len(sorted_vals) // 2
            if len(sorted_vals) % 2 == 1:
                common_inputs_dict[orig_id] = sorted_vals[mid]
            else:
                common_inputs_dict[orig_id] = (sorted_vals[mid - 1] + sorted_vals[mid]) / Decimal(2)
        common_inputs = MappingProxyType(common_inputs_dict)

        # 2. Recompute EVERY model on the exact same unit-normalised common inputs.
        reported_preds = {s.model_id: s.reported_prediction for s in val_subs}
        common_preds: dict[str, Decimal] = {}
        for sub in val_subs:
            recomputed = common_input_recomputer(sub, common_inputs)
            _check_finite(recomputed, f"common_input_recomputer({sub.model_id!r})")
            common_preds[sub.model_id] = recomputed

        reported_spread = max(reported_preds.values()) - min(reported_preds.values())
        common_spread = max(common_preds.values()) - min(common_preds.values())

        # Verify that identical weights_sha256 produce identical outputs on common inputs.
        for group_mids in shared_weights_groups:
            group_vals = [common_preds[m] for m in group_mids]
            if max(group_vals) - min(group_vals) > tolerance:
                raise DisagreementAttributionError(
                    f"models sharing weights_sha256 {group_mids!r} diverged on common inputs"
                )

        # 3. Classify origins rigorously.
        origins: list[DisagreementOrigin] = []
        distinct_source_selections = len(set(origin_sets_per_model)) > 1
        if distinct_source_selections or conflicting_origin_values:
            origins.append("source_selection")
        if len(entities) > 1:
            origins.append("entity_identity")
        if len(scales) > 1:
            origins.append("interpretation")
        if len({s.parameter_signature for s in val_subs}) > 1 and (
            reported_spread > tolerance or common_spread > tolerance
        ):
            origins.append("model_parameters")
        if len({s.objective_id for s in val_subs}) > 1 and (
            reported_spread > tolerance or common_spread > tolerance
        ):
            origins.append("objectives")

        still_diverges = common_spread > tolerance
        resolved_after_common = (reported_spread > tolerance) and (not still_diverges)
        if still_diverges:
            origins.append("genuine_prediction_difference")

        # 4. Chapter 30 maturity & coverage gated ensemble weights, deduplicated per weights_sha256
        #    so aliased identical weights cannot double-count their vote.
        eligible_subs = [
            s
            for s in val_subs
            if s.matured_sample_count >= min_matured_samples and s.coverage >= min_coverage
        ]
        ineligible_ids = tuple(sorted(s.model_id for s in val_subs if s not in eligible_subs))
        weights_out: dict[str, Decimal] = {s.model_id: ZERO for s in val_subs}
        if not eligible_subs:
            ensemble_eligible = False
            ensemble_pred: Decimal | None = None
        else:
            ensemble_eligible = True
            elig_by_weights: dict[str, list[ModelSubmission]] = {}
            for s in eligible_subs:
                elig_by_weights.setdefault(s.weights_sha256, []).append(s)
            n_clusters = len(elig_by_weights)
            for cluster in elig_by_weights.values():
                share = Fraction(1, n_clusters * len(cluster))
                for s in cluster:
                    weights_out[s.model_id] = Decimal(share.numerator) / Decimal(share.denominator)
            ensemble_pred = sum(
                (weights_out[s.model_id] * common_preds[s.model_id] for s in eligible_subs),
                ZERO,
            )

        if not origins:
            detail = "models agree within tolerance; shared dependencies and origins recorded"
        else:
            detail = (
                f"origins={','.join(origins)}; reported_spread={reported_spread:.4f}; "
                f"common_input_spread={common_spread:.4f}"
            )

    return DisagreementReport(
        submission_count=len(val_subs),
        entity_ids_seen=tuple(sorted(entities)),
        unit_scales_seen=tuple(sorted(scales)),
        reported_spread=reported_spread,
        common_input_spread=common_spread,
        reported_predictions=reported_preds,
        common_input_predictions=common_preds,
        origins=tuple(origins),
        shared_weights_groups=shared_weights_groups,
        shared_origin_ids=shared_origin_ids,
        duplicated_source_evidence=duplicated_source_evidence,
        resolved_after_common_inputs=resolved_after_common,
        genuine_judgement_disagreement=still_diverges,
        ensemble_eligible=ensemble_eligible,
        ensemble_prediction=ensemble_pred,
        ensemble_weights=weights_out,
        ineligible_for_ensemble_ids=ineligible_ids,
        detail=detail,
    )


def evaluate_disagreement_resolution(
    *,
    pre_resolution_abs_errors: Sequence[Decimal],
    post_resolution_abs_errors: Sequence[Decimal],
    pre_review_minutes: Decimal,
    post_review_minutes: Decimal,
) -> ResolutionImpactSummary:
    """Measure forecast calibration/MAE and reviewer-effort gains from disagreement resolution."""
    if not pre_resolution_abs_errors or len(pre_resolution_abs_errors) != len(
        post_resolution_abs_errors
    ):
        raise DisagreementAttributionError(
            "pre and post error sequences must be non-empty and match in length"
        )
    for e1, e2 in itertools.zip_longest(pre_resolution_abs_errors, post_resolution_abs_errors):
        _check_finite(e1, "pre_resolution_abs_error", non_negative=True)
        _check_finite(e2, "post_resolution_abs_error", non_negative=True)
    _check_finite(pre_review_minutes, "pre_review_minutes", non_negative=True)
    _check_finite(post_review_minutes, "post_review_minutes", non_negative=True)

    with localcontext(_CTX):
        n = Decimal(len(pre_resolution_abs_errors))
        pre_mae = sum(pre_resolution_abs_errors, ZERO) / n
        post_mae = sum(post_resolution_abs_errors, ZERO) / n
        mae_imp = pre_mae - post_mae
        mins_saved = pre_review_minutes - post_review_minutes

    return ResolutionImpactSummary(
        sample_count=len(pre_resolution_abs_errors),
        pre_resolution_mae=pre_mae,
        post_resolution_mae=post_mae,
        mae_improvement=mae_imp,
        pre_review_minutes=pre_review_minutes,
        post_review_minutes=post_review_minutes,
        review_minutes_saved=mins_saved,
        improved_accuracy=mae_imp > ZERO,
        reduced_review_effort=mins_saved > ZERO,
    )
