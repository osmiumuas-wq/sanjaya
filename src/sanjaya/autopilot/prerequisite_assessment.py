"""A77 continuous per-consumer prerequisite readiness assessment and gated resume."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]

PrerequisiteKind = Literal[
    "data_freshness",
    "completeness",
    "accepted_generation",
    "reconciliation",
    "source_rights",
    "model_scope",
    "calendar_validity",
    "clock_health",
    "workflow_ownership",
]
ScopeState = Literal["active", "degraded", "waiting_on_owner", "suspended"]


class PrerequisiteAssessmentError(ValueError):
    """Invalid consumer dependency reference or unverified scope resume attempt."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class DependencyStatusSnapshot(_Record):
    """Observed status for one prerequisite across freshness, rights, clock, or lineage."""

    dependency_id: Ref
    prerequisite_kind: PrerequisiteKind
    passed: StrictBool
    portfolio_wide_invariant: StrictBool = False
    waiting_on_owner: StrictBool = False
    degraded_only: StrictBool = False
    detail: Ref

    @model_validator(mode="after")
    def _validate_flags(self) -> Self:
        if self.passed and (self.waiting_on_owner or self.degraded_only):
            raise ValueError("passing dependency cannot simultaneously flag owner-wait or degraded")
        if self.portfolio_wide_invariant and (self.waiting_on_owner or self.degraded_only):
            raise ValueError("portfolio-wide invariant failure must trigger hard suspension")
        return self


class ConsumerScopeSpec(_Record):
    """Named operational/portfolio consumer bound to its exact required dependencies."""

    consumer_scope: Ref
    dependency_ids: tuple[Ref, ...] = Field(min_length=1)
    is_portfolio_path: StrictBool = False


@dataclass(frozen=True)
class ConsumerReadinessResult:
    """Computed state and failing dependency list for one consumer scope."""

    consumer_scope: str
    state: ScopeState
    all_dependencies_passed: bool
    failing_dependency_ids: tuple[str, ...]
    portfolio_invariant_triggered: bool
    resume_pending_explicit_clearance: bool


@dataclass(frozen=True)
class ReadinessAssessmentReport:
    """Event-triggered system readiness snapshot keyed by consumer scope."""

    assessed_at: datetime
    consumers: Mapping[str, ConsumerReadinessResult]
    suspended_scopes: tuple[str, ...]
    active_scopes: tuple[str, ...]
    waiting_on_owner_scopes: tuple[str, ...]
    degraded_scopes: tuple[str, ...]

    def __post_init__(self) -> None:
        frozen_c = dict(self.consumers)
        object.__setattr__(self, "consumers", MappingProxyType(frozen_c))
        object.__setattr__(self, "suspended_scopes", tuple(self.suspended_scopes))
        object.__setattr__(self, "active_scopes", tuple(self.active_scopes))
        object.__setattr__(self, "waiting_on_owner_scopes", tuple(self.waiting_on_owner_scopes))
        object.__setattr__(self, "degraded_scopes", tuple(self.degraded_scopes))


@dataclass(frozen=True)
class ScopeResumeRecord:
    """Audit record permitting a previously suspended scope to return active."""

    consumer_scope: str
    resumed_at: datetime
    reason: str
    verified_report_assessed_at: datetime


class ContinuousReadinessMonitor:
    """Evaluates per-consumer dependencies continuously and enforces gated suspension recovery."""

    def __init__(self) -> None:
        self._state_by_scope: dict[str, ScopeState] = {}
        self._last_report: ReadinessAssessmentReport | None = None
        self._resume_log: list[ScopeResumeRecord] = []

    @property
    def current_states(self) -> Mapping[str, ScopeState]:
        return MappingProxyType(dict(self._state_by_scope))

    @property
    def resume_log(self) -> tuple[ScopeResumeRecord, ...]:
        return tuple(self._resume_log)

    def assess(
        self,
        *,
        consumers: Sequence[ConsumerScopeSpec],
        dependencies: Sequence[DependencyStatusSnapshot],
        assessed_at: datetime,
    ) -> ReadinessAssessmentReport:
        """Compute readiness per consumer while holding suspended scopes until explicit resume."""
        if assessed_at.tzinfo is None or assessed_at.utcoffset() is None:
            raise PrerequisiteAssessmentError("assessed_at must be timezone-aware")
        if not consumers or not dependencies:
            raise PrerequisiteAssessmentError("consumers and dependencies cannot be empty")
        val_cons = [ConsumerScopeSpec.model_validate(c) for c in consumers]
        val_deps = [DependencyStatusSnapshot.model_validate(d) for d in dependencies]
        if len({c.consumer_scope for c in val_cons}) != len(val_cons):
            raise PrerequisiteAssessmentError("duplicate consumer_scope")
        if len({d.dependency_id for d in val_deps}) != len(val_deps):
            raise PrerequisiteAssessmentError("duplicate dependency_id")

        dep_map = {d.dependency_id: d for d in val_deps}
        portfolio_inv_failed = [
            d.dependency_id for d in val_deps if not d.passed and d.portfolio_wide_invariant
        ]

        results: dict[str, ConsumerReadinessResult] = {}
        for cons in val_cons:
            failing_ids: list[str] = []
            owner_wait = False
            degraded_only = False
            inv_triggered = False

            for dep_id in cons.dependency_ids:
                if dep_id not in dep_map:
                    raise PrerequisiteAssessmentError(
                        f"consumer {cons.consumer_scope!r} cites unknown dependency {dep_id!r}"
                    )
                dep = dep_map[dep_id]
                if not dep.passed:
                    failing_ids.append(dep.dependency_id)
                    if dep.waiting_on_owner:
                        owner_wait = True
                    elif dep.degraded_only:
                        degraded_only = True

            if cons.is_portfolio_path and portfolio_inv_failed:
                inv_triggered = True
                for pid in portfolio_inv_failed:
                    if pid not in failing_ids:
                        failing_ids.append(pid)

            all_passed = len(failing_ids) == 0
            was_suspended = self._state_by_scope.get(cons.consumer_scope) == "suspended"

            if not all_passed:
                if inv_triggered or (not owner_wait and not degraded_only):
                    state: ScopeState = "suspended"
                elif owner_wait:
                    state = "waiting_on_owner"
                else:
                    state = "degraded"
                resume_pending = False
            elif was_suspended:
                # Suspended scopes NEVER auto-resume silently: wait for explicit resume_scope()!
                state = "suspended"
                resume_pending = True
            else:
                state = "active"
                resume_pending = False

            self._state_by_scope[cons.consumer_scope] = state
            results[cons.consumer_scope] = ConsumerReadinessResult(
                consumer_scope=cons.consumer_scope,
                state=state,
                all_dependencies_passed=all_passed,
                failing_dependency_ids=tuple(sorted(failing_ids)),
                portfolio_invariant_triggered=inv_triggered,
                resume_pending_explicit_clearance=resume_pending,
            )

        report = ReadinessAssessmentReport(
            assessed_at=assessed_at.astimezone(UTC),
            consumers=results,
            suspended_scopes=tuple(sorted(k for k, v in results.items() if v.state == "suspended")),
            active_scopes=tuple(sorted(k for k, v in results.items() if v.state == "active")),
            waiting_on_owner_scopes=tuple(
                sorted(k for k, v in results.items() if v.state == "waiting_on_owner")
            ),
            degraded_scopes=tuple(sorted(k for k, v in results.items() if v.state == "degraded")),
        )
        self._last_report = report
        return report

    def resume_scope(
        self,
        consumer_scope: str,
        *,
        resumed_at: datetime,
        reason: str,
    ) -> ScopeResumeRecord:
        """Resume a suspended scope only after a fresh passing assessment and explicit reason."""
        clean_scope = consumer_scope.strip()
        clean_reason = reason.strip()
        if not clean_reason:
            raise PrerequisiteAssessmentError(
                "resuming a suspended scope requires a non-empty reason"
            )
        if resumed_at.tzinfo is None or resumed_at.utcoffset() is None:
            raise PrerequisiteAssessmentError("resumed_at must be timezone-aware")
        if self._last_report is None or clean_scope not in self._last_report.consumers:
            raise PrerequisiteAssessmentError(f"no current assessment for scope {clean_scope!r}")

        cons_res = self._last_report.consumers[clean_scope]
        if not cons_res.all_dependencies_passed:
            raise PrerequisiteAssessmentError(
                f"cannot resume {clean_scope!r}: dependencies still failing: "
                f"{cons_res.failing_dependency_ids!r}"
            )
        self._state_by_scope[clean_scope] = "active"
        rec = ScopeResumeRecord(
            consumer_scope=clean_scope,
            resumed_at=resumed_at.astimezone(UTC),
            reason=clean_reason,
            verified_report_assessed_at=self._last_report.assessed_at,
        )
        self._resume_log.append(rec)
        return rec
