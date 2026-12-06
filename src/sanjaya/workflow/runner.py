"""Deterministic workflow runner with code-evaluated gates and audit logging (Ch. 13.4)."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, StringConstraints

from sanjaya.agents.committee import (
    CommitteeLens,
    LensSubmission,
    ThesisCard,
    synthesise_thesis_card,
)
from sanjaya.engines.accounting import OwnerEarningsEstimate
from sanjaya.engines.scenario_intangibles import ScenarioSeparationReport
from sanjaya.ingest.exchange.eod import IST
from sanjaya.ledger.audit import AuditLog
from sanjaya.risk.models import KernelConfig, OrderStateSnapshot, ProposedOrderTransition
from sanjaya.risk.two_key import TwoKeyDecision, TwoKeyRiskKernel
from sanjaya.tape.microstructure import TapeAnalysis, TapeSnapshot, analyse_tape_snapshot
from sanjaya.value.value_card import ValueCard, ValueCardInput, build_value_card

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
CleanStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]


class WorkflowError(ValueError):
    """Raised when a workflow specification is empty, duplicated, or malformed."""


@dataclass(frozen=True)
class WorkflowStepSpec:
    """Single workflow step pairing a deterministic callable with an optional code gate."""

    name: str
    skill_id: str
    execute: Callable[[Mapping[str, Any]], Any]
    gate: Callable[[Any], bool] | None = None
    gate_description: str = ""


class WorkflowStepResult(BaseModel):
    """Recorded execution and code-gate evaluation outcome for one workflow step."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    step_name: CleanStr
    skill_id: CleanStr
    status: Literal["passed", "blocked_by_gate", "failed"]
    gate_passed: bool
    detail: str


class WorkflowRunReport(BaseModel):
    """Immutable workflow run report bound to an AuditLog tip hash."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    workflow_name: CleanStr
    as_of: Clock
    status: Literal["completed", "stopped_at_gate", "failed"]
    halted_at_step: str | None = None
    steps_executed: tuple[WorkflowStepResult, ...]
    steps_skipped: tuple[str, ...]
    audit_tip_hash: str
    is_investment_advice: Literal[False] = False


@dataclass(frozen=True)
class NightlyAllocationOutcome:
    """End-to-end deterministic trace and typed artefacts for ``nightly-allocation``."""

    report: WorkflowRunReport
    value_card: ValueCard | None
    thesis_card: ThesisCard | None
    tape_analysis: TapeAnalysis | None
    risk_decision: TwoKeyDecision | None
    audit_log: AuditLog


class WorkflowRunner:
    """Executes steps sequentially and evaluates every gate strictly in Python code."""

    def run(
        self,
        workflow_name: str,
        as_of: datetime,
        steps: Sequence[WorkflowStepSpec],
        *,
        initial_context: Mapping[str, Any] | None = None,
        audit_log: AuditLog | None = None,
    ) -> WorkflowRunReport:
        """Execute ``steps`` sequentially, returning a typed report with audit tip hash."""
        report, _ = self.run_with_outputs(
            workflow_name=workflow_name,
            as_of=as_of,
            steps=steps,
            initial_context=initial_context,
            audit_log=audit_log,
        )
        return report

    def run_with_outputs(
        self,
        workflow_name: str,
        as_of: datetime,
        steps: Sequence[WorkflowStepSpec],
        *,
        initial_context: Mapping[str, Any] | None = None,
        audit_log: AuditLog | None = None,
    ) -> tuple[WorkflowRunReport, dict[str, Any]]:
        """Execute ``steps`` and return both the WorkflowRunReport and typed step outputs."""
        clean_name = workflow_name.strip()
        if not clean_name:
            raise WorkflowError("workflow_name must not be blank")
        if as_of.tzinfo is None or as_of.utcoffset() is None:
            raise WorkflowError("as_of must be timezone-aware")
        if not steps:
            raise WorkflowError("steps must contain at least one WorkflowStepSpec")

        seen_names: set[str] = set()
        for step in steps:
            s_name = step.name.strip()
            if not s_name or not step.skill_id.strip():
                raise WorkflowError("every step requires non-blank name and skill_id")
            if s_name in seen_names:
                raise WorkflowError(f"duplicate workflow step name {s_name!r}")
            seen_names.add(s_name)

        as_of_utc = as_of.astimezone(UTC)
        log = audit_log if audit_log is not None else AuditLog()
        context: dict[str, Any] = dict(initial_context) if initial_context is not None else {}
        outputs: dict[str, Any] = {}
        executed: list[WorkflowStepResult] = []
        skipped: list[str] = []
        status: Literal["completed", "stopped_at_gate", "failed"] = "completed"
        halted_at: str | None = None

        for idx, step in enumerate(steps):
            try:
                result_obj = step.execute(MappingProxyType(dict(context)))
            except Exception as error:
                detail = f"{type(error).__name__}: {error}"
                executed.append(
                    WorkflowStepResult(
                        step_name=step.name,
                        skill_id=step.skill_id,
                        status="failed",
                        gate_passed=False,
                        detail=detail,
                    )
                )
                log.append(
                    "workflow.runner",
                    f"workflow.{clean_name}.step_failed",
                    {
                        "workflow": clean_name,
                        "step": step.name,
                        "skill_id": step.skill_id,
                        "detail": detail,
                    },
                    at=as_of_utc,
                )
                status = "failed"
                halted_at = step.name
                skipped = [later.name for later in steps[idx + 1 :]]
                break

            outputs[step.name] = result_obj
            context[step.name] = result_obj

            if step.gate is None:
                gate_passed = True
                gate_detail = "no code gate attached"
            else:
                try:
                    raw_gate = step.gate(result_obj)
                    if not isinstance(raw_gate, bool):
                        raise WorkflowError(
                            f"gate for step {step.name!r} returned {type(raw_gate).__name__}, "
                            "expected bool"
                        )
                    gate_passed = raw_gate
                    gate_detail = step.gate_description or (
                        "code gate passed" if gate_passed else "code gate blocked continuation"
                    )
                except Exception as error:
                    detail = f"gate error ({type(error).__name__}): {error}"
                    executed.append(
                        WorkflowStepResult(
                            step_name=step.name,
                            skill_id=step.skill_id,
                            status="failed",
                            gate_passed=False,
                            detail=detail,
                        )
                    )
                    log.append(
                        "workflow.runner",
                        f"workflow.{clean_name}.gate_failed",
                        {
                            "workflow": clean_name,
                            "step": step.name,
                            "skill_id": step.skill_id,
                            "detail": detail,
                        },
                        at=as_of_utc,
                    )
                    status = "failed"
                    halted_at = step.name
                    skipped = [later.name for later in steps[idx + 1 :]]
                    break

            if not gate_passed:
                executed.append(
                    WorkflowStepResult(
                        step_name=step.name,
                        skill_id=step.skill_id,
                        status="blocked_by_gate",
                        gate_passed=False,
                        detail=gate_detail,
                    )
                )
                log.append(
                    "workflow.runner",
                    f"workflow.{clean_name}.gate_blocked",
                    {
                        "workflow": clean_name,
                        "step": step.name,
                        "skill_id": step.skill_id,
                        "gate_passed": False,
                        "detail": gate_detail,
                    },
                    at=as_of_utc,
                )
                status = "stopped_at_gate"
                halted_at = step.name
                skipped = [later.name for later in steps[idx + 1 :]]
                break

            executed.append(
                WorkflowStepResult(
                    step_name=step.name,
                    skill_id=step.skill_id,
                    status="passed",
                    gate_passed=True,
                    detail=gate_detail,
                )
            )
            log.append(
                "workflow.runner",
                f"workflow.{clean_name}.step_passed",
                {
                    "workflow": clean_name,
                    "step": step.name,
                    "skill_id": step.skill_id,
                    "gate_passed": True,
                    "detail": gate_detail,
                },
                at=as_of_utc,
            )

        report = WorkflowRunReport(
            workflow_name=clean_name,
            as_of=as_of_utc,
            status=status,
            halted_at_step=halted_at,
            steps_executed=tuple(executed),
            steps_skipped=tuple(skipped),
            audit_tip_hash=log.tip_hash,
        )
        return report, outputs


def run_nightly_allocation_pipeline(
    *,
    as_of: datetime,
    value_card_input: ValueCardInput,
    owner_earnings: OwnerEarningsEstimate | None = None,
    scenario_report: ScenarioSeparationReport | None = None,
    submissions: Sequence[LensSubmission],
    snapshot_digest: str,
    lens_weights: Mapping[CommitteeLens, Decimal] | None = None,
    min_conviction: Decimal = Decimal("0.55"),
    tape_snapshot: TapeSnapshot,
    risk_state: OrderStateSnapshot,
    kernel_config: KernelConfig,
    proposal: ProposedOrderTransition,
    kernel: TwoKeyRiskKernel | None = None,
    audit_log: AuditLog | None = None,
) -> NightlyAllocationOutcome:
    """Compose valuation, committee, tape, and Two-Key Risk Kernel behind code gates."""
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise WorkflowError("as_of must be timezone-aware")
    if (
        not min_conviction.is_finite()
        or min_conviction < Decimal("0")
        or (min_conviction > Decimal("1"))
    ):
        raise WorkflowError("min_conviction must lie in [0, 1]")

    as_of_utc = as_of.astimezone(UTC)
    max_as_of_date = max(as_of_utc.date(), as_of_utc.astimezone(IST).date())
    clean_symbol = value_card_input.symbol.strip()
    if not clean_symbol:
        raise WorkflowError("value_card_input.symbol must not be blank")
    if value_card_input.as_of > max_as_of_date:
        raise WorkflowError("value_card_input.as_of cannot exceed pipeline as_of date")
    if tape_snapshot.symbol != clean_symbol:
        raise WorkflowError(f"tape_snapshot symbol {tape_snapshot.symbol!r} != {clean_symbol!r}")
    if tape_snapshot.as_of > as_of_utc:
        raise WorkflowError("tape_snapshot.as_of cannot exceed pipeline as_of")
    if risk_state.as_of > as_of_utc:
        raise WorkflowError("risk_state.as_of cannot exceed pipeline as_of")
    if proposal.symbol is not None and proposal.symbol != clean_symbol:
        raise WorkflowError(f"proposal symbol {proposal.symbol!r} != {clean_symbol!r}")
    if (
        proposal.decision_id is not None
        and proposal.decision_id in risk_state.decisions
        and risk_state.decisions[proposal.decision_id].symbol != clean_symbol
    ):
        dec_sym = risk_state.decisions[proposal.decision_id].symbol
        raise WorkflowError(
            f"decision {proposal.decision_id!r} symbol {dec_sym!r} != {clean_symbol!r}"
        )

    log = audit_log if audit_log is not None else AuditLog()
    active_kernel = kernel if kernel is not None else TwoKeyRiskKernel()

    def _run_valuation(_ctx: Mapping[str, Any]) -> ValueCard:
        return build_value_card(
            value_card_input,
            owner_earnings=owner_earnings,
            scenario_report=scenario_report,
        )

    def _run_committee(_ctx: Mapping[str, Any]) -> ThesisCard:
        return synthesise_thesis_card(
            symbol=value_card_input.symbol,
            as_of=as_of_utc,
            snapshot_digest=snapshot_digest,
            submissions=submissions,
            lens_weights=lens_weights,
        )

    def _run_tape(_ctx: Mapping[str, Any]) -> TapeAnalysis:
        return analyse_tape_snapshot(tape_snapshot)

    def _run_risk(ctx: Mapping[str, Any]) -> TwoKeyDecision:
        tape_out: TapeAnalysis = ctx["tape"]
        merged_proposal = proposal.model_copy(
            update={
                "within_2pct_of_price_band": (
                    proposal.within_2pct_of_price_band or tape_out.within_2pct_of_price_band
                ),
                "circuit_locked": proposal.circuit_locked or tape_out.circuit_locked,
                "exceeds_10pct_daily_volume": (
                    proposal.exceeds_10pct_daily_volume or tape_out.exceeds_10pct_daily_volume
                ),
            }
        )
        merged_proposal = ProposedOrderTransition.model_validate(merged_proposal)
        return active_kernel.evaluate(risk_state, kernel_config, merged_proposal)

    steps = (
        WorkflowStepSpec(
            name="valuation",
            skill_id="sanjaya-valuation",
            execute=_run_valuation,
            gate=lambda card: (
                isinstance(card, ValueCard)
                and card.status == "computed"
                and card.price_at_or_below_buy_below
            ),
            gate_description="ValueCard must be computed and market price <= buy_below",
        ),
        WorkflowStepSpec(
            name="committee",
            skill_id="sanjaya-thesis",
            execute=_run_committee,
            gate=lambda card: (
                isinstance(card, ThesisCard)
                and card.has_red_team_and_inversion
                and not card.red_flags
                and card.weighted_conviction >= min_conviction
            ),
            gate_description=(
                "ThesisCard requires red_team + inversion_munger, no red flags, "
                "and minimum conviction"
            ),
        ),
        WorkflowStepSpec(
            name="tape",
            skill_id="sanjaya-tape",
            execute=_run_tape,
            gate=lambda tape: (
                isinstance(tape, TapeAnalysis)
                and not tape.circuit_locked
                and not tape.within_2pct_of_price_band
                and not tape.exceeds_10pct_daily_volume
            ),
            gate_description="Tape must not be circuit-locked, near 2% band, or >10% volume",
        ),
        WorkflowStepSpec(
            name="risk",
            skill_id="sanjaya-risk",
            execute=_run_risk,
            gate=lambda dec: isinstance(dec, TwoKeyDecision) and dec.permitted,
            gate_description="ADR-034 Two-Key Risk Kernel must permit the transition",
        ),
    )

    report, outputs = WorkflowRunner().run_with_outputs(
        workflow_name="nightly-allocation",
        as_of=as_of,
        steps=steps,
        audit_log=log,
    )
    return NightlyAllocationOutcome(
        report=report,
        value_card=outputs.get("valuation"),
        thesis_card=outputs.get("committee"),
        tape_analysis=outputs.get("tape"),
        risk_decision=outputs.get("risk"),
        audit_log=log,
    )
