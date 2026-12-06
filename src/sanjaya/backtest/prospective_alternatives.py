"""Prospective decision alternatives and isolated paper ledgers (Chapter 31.4 / F67).

Implements capability 67 (ADR-070):
- Registers and freezes the eligible candidate policy set at decision time BEFORE outcomes
  become visible (recording the selected A1 paper action or A0 shadow intent, deferral
  where distinct, and any additional eligible policy under identical information,
  cash-flow, cost, and execution assumptions).
- Deduplicates identical policies without ever manufacturing synthetic alternatives; zero
  or one eligible action is explicitly valid with its rationale recorded.
- Gives every alternative its own isolated simulated cash and position ledger (strictly
  unlevered cash >= 0, positions >= 0; mutually exclusive alternatives cannot pool or
  double-spend the same available cash).
- Compares matured outcomes against the original predeclared policy with explicit
  uncertainty bands, opportunity costs, and ``is_model_dependent_estimate=True`` labels,
  blocking any retrospectively invented alternative or pre-freeze outcome.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from hashlib import sha256
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]

OperationMode = Literal["A0_shadow", "A1_paper"]
PaperAction = Literal["paper_buy", "paper_hold", "paper_trim", "paper_exit", "defer"]

_VALID_MODES: frozenset[str] = frozenset({"A0_shadow", "A1_paper"})
ZERO = Decimal("0")
_TEN_THOUSAND = Decimal("10000")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class ProspectiveAlternativeError(ValueError):
    """Invalid policy freeze, ledger cash/short violation, or retrospective alternative."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ProspectiveAlternativeError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise ProspectiveAlternativeError(f"{name} cannot be negative")


class PolicyCandidate(_Record):
    """Single policy candidate evaluated at decision time under common assumptions."""

    policy_id: Ref
    mode: OperationMode
    action: PaperAction
    symbol: Ref | None = None
    target_notional_inr: NonNegativeDecimal = ZERO
    cost_bps: NonNegativeDecimal = ZERO
    execution_rule: Ref
    eligible: StrictBool = True
    ineligibility_reason: Ref | None = None

    @model_validator(mode="after")
    def _validate_candidate(self) -> Self:
        if not self.eligible and self.ineligibility_reason is None:
            raise ValueError("ineligible policy candidate requires an ineligibility_reason")
        if self.eligible and self.ineligibility_reason is not None:
            raise ValueError("eligible policy candidate cannot carry ineligibility_reason")
        if self.action == "defer" and self.target_notional_inr != ZERO:
            raise ValueError("defer policy cannot carry non-zero target_notional_inr")
        if self.action != "defer" and self.target_notional_inr > ZERO and self.symbol is None:
            raise ValueError("non-defer policy with positive notional requires a symbol")
        return self

    @property
    def canonical_signature(self) -> tuple[str, str, str | None, Decimal, Decimal, str]:
        return (
            self.mode,
            self.action,
            self.symbol,
            self.target_notional_inr,
            self.cost_bps,
            self.execution_rule,
        )


class FrozenAlternativeSet(_Record):
    """Cryptographically committed decision-time set of prospective alternatives."""

    decision_id: Ref
    snapshot_id: Ref
    frozen_at: Clock
    initial_cash_inr: NonNegativeDecimal
    selected_policy_id: Ref | None = None
    eligible_policies: tuple[PolicyCandidate, ...] = ()
    ineligible_policies: tuple[PolicyCandidate, ...] = ()
    deduplicated_policy_ids: tuple[Ref, ...] = ()
    sparse_set_reason: Ref | None = None
    candidate_set_sha256: Digest

    @model_validator(mode="after")
    def _validate_freeze(self) -> Self:
        if len(self.eligible_policies) <= 1 and self.sparse_set_reason is None:
            raise ValueError(
                "sets with zero or one eligible policy require an explicit sparse_set_reason"
            )
        elig_ids = [p.policy_id for p in self.eligible_policies]
        inelig_ids = [p.policy_id for p in self.ineligible_policies]
        if len(set(elig_ids)) != len(elig_ids) or len(set(inelig_ids)) != len(inelig_ids):
            raise ValueError("duplicate policy_id inside frozen set")
        if set(elig_ids) & set(inelig_ids):
            raise ValueError("policy_id cannot appear in both eligible and ineligible lists")
        if self.selected_policy_id is not None and self.selected_policy_id not in set(elig_ids):
            raise ValueError("selected_policy_id must be in eligible_policies")
        sigs = [p.canonical_signature for p in self.eligible_policies]
        if len(set(sigs)) != len(sigs):
            raise ValueError("eligible_policies must be deduplicated by canonical signature")
        expected = compute_alternative_set_sha256(
            decision_id=self.decision_id,
            snapshot_id=self.snapshot_id,
            frozen_at=self.frozen_at,
            initial_cash_inr=self.initial_cash_inr,
            selected_policy_id=self.selected_policy_id,
            eligible_policies=self.eligible_policies,
            ineligible_policies=self.ineligible_policies,
            deduplicated_policy_ids=self.deduplicated_policy_ids,
            sparse_set_reason=self.sparse_set_reason,
        )
        if self.candidate_set_sha256 != expected:
            raise ValueError("candidate_set_sha256 mismatches frozen set contents")
        return self


def compute_alternative_set_sha256(
    *,
    decision_id: str,
    snapshot_id: str,
    frozen_at: datetime,
    initial_cash_inr: Decimal,
    selected_policy_id: str | None,
    eligible_policies: tuple[PolicyCandidate, ...],
    ineligible_policies: tuple[PolicyCandidate, ...],
    deduplicated_policy_ids: tuple[str, ...],
    sparse_set_reason: str | None,
) -> str:
    """Compute canonical SHA-256 over a frozen prospective alternative set."""
    payload = {
        "schema": "sanjaya-f67-alternatives-v1",
        "decision_id": decision_id.strip(),
        "snapshot_id": snapshot_id.strip(),
        "frozen_at": frozen_at.astimezone(UTC).isoformat(),
        "initial_cash_inr": str(initial_cash_inr),
        "selected_policy_id": selected_policy_id,
        "eligible_policies": [p.model_dump(mode="json") for p in eligible_policies],
        "ineligible_policies": [p.model_dump(mode="json") for p in ineligible_policies],
        "deduplicated_policy_ids": list(deduplicated_policy_ids),
        "sparse_set_reason": sparse_set_reason,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256(encoded).hexdigest()


def freeze_prospective_alternatives(
    *,
    decision_id: str,
    snapshot_id: str,
    frozen_at: datetime,
    initial_cash_inr: Decimal,
    candidates: Sequence[PolicyCandidate],
    selected_policy_id: str | None = None,
    sparse_set_reason: str | None = None,
) -> FrozenAlternativeSet:
    """Deduplicate identical policies and freeze candidate alternatives before outcomes arrive."""
    if not candidates:
        raise ProspectiveAlternativeError("at least one PolicyCandidate evaluation is required")
    _check_finite(initial_cash_inr, "initial_cash_inr", non_negative=True)
    if frozen_at.tzinfo is None or frozen_at.utcoffset() is None:
        raise ProspectiveAlternativeError("frozen_at must be timezone-aware")

    val_candidates = [PolicyCandidate.model_validate(c) for c in candidates]
    all_ids = [c.policy_id for c in val_candidates]
    if len(set(all_ids)) != len(all_ids):
        raise ProspectiveAlternativeError("duplicate policy_id in candidates")

    raw_eligible = [c for c in val_candidates if c.eligible]
    ineligible = [c for c in val_candidates if not c.eligible]

    if selected_policy_id is not None and not any(
        c.policy_id == selected_policy_id for c in raw_eligible
    ):
        raise ProspectiveAlternativeError(
            f"selected_policy_id {selected_policy_id!r} must exist in eligible candidates"
        )

    # Prioritise keeping selected_policy_id if another eligible policy duplicates its signature.
    ordered_eligible = sorted(
        raw_eligible,
        key=lambda c: 0 if c.policy_id == selected_policy_id else 1,
    )
    seen_sigs: set[tuple[str, str, str | None, Decimal, Decimal, str]] = set()
    deduped_eligible: list[PolicyCandidate] = []
    dropped_ids: list[str] = []
    for cand in ordered_eligible:
        sig = cand.canonical_signature
        if sig in seen_sigs:
            dropped_ids.append(cand.policy_id)
        else:
            seen_sigs.add(sig)
            deduped_eligible.append(cand)

    reason = sparse_set_reason
    if len(deduped_eligible) <= 1 and reason is None:
        reason = (
            f"only {len(deduped_eligible)} distinct eligible policy candidate(s) under "
            "decision-time rules; no synthetic alternative manufactured"
        )

    digest = compute_alternative_set_sha256(
        decision_id=decision_id,
        snapshot_id=snapshot_id,
        frozen_at=frozen_at,
        initial_cash_inr=initial_cash_inr,
        selected_policy_id=selected_policy_id,
        eligible_policies=tuple(deduped_eligible),
        ineligible_policies=tuple(ineligible),
        deduplicated_policy_ids=tuple(dropped_ids),
        sparse_set_reason=reason,
    )
    return FrozenAlternativeSet(
        decision_id=decision_id,
        snapshot_id=snapshot_id,
        frozen_at=frozen_at,
        initial_cash_inr=initial_cash_inr,
        selected_policy_id=selected_policy_id,
        eligible_policies=tuple(deduped_eligible),
        ineligible_policies=tuple(ineligible),
        deduplicated_policy_ids=tuple(dropped_ids),
        sparse_set_reason=reason,
        candidate_set_sha256=digest,
    )


class LedgerTradeEntry(_Record):
    """Single cash-settled long-only trade recorded on one alternative's isolated ledger."""

    traded_at: Clock
    side: Literal["buy", "sell"]
    symbol: Ref
    quantity: Annotated[StrictInt, Field(gt=0)]
    price_inr: Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
    cost_bps: NonNegativeDecimal
    cash_delta_inr: FiniteDecimal


class SimulatedPaperLedger:
    """Isolated unlevered cash-and-position ledger owned by ONE prospective alternative."""

    def __init__(
        self,
        *,
        policy_id: str,
        initial_cash_inr: Decimal,
        frozen_at: datetime,
    ) -> None:
        if not policy_id.strip():
            raise ProspectiveAlternativeError("policy_id cannot be empty")
        _check_finite(initial_cash_inr, "initial_cash_inr", non_negative=True)
        if frozen_at.tzinfo is None or frozen_at.utcoffset() is None:
            raise ProspectiveAlternativeError("frozen_at must be timezone-aware")
        self.policy_id = policy_id.strip()
        self.initial_cash_inr = initial_cash_inr
        self.frozen_at = frozen_at.astimezone(UTC)
        self._cash_inr = initial_cash_inr
        self._positions: dict[str, int] = {}
        self._costs_paid_inr = ZERO
        self._entries: list[LedgerTradeEntry] = []

    @property
    def cash_inr(self) -> Decimal:
        return self._cash_inr

    @property
    def positions(self) -> Mapping[str, int]:
        return MappingProxyType(dict(self._positions))

    @property
    def total_costs_paid_inr(self) -> Decimal:
        return self._costs_paid_inr

    @property
    def entries(self) -> tuple[LedgerTradeEntry, ...]:
        return tuple(self._entries)

    def execute_buy(
        self,
        *,
        traded_at: datetime,
        symbol: str,
        quantity: int,
        price_inr: Decimal,
        cost_bps: Decimal,
    ) -> None:
        """Execute an unlevered cash buy inside this alternative's isolated ledger."""
        if traded_at.tzinfo is None or traded_at.utcoffset() is None:
            raise ProspectiveAlternativeError("traded_at must be timezone-aware")
        trade_utc = traded_at.astimezone(UTC)
        if trade_utc < self.frozen_at:
            raise ProspectiveAlternativeError("trade timestamp cannot precede frozen_at")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ProspectiveAlternativeError("quantity must be a positive integer")
        _check_finite(price_inr, "price_inr", non_negative=True)
        _check_finite(cost_bps, "cost_bps", non_negative=True)
        if price_inr <= ZERO:
            raise ProspectiveAlternativeError("price_inr must be strictly positive")

        clean_sym = symbol.strip()
        with localcontext(_CTX):
            gross = Decimal(quantity) * price_inr
            fee = gross * (cost_bps / _TEN_THOUSAND)
            total_outflow = gross + fee
            if total_outflow > self._cash_inr:
                raise ProspectiveAlternativeError(
                    f"insufficient isolated cash in ledger {self.policy_id!r}: "
                    f"required {total_outflow} > available {self._cash_inr}"
                )
            entry = LedgerTradeEntry(
                traded_at=trade_utc,
                side="buy",
                symbol=clean_sym,
                quantity=quantity,
                price_inr=price_inr,
                cost_bps=cost_bps,
                cash_delta_inr=-total_outflow,
            )
            self._cash_inr -= total_outflow
            self._costs_paid_inr += fee

        self._positions[clean_sym] = self._positions.get(clean_sym, 0) + quantity
        self._entries.append(entry)

    def execute_sell(
        self,
        *,
        traded_at: datetime,
        symbol: str,
        quantity: int,
        price_inr: Decimal,
        cost_bps: Decimal,
    ) -> None:
        """Execute a long-only cash sell inside this alternative's isolated ledger."""
        if traded_at.tzinfo is None or traded_at.utcoffset() is None:
            raise ProspectiveAlternativeError("traded_at must be timezone-aware")
        trade_utc = traded_at.astimezone(UTC)
        if trade_utc < self.frozen_at:
            raise ProspectiveAlternativeError("trade timestamp cannot precede frozen_at")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ProspectiveAlternativeError("quantity must be a positive integer")
        _check_finite(price_inr, "price_inr", non_negative=True)
        _check_finite(cost_bps, "cost_bps", non_negative=True)
        if price_inr <= ZERO:
            raise ProspectiveAlternativeError("price_inr must be strictly positive")

        clean_sym = symbol.strip()
        held = self._positions.get(clean_sym, 0)
        if quantity > held:
            raise ProspectiveAlternativeError(
                f"short selling forbidden in {self.policy_id!r}: held {held} < {quantity}"
            )
        with localcontext(_CTX):
            gross = Decimal(quantity) * price_inr
            fee = gross * (cost_bps / _TEN_THOUSAND)
            net_inflow = gross - fee
            if net_inflow < ZERO and self._cash_inr + net_inflow < ZERO:
                raise ProspectiveAlternativeError("sell fee exceeds available cash")
            entry = LedgerTradeEntry(
                traded_at=trade_utc,
                side="sell",
                symbol=clean_sym,
                quantity=quantity,
                price_inr=price_inr,
                cost_bps=cost_bps,
                cash_delta_inr=net_inflow,
            )
            self._cash_inr += net_inflow
            self._costs_paid_inr += fee
        new_qty = held - quantity
        if new_qty == 0:
            self._positions.pop(clean_sym, None)
        else:
            self._positions[clean_sym] = new_qty
        self._entries.append(entry)


def build_isolated_ledgers(
    frozen_set: FrozenAlternativeSet,
) -> Mapping[str, SimulatedPaperLedger]:
    """Allocate a strictly independent cash/position ledger for every eligible alternative."""
    frozen_set = FrozenAlternativeSet.model_validate(frozen_set)
    return MappingProxyType(
        {
            p.policy_id: SimulatedPaperLedger(
                policy_id=p.policy_id,
                initial_cash_inr=frozen_set.initial_cash_inr,
                frozen_at=frozen_set.frozen_at,
            )
            for p in frozen_set.eligible_policies
        }
    )


class MaturedAlternativeOutcome(_Record):
    """Matured outcome for one prospectively frozen eligible alternative."""

    policy_id: Ref
    outcome_visible_at: Clock
    realised_return: FiniteDecimal
    uncertainty_low: FiniteDecimal
    uncertainty_high: FiniteDecimal

    @model_validator(mode="after")
    def _validate_band(self) -> Self:
        if self.uncertainty_low > self.uncertainty_high:
            raise ValueError("uncertainty_low cannot exceed uncertainty_high")
        return self


@dataclass(frozen=True)
class AlternativeOutcomeComparison:
    """Comparison row for one prospectively frozen alternative (labelled model-dependent)."""

    policy_id: str
    mode: OperationMode
    action: PaperAction
    is_selected_policy: bool
    is_model_dependent_estimate: Literal[True]
    realised_return: Decimal
    uncertainty_low: Decimal
    uncertainty_high: Decimal
    opportunity_cost_vs_selected: Decimal | None

    def __post_init__(self) -> None:
        if self.is_model_dependent_estimate is not True:
            raise ProspectiveAlternativeError(
                "simulated alternative comparison must keep is_model_dependent_estimate=True"
            )
        if not isinstance(self.is_selected_policy, bool):
            raise ProspectiveAlternativeError("is_selected_policy must be bool")
        _check_finite(self.realised_return, "realised_return")
        _check_finite(self.uncertainty_low, "uncertainty_low")
        _check_finite(self.uncertainty_high, "uncertainty_high")
        if self.uncertainty_low > self.uncertainty_high:
            raise ProspectiveAlternativeError("uncertainty_low cannot exceed uncertainty_high")
        if self.opportunity_cost_vs_selected is not None:
            _check_finite(self.opportunity_cost_vs_selected, "opportunity_cost_vs_selected")


@dataclass(frozen=True)
class ProspectiveComparisonReport:
    """Outcome comparison across frozen decision-time alternatives without rewriting history."""

    decision_id: str
    candidate_set_sha256: str
    selected_policy_id: str | None
    rows: tuple[AlternativeOutcomeComparison, ...]
    best_eligible_policy_id: str | None
    selected_regret: Decimal | None

    def __post_init__(self) -> None:
        if not self.decision_id.strip():
            raise ProspectiveAlternativeError("decision_id cannot be empty")
        if len(self.candidate_set_sha256) != 64 or any(
            ch not in "0123456789abcdef" for ch in self.candidate_set_sha256
        ):
            raise ProspectiveAlternativeError(
                "candidate_set_sha256 must be a 64-character lowercase hex digest"
            )
        rows_t = tuple(self.rows)
        object.__setattr__(self, "rows", rows_t)
        selected_rows = [r.policy_id for r in rows_t if r.is_selected_policy]
        if len(selected_rows) > 1:
            raise ProspectiveAlternativeError("at most one row may have is_selected_policy=True")
        if selected_rows and selected_rows[0] != self.selected_policy_id:
            raise ProspectiveAlternativeError(
                "selected_policy_id mismatches row is_selected_policy"
            )
        if self.selected_regret is not None:
            _check_finite(self.selected_regret, "selected_regret", non_negative=True)


def compare_matured_alternatives(
    frozen_set: FrozenAlternativeSet,
    outcomes: Sequence[MaturedAlternativeOutcome],
) -> ProspectiveComparisonReport:
    """Compare matured outcomes strictly against policies pre-registered in ``frozen_set``."""
    frozen_set = FrozenAlternativeSet.model_validate(frozen_set)
    val_outcomes = [MaturedAlternativeOutcome.model_validate(o) for o in outcomes]
    if len({o.policy_id for o in val_outcomes}) != len(val_outcomes):
        raise ProspectiveAlternativeError("duplicate policy_id in matured outcomes")

    eligible_by_id = {p.policy_id: p for p in frozen_set.eligible_policies}
    for out in val_outcomes:
        if out.policy_id not in eligible_by_id:
            raise ProspectiveAlternativeError(
                f"retrospectively invented or ineligible policy {out.policy_id!r} cannot enter "
                "a prospective comparison"
            )
        if out.outcome_visible_at < frozen_set.frozen_at:
            raise ProspectiveAlternativeError(
                f"outcome for {out.policy_id!r} visible before freeze timestamp"
            )

    if len(val_outcomes) != len(eligible_by_id):
        missing = sorted(set(eligible_by_id) - {o.policy_id for o in val_outcomes})
        raise ProspectiveAlternativeError(
            f"matured outcomes must cover entire eligible set; missing={missing!r}"
        )

    out_by_id = {o.policy_id: o for o in val_outcomes}
    selected_ret = (
        out_by_id[frozen_set.selected_policy_id].realised_return
        if frozen_set.selected_policy_id is not None
        else None
    )

    rows: list[AlternativeOutcomeComparison] = []
    with localcontext(_CTX):
        for pol in frozen_set.eligible_policies:
            o = out_by_id[pol.policy_id]
            opp_cost = (o.realised_return - selected_ret) if selected_ret is not None else None
            rows.append(
                AlternativeOutcomeComparison(
                    policy_id=pol.policy_id,
                    mode=pol.mode,
                    action=pol.action,
                    is_selected_policy=(pol.policy_id == frozen_set.selected_policy_id),
                    is_model_dependent_estimate=True,
                    realised_return=o.realised_return,
                    uncertainty_low=o.uncertainty_low,
                    uncertainty_high=o.uncertainty_high,
                    opportunity_cost_vs_selected=opp_cost,
                )
            )
        if rows:
            best_row = max(rows, key=lambda r: (r.realised_return, r.policy_id))
            best_id: str | None = best_row.policy_id
            regret = (
                max(ZERO, best_row.realised_return - selected_ret)
                if selected_ret is not None
                else None
            )
        else:
            best_id = None
            regret = None

    return ProspectiveComparisonReport(
        decision_id=frozen_set.decision_id,
        candidate_set_sha256=frozen_set.candidate_set_sha256,
        selected_policy_id=frozen_set.selected_policy_id,
        rows=tuple(rows),
        best_eligible_policy_id=best_id,
        selected_regret=regret,
    )
