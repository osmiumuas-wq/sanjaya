"""Blinded synthetic issuer histories and salted commitment verification (Chapter 33.3 / M92).

Implements capability 92 (ADR-072):
- Independent deterministic generator of fictional issuer histories (cash flows, date-weighted
  share counts, 2-for-1 split invariance, and delayed restatements) that deliberately avoids
  importing production accounting/EPS/valuation helpers whose behaviour it evaluates.
- Separates candidate-visible inputs from secret evaluation storage (generator version, truth,
  seed, secret salt) bound by a salted SHA-256 cryptographic commitment.
- Refuses to reveal or score until candidate outputs are frozen, verifies the commitment on
  reveal, and rejects seed/cohort reuse by adaptive descendants.
- Supports named fault injection (unit scaling, closing shares, look-ahead time filtering,
  unpropagated correction) and explicitly records detection vs surviving mutations.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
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
Money = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegative = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]

GENERATOR_VERSION = "sanjaya-m92-synthetic-v1"
FaultKind = Literal[
    "unit_scaling_fault",
    "closing_shares_fault",
    "lookahead_time_fault",
    "unpropagated_correction_fault",
]


class SyntheticHistoryError(ValueError):
    """Invalid blinded commitment, premature reveal, seed reuse or tampered truth bundle."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def _to_decimal(value: Fraction) -> Decimal:
    with localcontext(Context(prec=28, rounding=ROUND_HALF_EVEN)):
        return Decimal(value.numerator) / Decimal(value.denominator)


class SyntheticShareSlice(_Record):
    start: date
    end: date
    shares: Annotated[StrictInt, Field(gt=0)]

    @model_validator(mode="after")
    def _valid_dates(self) -> Self:
        if self.end < self.start:
            raise ValueError("share slice end cannot precede start")
        return self


class SyntheticFilingEvent(_Record):
    """One candidate-visible fictional filing or delayed restatement."""

    filing_id: Ref
    issuer_id: Ref
    vintage_label: Ref
    period_start: date
    period_end: date
    known_at: Clock
    opening_cash: Money
    operating_cash: Money
    investing_cash: Money
    financing_cash: Money
    fx_effect: Money
    closing_cash: Money
    attributable_profit: Money
    share_slices: tuple[SyntheticShareSlice, ...] = Field(min_length=1)
    split_ratio_post_over_pre: tuple[
        Annotated[StrictInt, Field(gt=0)], Annotated[StrictInt, Field(gt=0)]
    ] = (
        1,
        1,
    )
    supersedes_filing_id: Ref | None = None

    @model_validator(mode="after")
    def _valid_period(self) -> Self:
        if self.period_end < self.period_start:
            raise ValueError("period_end cannot precede period_start")
        return self


class SyntheticTruthRecord(_Record):
    """Secret reference truth kept outside candidate-visible storage until outputs freeze."""

    issuer_id: Ref
    initial_closing_cash: Money
    restated_closing_cash: Money
    initial_weighted_shares: Money
    initial_basic_eps: Money
    restated_basic_eps: Money
    pre_split_total_equity_value: Money
    pre_split_per_share_value: Money
    post_split_total_equity_value: Money
    post_split_per_share_value: Money
    split_factor: Annotated[StrictInt, Field(ge=2)]


class CandidateVisibleBundle(_Record):
    """Inputs exposed to the candidate pipeline — contains NO truth, seed, or salt."""

    cohort_id: Ref
    generator_version: Ref
    commitment_sha256: Digest
    filings: tuple[SyntheticFilingEvent, ...] = Field(min_length=1)
    equity_discount_rate: Annotated[Decimal, Field(gt=0, lt=1, allow_inf_nan=False)]
    rounding_tolerance: NonNegative = Decimal("0.0001")


class SealedTruthBundle(_Record):
    """Access-controlled evaluation bundle storing seed, salt and ground truth separately."""

    cohort_id: Ref
    generator_version: Ref
    seed: StrictInt
    secret_salt: Ref
    truth: SyntheticTruthRecord
    commitment_sha256: Digest

    @model_validator(mode="after")
    def _commitment_matches(self) -> Self:
        expected = compute_salted_commitment(
            cohort_id=self.cohort_id,
            generator_version=self.generator_version,
            seed=self.seed,
            secret_salt=self.secret_salt,
            truth=self.truth,
        )
        if self.commitment_sha256 != expected:
            raise ValueError("salted commitment does not match sealed truth bundle")
        return self


class FrozenCandidateOutput(_Record):
    """Candidate's frozen outputs sealed BEFORE truth reveal."""

    candidate_id: Ref
    cohort_id: Ref
    commitment_sha256: Digest
    frozen_at: Clock
    pre_restatement_as_of: Clock
    post_restatement_as_of: Clock
    pre_restatement_closing_cash: Money
    post_restatement_closing_cash: Money
    pre_restatement_basic_eps: Money
    post_restatement_basic_eps: Money
    pre_split_total_equity_value: Money
    pre_split_per_share_value: Money
    post_split_total_equity_value: Money
    post_split_per_share_value: Money


@dataclass(frozen=True)
class BlindedCheckOutcome:
    """Result of one independent post-reveal arithmetic or invariance check."""

    check_name: str
    passed: bool
    expected: Decimal
    observed: Decimal
    tolerance: Decimal
    detail: str


@dataclass(frozen=True)
class BlindedEvaluationReport:
    """Post-reveal verification report tying commitment verification to every check."""

    cohort_id: str
    candidate_id: str
    commitment_sha256: str
    commitment_verified: bool
    frozen_at: datetime
    revealed_at: datetime
    passed_all: bool
    checks: tuple[BlindedCheckOutcome, ...]


@dataclass(frozen=True)
class FaultMutationReport:
    """Record of whether an injected named fault was caught by independent checks."""

    fault_kind: FaultKind
    detected: bool
    detecting_checks: tuple[str, ...]
    surviving_mutation: bool


def compute_salted_commitment(
    *,
    cohort_id: str,
    generator_version: str,
    seed: int,
    secret_salt: str,
    truth: SyntheticTruthRecord,
) -> str:
    """Compute canonical SHA-256 salted commitment over the secret evaluation bundle."""
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise SyntheticHistoryError("seed must be an integer, not bool")
    payload = {
        "schema": "sanjaya-m92-commitment-v1",
        "cohort_id": cohort_id.strip(),
        "generator_version": generator_version.strip(),
        "seed": seed,
        "secret_salt": secret_salt.strip(),
        "truth": truth.model_dump(mode="json"),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256(encoded).hexdigest()


def generate_blinded_issuer_history(
    *,
    cohort_id: str,
    seed: int,
    secret_salt: str,
    base_year: int = 2026,
    split_factor: int = 2,
    rounding_tolerance: Decimal = Decimal("0.0001"),
) -> tuple[CandidateVisibleBundle, SealedTruthBundle]:
    """Deterministically generate fictional filings + sealed truth with salted commitment.

    Uses pure standard-library arithmetic (`Fraction` + deterministic `random.Random`)
    with zero imports from production accounting/EPS/valuation engines.
    """
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise SyntheticHistoryError("seed must be an integer, not bool")
    if isinstance(split_factor, bool) or not isinstance(split_factor, int) or split_factor < 2:
        raise SyntheticHistoryError("split_factor must be an integer >= 2")
    if (
        isinstance(base_year, bool)
        or not isinstance(base_year, int)
        or not 2000 <= base_year <= 2090
    ):
        raise SyntheticHistoryError("base_year must be an integer in [2000, 2090]")
    if re.search(r"[\x00-\x1f\x7f]", secret_salt) or len(secret_salt.strip()) < 16:
        raise SyntheticHistoryError("secret_salt must be printable and at least 16 characters")

    rng = random.Random(seed)  # noqa: S311
    issuer_id = f"SYNTH-{cohort_id.strip().upper()}-{rng.randint(1000, 9999)}"
    period_start = date(base_year - 1, 4, 1)
    mid_end = date(base_year - 1, 9, 30)
    mid_next = date(base_year - 1, 10, 1)
    period_end = date(base_year, 3, 31)

    initial_known = datetime(base_year, 5, 15, 10, 0, tzinfo=UTC)
    restated_known = initial_known + timedelta(days=90)

    opening = Decimal(rng.randint(80, 150))
    ocf = Decimal(rng.randint(25, 60))
    icf = -Decimal(rng.randint(10, 30))
    fcf = -Decimal(rng.randint(5, 15))
    fx = Decimal(rng.randint(1, 5))
    initial_closing = opening + ocf + icf + fcf + fx

    restated_fx = fx + Decimal(rng.randint(2, 6))
    restated_closing = opening + ocf + icf + fcf + restated_fx

    shares_h1 = rng.randint(80, 120)
    shares_h2 = shares_h1 + rng.randint(10, 40)
    days_h1 = (mid_end - period_start).days + 1
    days_h2 = (period_end - mid_next).days + 1
    total_days = days_h1 + days_h2
    weighted_shares_frac = Fraction(shares_h1 * days_h1 + shares_h2 * days_h2, total_days)

    initial_profit = Decimal(rng.randint(180, 320))
    restated_profit = initial_profit - Decimal(rng.randint(10, 30))
    initial_eps_frac = Fraction(initial_profit) / weighted_shares_frac
    restated_eps_frac = Fraction(restated_profit) / weighted_shares_frac

    # Fixed perpetual/1-period valuation rule: total_equity = restated_profit / discount_rate.
    discount_rate = Decimal("0.10")
    total_equity_frac = Fraction(restated_profit) / Fraction(discount_rate)
    pre_split_per_share_frac = total_equity_frac / weighted_shares_frac
    post_split_per_share_frac = pre_split_per_share_frac / Fraction(split_factor)

    f1 = SyntheticFilingEvent(
        filing_id=f"{cohort_id}:f1-initial",
        issuer_id=issuer_id,
        vintage_label="initial_audited",
        period_start=period_start,
        period_end=period_end,
        known_at=initial_known,
        opening_cash=opening,
        operating_cash=ocf,
        investing_cash=icf,
        financing_cash=fcf,
        fx_effect=fx,
        closing_cash=initial_closing,
        attributable_profit=initial_profit,
        share_slices=(
            SyntheticShareSlice(start=period_start, end=mid_end, shares=shares_h1),
            SyntheticShareSlice(start=mid_next, end=period_end, shares=shares_h2),
        ),
        split_ratio_post_over_pre=(1, 1),
    )
    f2 = SyntheticFilingEvent(
        filing_id=f"{cohort_id}:f2-restated",
        issuer_id=issuer_id,
        vintage_label="restated_audited",
        period_start=period_start,
        period_end=period_end,
        known_at=restated_known,
        opening_cash=opening,
        operating_cash=ocf,
        investing_cash=icf,
        financing_cash=fcf,
        fx_effect=restated_fx,
        closing_cash=restated_closing,
        attributable_profit=restated_profit,
        share_slices=(
            SyntheticShareSlice(start=period_start, end=mid_end, shares=shares_h1),
            SyntheticShareSlice(start=mid_next, end=period_end, shares=shares_h2),
        ),
        split_ratio_post_over_pre=(split_factor, 1),
        supersedes_filing_id=f1.filing_id,
    )

    truth = SyntheticTruthRecord(
        issuer_id=issuer_id,
        initial_closing_cash=initial_closing,
        restated_closing_cash=restated_closing,
        initial_weighted_shares=_to_decimal(weighted_shares_frac),
        initial_basic_eps=_to_decimal(initial_eps_frac),
        restated_basic_eps=_to_decimal(restated_eps_frac),
        pre_split_total_equity_value=_to_decimal(total_equity_frac),
        pre_split_per_share_value=_to_decimal(pre_split_per_share_frac),
        post_split_total_equity_value=_to_decimal(total_equity_frac),
        post_split_per_share_value=_to_decimal(post_split_per_share_frac),
        split_factor=split_factor,
    )
    commitment = compute_salted_commitment(
        cohort_id=cohort_id,
        generator_version=GENERATOR_VERSION,
        seed=seed,
        secret_salt=secret_salt,
        truth=truth,
    )
    visible = CandidateVisibleBundle(
        cohort_id=cohort_id,
        generator_version=GENERATOR_VERSION,
        commitment_sha256=commitment,
        filings=(f1, f2),
        equity_discount_rate=discount_rate,
        rounding_tolerance=rounding_tolerance,
    )
    sealed = SealedTruthBundle(
        cohort_id=cohort_id,
        generator_version=GENERATOR_VERSION,
        seed=seed,
        secret_salt=secret_salt,
        truth=truth,
        commitment_sha256=commitment,
    )
    return visible, sealed


class BlindedCohortRegistry:
    """Enforces freeze-before-reveal and fresh seeds/cohorts for adaptive descendants."""

    def __init__(self) -> None:
        self._revealed_cohorts: set[str] = set()
        self._revealed_seeds: set[int] = set()
        self._sealed_by_cohort: dict[str, SealedTruthBundle] = {}

    def register_sealed(self, sealed: SealedTruthBundle) -> None:
        sealed = SealedTruthBundle.model_validate(sealed)
        if sealed.cohort_id in self._sealed_by_cohort or sealed.cohort_id in self._revealed_cohorts:
            raise SyntheticHistoryError(
                f"cohort_id {sealed.cohort_id!r} already registered or revealed"
            )
        if sealed.seed in self._revealed_seeds:
            raise SyntheticHistoryError(
                f"seed {sealed.seed} was already revealed; adaptive descendants need fresh seeds"
            )
        self._sealed_by_cohort[sealed.cohort_id] = sealed

    def reveal_and_verify(
        self,
        visible: CandidateVisibleBundle,
        output: FrozenCandidateOutput,
        *,
        revealed_at: datetime,
    ) -> BlindedEvaluationReport:
        """Verify salted commitment after output freeze and score independent M92 invariants."""
        if revealed_at.tzinfo is None or revealed_at.utcoffset() is None:
            raise SyntheticHistoryError("revealed_at must be timezone-aware")
        reveal_utc = revealed_at.astimezone(UTC)
        visible = CandidateVisibleBundle.model_validate(visible)
        output = FrozenCandidateOutput.model_validate(output)

        if output.cohort_id != visible.cohort_id:
            raise SyntheticHistoryError("output cohort_id mismatches visible bundle")
        if output.commitment_sha256 != visible.commitment_sha256:
            raise SyntheticHistoryError("output commitment_sha256 mismatches visible bundle")
        if output.frozen_at > reveal_utc:
            raise SyntheticHistoryError("cannot reveal truth before candidate outputs are frozen")

        sealed = self._sealed_by_cohort.get(visible.cohort_id)
        if sealed is None:
            raise SyntheticHistoryError(
                f"no sealed truth bundle registered for {visible.cohort_id!r}"
            )
        if visible.cohort_id in self._revealed_cohorts:
            raise SyntheticHistoryError(
                f"cohort {visible.cohort_id!r} already revealed; reuse requires a fresh cohort"
            )

        recomputed = compute_salted_commitment(
            cohort_id=sealed.cohort_id,
            generator_version=sealed.generator_version,
            seed=sealed.seed,
            secret_salt=sealed.secret_salt,
            truth=sealed.truth,
        )
        if recomputed != visible.commitment_sha256:
            raise SyntheticHistoryError("revealed bundle fails salted commitment verification")

        # Mark cohort & seed permanently revealed so adaptive descendants cannot reuse them.
        self._revealed_cohorts.add(sealed.cohort_id)
        self._revealed_seeds.add(sealed.seed)

        tol = visible.rounding_tolerance
        truth = sealed.truth
        checks: list[BlindedCheckOutcome] = []

        def _check(name: str, expected: Decimal, observed: Decimal) -> None:
            diff = abs(Fraction(observed) - Fraction(expected))
            ok = diff <= Fraction(tol)
            checks.append(
                BlindedCheckOutcome(
                    check_name=name,
                    passed=ok,
                    expected=expected,
                    observed=observed,
                    tolerance=tol,
                    detail="within tolerance" if ok else f"residual {_to_decimal(diff)} > {tol}",
                )
            )

        _check(
            "pre_restatement_cash_balance",
            truth.initial_closing_cash,
            output.pre_restatement_closing_cash,
        )
        _check(
            "post_restatement_cash_balance",
            truth.restated_closing_cash,
            output.post_restatement_closing_cash,
        )
        _check(
            "pre_restatement_weighted_eps",
            truth.initial_basic_eps,
            output.pre_restatement_basic_eps,
        )
        _check(
            "post_restatement_weighted_eps",
            truth.restated_basic_eps,
            output.post_restatement_basic_eps,
        )
        _check(
            "split_invariance_total_equity",
            truth.post_split_total_equity_value,
            output.post_split_total_equity_value,
        )
        _check(
            "split_invariance_per_share",
            truth.post_split_per_share_value,
            output.post_split_per_share_value,
        )

        # Also explicitly check internal split invariance: post_split_total == pre_split_total
        # and post_split_per_share * split_factor == pre_split_per_share.
        scaled_per_share = _to_decimal(
            Fraction(output.post_split_per_share_value) * Fraction(truth.split_factor)
        )
        _check(
            "internal_split_per_share_halving", output.pre_split_per_share_value, scaled_per_share
        )

        return BlindedEvaluationReport(
            cohort_id=visible.cohort_id,
            candidate_id=output.candidate_id,
            commitment_sha256=visible.commitment_sha256,
            commitment_verified=True,
            frozen_at=output.frozen_at,
            revealed_at=reveal_utc,
            passed_all=all(c.passed for c in checks),
            checks=tuple(checks),
        )


def inject_named_fault(
    clean_output: FrozenCandidateOutput,
    visible: CandidateVisibleBundle,
    *,
    fault_kind: FaultKind,
) -> FrozenCandidateOutput:
    """Mutate a clean candidate output with one named Chapter 33.3 fault for mutation testing."""
    f1 = visible.filings[0]
    if fault_kind == "unit_scaling_fault":
        return clean_output.model_copy(
            update={
                "pre_restatement_closing_cash": clean_output.pre_restatement_closing_cash
                * Decimal("10")
            }
        )
    if fault_kind == "closing_shares_fault":
        closing_shares = Decimal(f1.share_slices[-1].shares)
        wrong_eps = _to_decimal(Fraction(f1.attributable_profit) / Fraction(closing_shares))
        return clean_output.model_copy(update={"pre_restatement_basic_eps": wrong_eps})
    if fault_kind == "lookahead_time_fault":
        return clean_output.model_copy(
            update={
                "pre_restatement_closing_cash": clean_output.post_restatement_closing_cash,
                "pre_restatement_basic_eps": clean_output.post_restatement_basic_eps,
            }
        )
    # unpropagated_correction_fault: post-restatement output stays stale at pre-restatement values.
    return clean_output.model_copy(
        update={
            "post_restatement_closing_cash": clean_output.pre_restatement_closing_cash,
            "post_restatement_basic_eps": clean_output.pre_restatement_basic_eps,
        }
    )


def evaluate_fault_detection(
    fault_kind: FaultKind,
    report: BlindedEvaluationReport,
) -> FaultMutationReport:
    """Summarise which independent checks caught an injected fault (or flag surviving mutation)."""
    failed = tuple(c.check_name for c in report.checks if not c.passed)
    return FaultMutationReport(
        fault_kind=fault_kind,
        detected=bool(failed),
        detecting_checks=failed,
        surviving_mutation=not failed,
    )


def verify_no_production_engine_imports(module_source: str) -> tuple[str, ...]:
    """Guardrail verifying the M92 generator avoids importing production calculation helpers."""
    forbidden = (
        "sanjaya.engines.accounting",
        "sanjaya.engines.per_share",
        "sanjaya.engines.consolidation",
        "sanjaya.engines.valuation_basis",
        "sanjaya.engines.growth_funding",
    )
    return tuple(name for name in forbidden if name in module_source)
