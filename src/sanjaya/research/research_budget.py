"""Research budget allocation and registered-outcome learning (Chapter 31.3 / F69).

Implements capability 69 (ADR-070):
- Estimates expected decision-relevant uncertainty reduction against money (INR), wall
  time (seconds), and operator attention (minutes) for read-only research actions:
  ``obtain_missing_fact``, ``check_disputed_calculation``, ``run_challenger_model``,
  and ``await_scheduled_disclosure``.
- Prioritises high-leverage low-cost checks that resolve decisive uncertainty over costly
  model runs within multi-resource budget ceilings.
- Debits actual money/time/attention consumed on provider timeouts without crediting fake
  uncertainty reduction, and stops cleanly on ``completed_queue``, ``budget_exhausted``,
  or ``insufficient_marginal_value``.
- Refuses any non-read-only or order/auth tool verb and learns action yields strictly
  from registered outcomes against a fixed-budget baseline.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
UnitDecimal = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]

ResearchActionKind = Literal[
    "obtain_missing_fact",
    "check_disputed_calculation",
    "run_challenger_model",
    "await_scheduled_disclosure",
]
ActionExecStatus = Literal["completed", "timeout", "failed"]
StopReason = Literal["completed_queue", "budget_exhausted", "insufficient_marginal_value"]

_VALID_STOP_REASONS: frozenset[str] = frozenset(
    {"completed_queue", "budget_exhausted", "insufficient_marginal_value"}
)
_FORBIDDEN_INTERFACE_TOKENS: tuple[str, ...] = (
    "place_order",
    "cancel_order",
    "modify_order",
    "execute_order",
    "broker_login",
    "totp",
    "2fa",
    "authenticate_broker",
)
_HOMOGLYPH_MAP: dict[int, str] = str.maketrans(
    {
        # Cyrillic confusables
        "\u0430": "a",
        "\u0435": "e",
        "\u043e": "o",
        "\u0440": "p",
        "\u0441": "c",
        "\u0445": "x",
        "\u0456": "i",
        "\u0443": "y",
        "\u043a": "k",
        "\u043c": "m",
        "\u0442": "t",
        "\u0432": "b",
        "\u043d": "h",
        "\u0410": "a",
        "\u0415": "e",
        "\u041e": "o",
        "\u0420": "p",
        "\u0421": "c",
        "\u0425": "x",
        "\u0406": "i",
        "\u041a": "k",
        "\u041c": "m",
        "\u0422": "t",
        "\u0412": "b",
        "\u041d": "h",
        # Greek confusables
        "\u03b1": "a",
        "\u03b5": "e",
        "\u03bf": "o",
        "\u03c1": "p",
        "\u03ba": "k",
        "\u03c4": "t",
        "\u03b9": "i",
        "\u03bd": "v",
    }
)


def _normalise_interface_identifier(raw: str) -> str:
    nfkc = unicodedata.normalize("NFKC", raw)
    stripped = "".join(ch for ch in nfkc if unicodedata.category(ch) not in {"Cf", "Cc", "Mn"})
    return stripped.translate(_HOMOGLYPH_MAP).lower()


ZERO = Decimal("0")
ONE = Decimal("1")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class ResearchBudgetError(ValueError):
    """Invalid research action proposal, forbidden tool interface, or unregistered learning."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ResearchBudgetError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise ResearchBudgetError(f"{name} cannot be negative")


def _check_int(value: int, name: str, *, minimum: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ResearchBudgetError(f"{name} must be an integer >= {minimum}")


class ResearchBudgetLimits(_Record):
    """Predeclared multi-resource ceiling and marginal-value floor."""

    max_money_inr: NonNegativeDecimal
    max_wall_seconds: NonNegativeDecimal
    max_attention_minutes: NonNegativeDecimal
    min_value_per_inr: NonNegativeDecimal = Decimal("0.001")


class ResearchActionProposal(_Record):
    """Read-only research action with expected uncertainty reduction and resource costs."""

    action_id: Ref
    question_id: Ref
    kind: ResearchActionKind
    read_only_interface: Ref
    estimated_money_inr: NonNegativeDecimal
    estimated_wall_seconds: NonNegativeDecimal
    estimated_attention_minutes: NonNegativeDecimal
    expected_uncertainty_reduction: UnitDecimal
    resolves_decisive_uncertainty: StrictBool = False

    @model_validator(mode="after")
    def _enforce_read_only_interface(self) -> Self:
        lowered = _normalise_interface_identifier(self.read_only_interface)
        for tok in _FORBIDDEN_INTERFACE_TOKENS:
            if tok in lowered:
                raise ValueError(
                    f"forbidden non-read-only verb {tok!r} in research action interface"
                )
        return self


class RegisteredActionOutcome(_Record):
    """Registered execution outcome for one read-only research action."""

    action_id: Ref
    question_id: Ref
    outcome_registered: StrictBool
    status: ActionExecStatus
    actual_money_inr: NonNegativeDecimal
    actual_wall_seconds: NonNegativeDecimal
    actual_attention_minutes: NonNegativeDecimal
    realised_uncertainty_reduction: UnitDecimal
    question_resolved: StrictBool
    claim_supported: StrictBool

    @model_validator(mode="after")
    def _validate_timeout_failure_honesty(self) -> Self:
        if self.status in {"timeout", "failed"} and (
            self.realised_uncertainty_reduction != ZERO
            or self.question_resolved
            or self.claim_supported
        ):
            raise ValueError(
                f"status={self.status!r} cannot credit uncertainty reduction or resolved claim"
            )
        return self


@dataclass(frozen=True)
class ResearchBudgetReport:
    """Measured budget utilisation, coverage, regret vs baseline, and stop disposition."""

    proposed_count: int
    executed_action_ids: tuple[str, ...]
    skipped_action_ids: tuple[str, ...]
    outcomes: tuple[RegisteredActionOutcome, ...]
    stop_reason: StopReason
    spent_money_inr: Decimal
    spent_wall_seconds: Decimal
    spent_attention_minutes: Decimal
    resolved_question_count: int
    supported_claim_count: int
    supported_claim_coverage: Decimal
    cost_per_resolved_question: Decimal | None
    realised_total_uncertainty_reduction: Decimal
    fixed_baseline_resolved_value: Decimal
    regret_vs_baseline: Decimal

    def __post_init__(self) -> None:
        _check_int(self.proposed_count, "proposed_count", minimum=1)
        if self.stop_reason not in _VALID_STOP_REASONS:
            raise ResearchBudgetError(f"invalid stop_reason: {self.stop_reason!r}")
        exec_t = tuple(self.executed_action_ids)
        skip_t = tuple(self.skipped_action_ids)
        out_t = tuple(self.outcomes)
        object.__setattr__(self, "executed_action_ids", exec_t)
        object.__setattr__(self, "skipped_action_ids", skip_t)
        object.__setattr__(self, "outcomes", out_t)
        if len(exec_t) + len(skip_t) != self.proposed_count:
            raise ResearchBudgetError("executed + skipped count must equal proposed_count")
        if len(set(exec_t)) != len(exec_t) or len(set(skip_t)) != len(skip_t):
            raise ResearchBudgetError("duplicate action_id in executed or skipped action lists")
        if not set(exec_t).isdisjoint(skip_t):
            raise ResearchBudgetError("action_id cannot appear in both executed and skipped lists")
        if len(out_t) != len(exec_t):
            raise ResearchBudgetError("outcomes length must equal executed_action_ids length")
        if tuple(o.action_id for o in out_t) != exec_t:
            raise ResearchBudgetError("outcomes action_id sequence must match executed_action_ids")

        for fn in (
            "spent_money_inr",
            "spent_wall_seconds",
            "spent_attention_minutes",
            "realised_total_uncertainty_reduction",
            "fixed_baseline_resolved_value",
        ):
            _check_finite(getattr(self, fn), fn, non_negative=True)
        _check_finite(self.regret_vs_baseline, "regret_vs_baseline")
        _check_finite(self.supported_claim_coverage, "supported_claim_coverage", non_negative=True)
        if self.supported_claim_coverage > ONE:
            raise ResearchBudgetError("supported_claim_coverage cannot exceed 1")
        _check_int(self.resolved_question_count, "resolved_question_count", minimum=0)
        _check_int(self.supported_claim_count, "supported_claim_count", minimum=0)
        if self.cost_per_resolved_question is not None:
            _check_finite(
                self.cost_per_resolved_question, "cost_per_resolved_question", non_negative=True
            )


def _priority_key(
    p: ResearchActionProposal, limits: ResearchBudgetLimits
) -> tuple[int, Decimal, Decimal, str]:
    with localcontext(_CTX):
        norm_cost = ZERO
        if p.estimated_money_inr > ZERO:
            norm_cost += p.estimated_money_inr / max(ONE, limits.max_money_inr)
        if p.estimated_wall_seconds > ZERO:
            norm_cost += p.estimated_wall_seconds / max(ONE, limits.max_wall_seconds)
        if p.estimated_attention_minutes > ZERO:
            norm_cost += p.estimated_attention_minutes / max(ONE, limits.max_attention_minutes)
        if norm_cost == ZERO:
            efficiency = p.expected_uncertainty_reduction * Decimal("1000000")
        else:
            efficiency = p.expected_uncertainty_reduction / norm_cost
    return (
        0 if p.resolves_decisive_uncertainty else 1,
        -efficiency,
        -p.expected_uncertainty_reduction,
        p.action_id,
    )


def allocate_research_budget(
    proposals: Sequence[ResearchActionProposal],
    budget: ResearchBudgetLimits,
    *,
    executor_fn: Callable[[ResearchActionProposal], RegisteredActionOutcome],
    fixed_baseline_resolved_value: Decimal,
) -> ResearchBudgetReport:
    """Select and execute read-only research actions within money/time/attention budgets."""
    if not proposals:
        raise ResearchBudgetError("proposals cannot be empty")
    budget = ResearchBudgetLimits.model_validate(budget)
    _check_finite(fixed_baseline_resolved_value, "fixed_baseline_resolved_value", non_negative=True)

    val_props = [ResearchActionProposal.model_validate(p) for p in proposals]
    if len({p.action_id for p in val_props}) != len(val_props):
        raise ResearchBudgetError("duplicate action_id in proposals")

    ordered = sorted(val_props, key=lambda p: _priority_key(p, budget))
    spent_money = ZERO
    spent_wall = ZERO
    spent_attention = ZERO
    executed_ids: list[str] = []
    skipped_ids: list[str] = []
    outcomes: list[RegisteredActionOutcome] = []
    saw_budget_block = False
    saw_value_block = False

    with localcontext(_CTX):
        for prop in ordered:
            # Check marginal-value floor before consuming resources.
            if prop.expected_uncertainty_reduction == ZERO or (
                prop.estimated_money_inr > ZERO
                and (prop.expected_uncertainty_reduction / prop.estimated_money_inr)
                < budget.min_value_per_inr
            ):
                skipped_ids.append(prop.action_id)
                saw_value_block = True
                continue

            fits_budget = (
                spent_money + prop.estimated_money_inr <= budget.max_money_inr
                and spent_wall + prop.estimated_wall_seconds <= budget.max_wall_seconds
                and spent_attention + prop.estimated_attention_minutes
                <= budget.max_attention_minutes
            )
            if not fits_budget:
                skipped_ids.append(prop.action_id)
                saw_budget_block = True
                continue

            outcome = RegisteredActionOutcome.model_validate(executor_fn(prop))
            if outcome.action_id != prop.action_id or outcome.question_id != prop.question_id:
                raise ResearchBudgetError(
                    f"executor outcome mismatch for action {prop.action_id!r}"
                )
            outcomes.append(outcome)
            executed_ids.append(prop.action_id)
            spent_money += outcome.actual_money_inr
            spent_wall += outcome.actual_wall_seconds
            spent_attention += outcome.actual_attention_minutes

        resolved_count = sum(1 for o in outcomes if o.question_resolved)
        supported_count = sum(1 for o in outcomes if o.claim_supported)
        coverage = Decimal(supported_count) / Decimal(len(val_props))
        cost_per_q = (spent_money / Decimal(resolved_count)) if resolved_count > 0 else None
        realised_total = sum((o.realised_uncertainty_reduction for o in outcomes), ZERO)
        regret = fixed_baseline_resolved_value - realised_total

    if saw_budget_block:
        stop_reason: StopReason = "budget_exhausted"
    elif saw_value_block:
        stop_reason = "insufficient_marginal_value"
    else:
        stop_reason = "completed_queue"

    return ResearchBudgetReport(
        proposed_count=len(val_props),
        executed_action_ids=tuple(executed_ids),
        skipped_action_ids=tuple(skipped_ids),
        outcomes=tuple(outcomes),
        stop_reason=stop_reason,
        spent_money_inr=spent_money,
        spent_wall_seconds=spent_wall,
        spent_attention_minutes=spent_attention,
        resolved_question_count=resolved_count,
        supported_claim_count=supported_count,
        supported_claim_coverage=coverage,
        cost_per_resolved_question=cost_per_q,
        realised_total_uncertainty_reduction=realised_total,
        fixed_baseline_resolved_value=fixed_baseline_resolved_value,
        regret_vs_baseline=regret,
    )


def update_action_yield_from_registered_outcomes(
    proposals: Sequence[ResearchActionProposal],
    outcomes: Sequence[RegisteredActionOutcome],
) -> Mapping[ResearchActionKind, Decimal]:
    """Compute mean uncertainty reduction per action kind strictly from registered outcomes."""
    if not proposals or not outcomes:
        raise ResearchBudgetError("proposals and outcomes must both be non-empty")
    val_props = [ResearchActionProposal.model_validate(p) for p in proposals]
    if len({p.action_id for p in val_props}) != len(val_props):
        raise ResearchBudgetError("duplicate action_id in proposals")
    prop_by_id = {p.action_id: p for p in val_props}
    seen_outcomes: set[str] = set()
    by_kind: dict[ResearchActionKind, list[Decimal]] = {}
    for raw_out in outcomes:
        out = RegisteredActionOutcome.model_validate(raw_out)
        if not out.outcome_registered:
            raise ResearchBudgetError(
                f"unregistered outcome for {out.action_id!r} cannot be used for policy learning"
            )
        if out.action_id in seen_outcomes:
            raise ResearchBudgetError(f"duplicate action_id {out.action_id!r} in outcomes")
        seen_outcomes.add(out.action_id)
        if out.action_id not in prop_by_id:
            raise ResearchBudgetError(f"unknown action_id {out.action_id!r} in outcomes")
        kind = prop_by_id[out.action_id].kind
        by_kind.setdefault(kind, []).append(out.realised_uncertainty_reduction)

    with localcontext(_CTX):
        yields: dict[ResearchActionKind, Decimal] = {
            kind: sum(vals, ZERO) / Decimal(len(vals)) for kind, vals in sorted(by_kind.items())
        }
    return MappingProxyType(yields)
