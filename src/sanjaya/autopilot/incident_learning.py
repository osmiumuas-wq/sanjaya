"""A83 incident learning, root-cause clustering, and release-controlled remediation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from types import MappingProxyType
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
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
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]

VerificationStatus = Literal["unverified_proposal", "verified_passed", "verified_failed"]

ZERO = Decimal("0")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class IncidentLearningError(ValueError):
    """Duplicate incident, invalid workload denominator, or unverified uncertainty resolution."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class OperationalIncident(_Record):
    """Auditable incident entry linking surface message, root cause, recovery cost, and traces."""

    incident_id: Ref
    failure_family: Ref
    root_cause_signature: Ref
    surface_message: Ref
    workload_units: PositiveDecimal
    recovery_cost_inr: NonNegativeDecimal
    recovery_succeeded: StrictBool
    trace_id: Ref
    input_snapshot_id: Ref
    policy_decision_id: Ref
    fault_fixture_id: Ref
    occurred_at: Clock


@dataclass(frozen=True)
class ChangeImpactRemediationProposal:
    """Registered change-impact experiment retaining uncertainty until verification passes."""

    proposal_id: str
    failure_family: str
    root_cause_signature: str
    change_impact_experiment_id: str
    regression_fixture_id: str
    uncertainty_resolved: bool
    verification_status: VerificationStatus
    cited_incident_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.uncertainty_resolved and self.verification_status != "verified_passed":
            raise IncidentLearningError(
                "remediation proposal retains uncertainty until verification passes"
            )
        object.__setattr__(self, "cited_incident_ids", tuple(self.cited_incident_ids))


@dataclass(frozen=True)
class PostMortemReport:
    """Root-cause cluster post-mortem citing traces, snapshots, policy decisions, and fixtures."""

    cluster_id: str
    failure_family: str
    root_cause_signature: str
    incident_ids: tuple[str, ...]
    distinct_surface_messages: tuple[str, ...]
    cited_trace_ids: tuple[str, ...]
    cited_snapshot_ids: tuple[str, ...]
    cited_policy_decision_ids: tuple[str, ...]
    cited_fault_fixture_ids: tuple[str, ...]
    total_recovery_cost_inr: Decimal
    recovery_success_rate: Decimal
    remediation_proposal: ChangeImpactRemediationProposal


@dataclass(frozen=True)
class FailureFamilyMetrics:
    """Per-family recurrence count, recovery success rate, and total recovery cost."""

    failure_family: str
    incident_count: int
    distinct_root_causes: int
    recovery_success_rate: Decimal
    total_recovery_cost_inr: Decimal


@dataclass(frozen=True)
class IncidentLearningSummary:
    """System-wide incident learning rollup across clusters and failure families."""

    total_incidents: int
    cluster_count: int
    repeat_incidents_count: int
    total_workload_units: Decimal
    repeat_incident_rate_per_workload_unit: Decimal
    incidents_per_workload_unit: Decimal
    total_recovery_cost_inr: Decimal
    post_mortems: Mapping[str, PostMortemReport]
    family_metrics: Mapping[str, FailureFamilyMetrics]

    def __post_init__(self) -> None:
        object.__setattr__(self, "post_mortems", MappingProxyType(dict(self.post_mortems)))
        object.__setattr__(self, "family_metrics", MappingProxyType(dict(self.family_metrics)))


def analyse_operational_incidents(
    incidents: Sequence[OperationalIncident],
    *,
    total_workload_units: Decimal | None = None,
) -> IncidentLearningSummary:
    """Cluster strictly by root cause without collapsing distinct causes behind matching logs."""
    if not incidents:
        raise IncidentLearningError("incidents cannot be empty")
    val_inc = [OperationalIncident.model_validate(i) for i in incidents]
    if len({i.incident_id for i in val_inc}) != len(val_inc):
        raise IncidentLearningError("duplicate incident_id")

    if total_workload_units is not None and (
        not isinstance(total_workload_units, Decimal)
        or not total_workload_units.is_finite()
        or total_workload_units <= ZERO
    ):
        raise IncidentLearningError("total_workload_units must be positive Decimal")

    by_cluster: dict[tuple[str, str], list[OperationalIncident]] = {}
    by_family: dict[str, list[OperationalIncident]] = {}
    for inc in val_inc:
        by_cluster.setdefault((inc.failure_family, inc.root_cause_signature), []).append(inc)
        by_family.setdefault(inc.failure_family, []).append(inc)

    post_mortems: dict[str, PostMortemReport] = {}
    fam_metrics: dict[str, FailureFamilyMetrics] = {}

    with localcontext(_CTX):
        workload = (
            total_workload_units
            if total_workload_units is not None
            else sum((i.workload_units for i in val_inc), ZERO)
        )
        for idx, ((fam, root_sig), group) in enumerate(sorted(by_cluster.items()), start=1):
            cluster_id = f"cluster-{idx:03d}"
            succ_n = sum(1 for g in group if g.recovery_succeeded)
            cost_sum = sum((g.recovery_cost_inr for g in group), ZERO)
            succ_rate = Decimal(succ_n) / Decimal(len(group))
            prop = ChangeImpactRemediationProposal(
                proposal_id=f"rem-{cluster_id}",
                failure_family=fam,
                root_cause_signature=root_sig,
                change_impact_experiment_id=f"exp-{cluster_id}",
                regression_fixture_id=f"regfix-{group[0].fault_fixture_id}",
                uncertainty_resolved=False,
                verification_status="unverified_proposal",
                cited_incident_ids=tuple(g.incident_id for g in group),
            )
            post_mortems[root_sig] = PostMortemReport(
                cluster_id=cluster_id,
                failure_family=fam,
                root_cause_signature=root_sig,
                incident_ids=tuple(g.incident_id for g in group),
                distinct_surface_messages=tuple(sorted({g.surface_message for g in group})),
                cited_trace_ids=tuple(sorted({g.trace_id for g in group})),
                cited_snapshot_ids=tuple(sorted({g.input_snapshot_id for g in group})),
                cited_policy_decision_ids=tuple(sorted({g.policy_decision_id for g in group})),
                cited_fault_fixture_ids=tuple(sorted({g.fault_fixture_id for g in group})),
                total_recovery_cost_inr=cost_sum,
                recovery_success_rate=succ_rate,
                remediation_proposal=prop,
            )

        for fam, group in sorted(by_family.items()):
            succ_n = sum(1 for g in group if g.recovery_succeeded)
            cost_sum = sum((g.recovery_cost_inr for g in group), ZERO)
            distinct_roots = len({g.root_cause_signature for g in group})
            fam_metrics[fam] = FailureFamilyMetrics(
                failure_family=fam,
                incident_count=len(group),
                distinct_root_causes=distinct_roots,
                recovery_success_rate=Decimal(succ_n) / Decimal(len(group)),
                total_recovery_cost_inr=cost_sum,
            )

        repeat_n = len(val_inc) - len(by_cluster)
        repeat_rate = Decimal(repeat_n) / workload
        inc_rate = Decimal(len(val_inc)) / workload
        total_cost = sum((i.recovery_cost_inr for i in val_inc), ZERO)

    return IncidentLearningSummary(
        total_incidents=len(val_inc),
        cluster_count=len(by_cluster),
        repeat_incidents_count=repeat_n,
        total_workload_units=workload,
        repeat_incident_rate_per_workload_unit=repeat_rate,
        incidents_per_workload_unit=inc_rate,
        total_recovery_cost_inr=total_cost,
        post_mortems=post_mortems,
        family_metrics=fam_metrics,
    )


def verify_remediation_proposal(
    proposal: ChangeImpactRemediationProposal,
    *,
    change_impact_gate_passed: bool,
) -> ChangeImpactRemediationProposal:
    """Resolve remediation uncertainty only after paired change-impact verification passes."""
    if not isinstance(change_impact_gate_passed, bool):
        raise IncidentLearningError("change_impact_gate_passed must be bool")
    if change_impact_gate_passed:
        return ChangeImpactRemediationProposal(
            proposal_id=proposal.proposal_id,
            failure_family=proposal.failure_family,
            root_cause_signature=proposal.root_cause_signature,
            change_impact_experiment_id=proposal.change_impact_experiment_id,
            regression_fixture_id=proposal.regression_fixture_id,
            uncertainty_resolved=True,
            verification_status="verified_passed",
            cited_incident_ids=proposal.cited_incident_ids,
        )
    return ChangeImpactRemediationProposal(
        proposal_id=proposal.proposal_id,
        failure_family=proposal.failure_family,
        root_cause_signature=proposal.root_cause_signature,
        change_impact_experiment_id=proposal.change_impact_experiment_id,
        regression_fixture_id=proposal.regression_fixture_id,
        uncertainty_resolved=False,
        verification_status="verified_failed",
        cited_incident_ids=proposal.cited_incident_ids,
    )
