"""A78 verified recovery catalogue, isolated restore verification, rollback, and retry limits."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]

RecoveryOutcome = Literal[
    "recovered",
    "rejected_incorrect_diagnosis",
    "blocked_missing_isolated_restore",
    "routed_to_versioned_release_proposal",
    "rolled_back_worsened_health",
    "failed_retry_available",
    "failed_retry_ceiling_suspended",
]
_FORBIDDEN_ORDER_TOKENS: tuple[str, ...] = (
    "place_order",
    "cancel_order",
    "modify_order",
    "broker_login",
    "order_recovery",
)


class RecoveryCatalogueError(ValueError):
    """Unknown recovery spec, malformed health input, or non-finite resource metric."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class RecoveryActionSpec(_Record):
    """Reviewed executable runbook entry declaring evidence, preconditions, and rollback."""

    action_id: Ref
    failure_class: Ref
    installed: StrictBool
    reviewed: StrictBool
    is_novel_code_fix: StrictBool = False
    required_diagnosis_evidence: tuple[Ref, ...] = Field(min_length=1)
    preconditions: tuple[Ref, ...] = Field(min_length=1)
    effects_summary: Ref
    max_budget_inr: NonNegativeDecimal
    retry_limit: StrictInt = Field(ge=1)
    expected_recovery_signal: Ref
    rollback_action: Ref
    isolated_restore_first: StrictBool = True

    @model_validator(mode="after")
    def _validate_boundary_and_review(self) -> Self:
        combined = f"{self.action_id} {self.failure_class} {self.effects_summary}".lower()
        for tok in _FORBIDDEN_ORDER_TOKENS:
            if tok in combined:
                raise ValueError(
                    "order execution recovery stays inside the execution service state machine"
                )
        return self


@dataclass(frozen=True)
class RecoveryAttemptVerdict:
    """Outcome of attempting a recovery action with rollback and retry-ceiling guards."""

    action_id: str
    scope: str
    executed: bool
    outcome: RecoveryOutcome
    rollback_triggered: bool
    rollback_action_used: str | None
    release_proposal_created: bool
    scope_suspended: bool
    incident_raised: bool
    attempt_count_for_scope: int
    reason: str


class VerifiedRecoveryCatalogue:
    """Executes only installed reviewed recovery actions under evidence, restore, and retry caps."""

    def __init__(self, actions: Sequence[RecoveryActionSpec]) -> None:
        val = [RecoveryActionSpec.model_validate(a) for a in actions]
        if not val or len({a.action_id for a in val}) != len(val):
            raise RecoveryCatalogueError("actions must be non-empty with unique action_id")
        self._actions = {a.action_id: a for a in val}
        self._failure_counts: dict[tuple[str, str], int] = {}
        self._suspended_scopes: set[str] = set()
        self._incidents: list[str] = []

    @property
    def suspended_scopes(self) -> frozenset[str]:
        return frozenset(self._suspended_scopes)

    @property
    def incidents(self) -> tuple[str, ...]:
        return tuple(self._incidents)

    def attempt_recovery(
        self,
        action_id: str,
        *,
        scope: str,
        observed_evidence: Sequence[str],
        preconditions_satisfied: bool,
        isolated_restore_verified: bool,
        fenced_worker_active: bool,
        health_before_score: Decimal,
        health_after_score: Decimal,
        expected_signal_observed: bool,
    ) -> RecoveryAttemptVerdict:
        """Validate evidence, run isolated restore, apply cutover, and enforce rollback/retries."""
        if action_id not in self._actions:
            raise RecoveryCatalogueError(f"unknown recovery action_id {action_id!r}")
        clean_scope = scope.strip()
        if not clean_scope:
            raise RecoveryCatalogueError("scope cannot be empty")
        if not health_before_score.is_finite() or not health_after_score.is_finite():
            raise RecoveryCatalogueError("health scores must be finite Decimals")

        spec = self._actions[action_id]
        key = (clean_scope, spec.action_id)
        prior_fails = self._failure_counts.get(key, 0)

        # Novel code fixes or unreviewed/uninstalled entries route strictly to release proposals.
        if spec.is_novel_code_fix or not spec.installed or not spec.reviewed:
            return RecoveryAttemptVerdict(
                action_id=spec.action_id,
                scope=clean_scope,
                executed=False,
                outcome="routed_to_versioned_release_proposal",
                rollback_triggered=False,
                rollback_action_used=None,
                release_proposal_created=True,
                scope_suspended=clean_scope in self._suspended_scopes,
                incident_raised=False,
                attempt_count_for_scope=prior_fails,
                reason="novel_or_unreviewed_fix_must_follow_versioned_release_process",
            )

        observed_set = {e.strip() for e in observed_evidence}
        missing_ev = sorted(set(spec.required_diagnosis_evidence) - observed_set)
        if missing_ev or not preconditions_satisfied:
            miss_desc = ",".join(missing_ev) or "preconditions"
            return RecoveryAttemptVerdict(
                action_id=spec.action_id,
                scope=clean_scope,
                executed=False,
                outcome="rejected_incorrect_diagnosis",
                rollback_triggered=False,
                rollback_action_used=None,
                release_proposal_created=False,
                scope_suspended=clean_scope in self._suspended_scopes,
                incident_raised=False,
                attempt_count_for_scope=prior_fails,
                reason=f"incorrect_or_incomplete_diagnosis:{miss_desc}",
            )

        if spec.isolated_restore_first and (
            not isolated_restore_verified or not fenced_worker_active
        ):
            return RecoveryAttemptVerdict(
                action_id=spec.action_id,
                scope=clean_scope,
                executed=False,
                outcome="blocked_missing_isolated_restore",
                rollback_triggered=False,
                rollback_action_used=None,
                release_proposal_created=False,
                scope_suspended=clean_scope in self._suspended_scopes,
                incident_raised=False,
                attempt_count_for_scope=prior_fails,
                reason="cutover_requires_verified_isolated_restore_and_fenced_worker",
            )

        # Health regression triggers immediate rollback, scope suspension, and incident!
        if health_after_score < health_before_score:
            self._failure_counts[key] = prior_fails + 1
            self._suspended_scopes.add(clean_scope)
            self._incidents.append(f"worsened_health:{clean_scope}:{spec.action_id}")
            return RecoveryAttemptVerdict(
                action_id=spec.action_id,
                scope=clean_scope,
                executed=True,
                outcome="rolled_back_worsened_health",
                rollback_triggered=True,
                rollback_action_used=spec.rollback_action,
                release_proposal_created=False,
                scope_suspended=True,
                incident_raised=True,
                attempt_count_for_scope=prior_fails + 1,
                reason="recovery_worsened_health_rolled_back_and_suspended",
            )

        if expected_signal_observed:
            self._failure_counts[key] = 0
            return RecoveryAttemptVerdict(
                action_id=spec.action_id,
                scope=clean_scope,
                executed=True,
                outcome="recovered",
                rollback_triggered=False,
                rollback_action_used=None,
                release_proposal_created=False,
                scope_suspended=False,
                incident_raised=False,
                attempt_count_for_scope=prior_fails + 1,
                reason="expected_recovery_signal_verified",
            )

        new_fails = prior_fails + 1
        self._failure_counts[key] = new_fails
        if new_fails >= spec.retry_limit:
            self._suspended_scopes.add(clean_scope)
            self._incidents.append(f"retry_ceiling:{clean_scope}:{spec.action_id}")
            return RecoveryAttemptVerdict(
                action_id=spec.action_id,
                scope=clean_scope,
                executed=True,
                outcome="failed_retry_ceiling_suspended",
                rollback_triggered=False,
                rollback_action_used=None,
                release_proposal_created=False,
                scope_suspended=True,
                incident_raised=True,
                attempt_count_for_scope=new_fails,
                reason="retry_ceiling_reached_scope_suspended_and_incident_raised",
            )

        return RecoveryAttemptVerdict(
            action_id=spec.action_id,
            scope=clean_scope,
            executed=True,
            outcome="failed_retry_available",
            rollback_triggered=False,
            rollback_action_used=None,
            release_proposal_created=False,
            scope_suspended=False,
            incident_raised=False,
            attempt_count_for_scope=new_fails,
            reason="recovery_signal_absent_retry_remaining",
        )
