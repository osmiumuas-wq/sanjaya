"""ADR-034 Two-Key Risk Kernel coordinating Key A and Key B with fail-closed disagreement."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from sanjaya.risk.kernel_independent import evaluate_independent_kernel
from sanjaya.risk.kernel_primary import evaluate_primary_kernel
from sanjaya.risk.models import (
    InvariantCheckReport,
    KernelConfig,
    KernelVerdict,
    OrderStateSnapshot,
    ProposedOrderTransition,
    TwoKeyDisagreementError,
    verify_tla_invariants,
)

KernelEvaluator = Callable[
    [OrderStateSnapshot, KernelConfig, ProposedOrderTransition], KernelVerdict
]


@dataclass(frozen=True)
class TwoKeyDecision:
    """Joint ADR-034 verdict requiring exact consensus between Key A, Key B, and invariants."""

    permitted: bool
    key_a: KernelVerdict
    key_b: KernelVerdict
    pre_invariants: InvariantCheckReport
    reasons: tuple[str, ...]


class TwoKeyRiskKernel:
    """Two-key safety gate blocking release whenever Key A and Key B disagree."""

    def __init__(
        self,
        *,
        key_a_fn: KernelEvaluator = evaluate_primary_kernel,
        key_b_fn: KernelEvaluator = evaluate_independent_kernel,
    ) -> None:
        self._key_a_fn = key_a_fn
        self._key_b_fn = key_b_fn

    def evaluate(
        self,
        state: OrderStateSnapshot,
        config: KernelConfig,
        proposal: ProposedOrderTransition,
    ) -> TwoKeyDecision:
        """Evaluate BOTH keys independently and check all TLA+ invariants; fail closed."""
        state = OrderStateSnapshot.model_validate(state)
        config = KernelConfig.model_validate(config)
        proposal = ProposedOrderTransition.model_validate(proposal)

        pre_inv = verify_tla_invariants(state, config)
        if not pre_inv.all_passed:
            raise TwoKeyDisagreementError(
                f"pre-state TLA+ invariant violation(s): {pre_inv.violated_invariants!r}"
            )

        verdict_a = self._key_a_fn(state, config, proposal)
        verdict_b = self._key_b_fn(state, config, proposal)
        if verdict_a.permitted != verdict_b.permitted:
            raise TwoKeyDisagreementError(
                f"ADR-034 key disagreement on action {proposal.action!r}: "
                f"key_a={verdict_a.permitted} ({verdict_a.reasons!r}), "
                f"key_b={verdict_b.permitted} ({verdict_b.reasons!r})"
            )

        combined_reasons = tuple(dict.fromkeys((*verdict_a.reasons, *verdict_b.reasons)))
        return TwoKeyDecision(
            permitted=verdict_a.permitted,
            key_a=verdict_a,
            key_b=verdict_b,
            pre_invariants=pre_inv,
            reasons=combined_reasons,
        )
