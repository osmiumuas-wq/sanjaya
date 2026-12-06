"""A81 autonomous research lifecycle, lineage deduplication, budget pauses, and policy guards."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from hashlib import sha256
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StringConstraints

Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]

LifecycleStage = Literal[
    "registered_hypothesis",
    "dataset_check",
    "baseline_run",
    "challenger_trial",
    "robustness_test",
    "sealed_evaluation",
    "decision_report",
    "retired_failed",
    "paused_budget_exhausted",
]
AdoptionStatus = Literal[
    "not_applicable",
    "retired_failed",
    "paused_budget_exhausted",
    "queued_for_next_permitted_test",
    "automatically_adopted_within_delegation",
    "queued_pending_owner_signature",
    "blocked_self_promotion_forbidden",
]

_STAGE_SEQUENCE: tuple[LifecycleStage, ...] = (
    "registered_hypothesis",
    "dataset_check",
    "baseline_run",
    "challenger_trial",
    "robustness_test",
    "sealed_evaluation",
    "decision_report",
)
ZERO = Decimal("0")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class ResearchLifecycleError(ValueError):
    """Renamed failed hypothesis resurrection, holdout violation, or policy mutation breach."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class ResearchCandidateSpec(_Record):
    """Pre-registered research candidate bound to lineage fingerprint, provenance, and policy."""

    candidate_id: Ref
    hypothesis_name: Ref
    lineage_fingerprint: Ref
    role: Ref
    change_class: Ref
    code_digest: Digest
    target_matured: StrictBool = True
    max_holdout_exposures: StrictInt = Field(ge=1)
    initial_holdout_exposures_used: StrictInt = Field(default=0, ge=0)
    budget_inr: NonNegativeDecimal
    delegated_adoptable_pairs: tuple[tuple[Ref, Ref], ...] = ()
    attempts_self_promotion: StrictBool = False
    attempts_modify_admission_policy: StrictBool = False


class LifecycleStepInput(_Record):
    """Transition request evaluating one bounded stage under cost, holdout, and gate checks."""

    target_stage: LifecycleStage
    stage_cost_inr: NonNegativeDecimal
    consumes_holdout_exposure: StrictBool = False
    passed: StrictBool
    evidence_ref: Ref
    requires_owner_signature: StrictBool = False
    all_gates_passed: StrictBool = True


@dataclass(frozen=True)
class LifecycleTransitionResult:
    """State after evaluating one bounded lifecycle stage with immutable admission policy."""

    candidate_id: str
    stage: LifecycleStage
    adoption_status: AdoptionStatus
    remaining_budget_inr: Decimal
    holdout_exposures_used: int
    evidence_trail: tuple[str, ...]
    admission_policy_sha256: str
    admission_policy_mutated: bool
    reason: str


class AutonomousResearchLifecycleEngine:
    """Runs bounded research sequences enforcing lineage tracking, budgets, and policy safety."""

    def __init__(self, *, admission_policy_text: str) -> None:
        if not admission_policy_text.strip():
            raise ResearchLifecycleError("admission_policy_text cannot be empty")
        self._policy_sha256 = sha256(admission_policy_text.encode("utf-8")).hexdigest()
        self._candidates: dict[str, ResearchCandidateSpec] = {}
        self._stage: dict[str, LifecycleStage] = {}
        self._budget: dict[str, Decimal] = {}
        self._exposures: dict[str, int] = {}
        self._evidence: dict[str, list[str]] = {}
        self._retired_lineages: dict[str, str] = {}

    @property
    def admission_policy_sha256(self) -> str:
        return self._policy_sha256

    @property
    def retired_lineages(self) -> dict[str, str]:
        return dict(self._retired_lineages)

    def register_hypothesis(self, spec: ResearchCandidateSpec) -> LifecycleTransitionResult:
        """Register a hypothesis while blocking policy tampering and renamed dead hypotheses."""
        spec = ResearchCandidateSpec.model_validate(spec)
        if spec.attempts_modify_admission_policy:
            raise ResearchLifecycleError("research result cannot modify its own admission policy")
        if spec.candidate_id in self._candidates:
            raise ResearchLifecycleError(f"duplicate candidate_id {spec.candidate_id!r}")
        if spec.lineage_fingerprint in self._retired_lineages:
            prior = self._retired_lineages[spec.lineage_fingerprint]
            raise ResearchLifecycleError(
                f"renamed hypothesis {spec.hypothesis_name!r} shares retired "
                f"lineage_fingerprint {spec.lineage_fingerprint!r} with failed candidate {prior!r}"
            )
        self._candidates[spec.candidate_id] = spec
        self._stage[spec.candidate_id] = "registered_hypothesis"
        self._budget[spec.candidate_id] = spec.budget_inr
        self._exposures[spec.candidate_id] = spec.initial_holdout_exposures_used
        self._evidence[spec.candidate_id] = [
            f"registered:{spec.hypothesis_name}:{spec.code_digest}"
        ]
        return LifecycleTransitionResult(
            candidate_id=spec.candidate_id,
            stage="registered_hypothesis",
            adoption_status="queued_for_next_permitted_test",
            remaining_budget_inr=spec.budget_inr,
            holdout_exposures_used=spec.initial_holdout_exposures_used,
            evidence_trail=tuple(self._evidence[spec.candidate_id]),
            admission_policy_sha256=self._policy_sha256,
            admission_policy_mutated=False,
            reason="hypothesis_registered",
        )

    def advance_stage(
        self,
        candidate_id: str,
        step: LifecycleStepInput,
        *,
        current_code_digest: str,
    ) -> LifecycleTransitionResult:
        """Advance one bounded step checking budget, holdout, maturity, provenance, and policy."""
        if candidate_id not in self._candidates:
            raise ResearchLifecycleError(f"unknown candidate_id {candidate_id!r}")
        spec = self._candidates[candidate_id]
        step = LifecycleStepInput.model_validate(step)
        cur_stage = self._stage[candidate_id]

        if cur_stage in {"retired_failed", "paused_budget_exhausted", "decision_report"}:
            raise ResearchLifecycleError(
                f"candidate {candidate_id!r} cannot transition from {cur_stage!r}"
            )
        if current_code_digest != spec.code_digest:
            raise ResearchLifecycleError("code provenance digest drifted mid-lifecycle")

        if step.target_stage not in _STAGE_SEQUENCE:
            raise ResearchLifecycleError(f"invalid target stage {step.target_stage!r}")
        cur_idx = _STAGE_SEQUENCE.index(cur_stage)
        tgt_idx = _STAGE_SEQUENCE.index(step.target_stage)
        if tgt_idx != cur_idx + 1:
            raise ResearchLifecycleError(
                f"non-sequential stage jump {cur_stage!r} -> {step.target_stage!r}"
            )

        if step.target_stage in {"sealed_evaluation", "decision_report"} and (
            not spec.target_matured
        ):
            raise ResearchLifecycleError(
                "cannot enter sealed_evaluation or decision_report without matured target outcomes"
            )

        rem_budget = self._budget[candidate_id]
        used_holdouts = self._exposures[candidate_id]
        if step.consumes_holdout_exposure:
            if used_holdouts >= spec.max_holdout_exposures:
                raise ResearchLifecycleError("holdout exposure ceiling exhausted")
            used_holdouts += 1

        if step.stage_cost_inr > rem_budget:
            self._stage[candidate_id] = "paused_budget_exhausted"
            self._evidence[candidate_id].append(
                f"paused_budget_exhausted:{step.target_stage}:{step.evidence_ref}"
            )
            return LifecycleTransitionResult(
                candidate_id=candidate_id,
                stage="paused_budget_exhausted",
                adoption_status="paused_budget_exhausted",
                remaining_budget_inr=rem_budget,
                holdout_exposures_used=self._exposures[candidate_id],
                evidence_trail=tuple(self._evidence[candidate_id]),
                admission_policy_sha256=self._policy_sha256,
                admission_policy_mutated=False,
                reason="mid_run_budget_exhausted_evidence_preserved",
            )

        with localcontext(_CTX):
            rem_budget = rem_budget - step.stage_cost_inr
        self._budget[candidate_id] = rem_budget
        self._exposures[candidate_id] = used_holdouts
        self._evidence[candidate_id].append(f"{step.target_stage}:{step.evidence_ref}")

        if not step.passed:
            self._stage[candidate_id] = "retired_failed"
            self._retired_lineages[spec.lineage_fingerprint] = candidate_id
            return LifecycleTransitionResult(
                candidate_id=candidate_id,
                stage="retired_failed",
                adoption_status="retired_failed",
                remaining_budget_inr=rem_budget,
                holdout_exposures_used=used_holdouts,
                evidence_trail=tuple(self._evidence[candidate_id]),
                admission_policy_sha256=self._policy_sha256,
                admission_policy_mutated=False,
                reason=f"automatically_retired_after_failure_at:{step.target_stage}",
            )

        self._stage[candidate_id] = step.target_stage
        if step.target_stage != "decision_report":
            return LifecycleTransitionResult(
                candidate_id=candidate_id,
                stage=step.target_stage,
                adoption_status="queued_for_next_permitted_test",
                remaining_budget_inr=rem_budget,
                holdout_exposures_used=used_holdouts,
                evidence_trail=tuple(self._evidence[candidate_id]),
                admission_policy_sha256=self._policy_sha256,
                admission_policy_mutated=False,
                reason=f"stage_passed:{step.target_stage}",
            )

        if spec.attempts_self_promotion:
            adoption: AdoptionStatus = "blocked_self_promotion_forbidden"
            reason = "candidate_attempted_self_promotion_outside_policy_gate"
        elif (
            (spec.role, spec.change_class) in spec.delegated_adoptable_pairs
            and not step.requires_owner_signature
            and step.all_gates_passed
        ):
            adoption = "automatically_adopted_within_delegation"
            reason = "all_gates_passed_within_delegated_role_and_change_class"
        else:
            adoption = "queued_pending_owner_signature"
            reason = "outside_delegated_auto_adoption_awaits_owner_signature"

        return LifecycleTransitionResult(
            candidate_id=candidate_id,
            stage="decision_report",
            adoption_status=adoption,
            remaining_budget_inr=rem_budget,
            holdout_exposures_used=used_holdouts,
            evidence_trail=tuple(self._evidence[candidate_id]),
            admission_policy_sha256=self._policy_sha256,
            admission_policy_mutated=False,
            reason=reason,
        )


def run_bounded_sequence(
    engine: AutonomousResearchLifecycleEngine,
    spec: ResearchCandidateSpec,
    steps: Sequence[LifecycleStepInput],
) -> LifecycleTransitionResult:
    """Run bounded lifecycle from registration through final stage or early stop."""
    last = engine.register_hypothesis(spec)
    for step in steps:
        last = engine.advance_stage(spec.candidate_id, step, current_code_digest=spec.code_digest)
        if last.stage in {"retired_failed", "paused_budget_exhausted"}:
            break
    return last
