"""Blinded synthetic issuer histories and salted commitment verification (Chapter 33.3 / M92).

Implements capability 92 (ADR-072):
- Independent deterministic generator of fictional issuer histories (cash flows, date-weighted
  share counts, 2-for-1 split invariance, and delayed restatements) that deliberately avoids
  importing production accounting/EPS/valuation helpers whose behaviour it evaluates.
- Separates candidate-visible inputs from secret evaluation storage (generator version, truth,
  seed, secret salt, rounding tolerance, and visible-inputs digest) bound by a salted SHA-256
  cryptographic commitment.
- Refuses to reveal or score until candidate outputs are frozen, verifies the commitment and
  visible inputs on reveal, and rejects seed/cohort reuse by adaptive descendants.
- Supports named fault injection (unit scaling, closing shares, look-ahead time filtering,
  unpropagated correction) and explicitly records detection vs surviving mutations.
"""

from __future__ import annotations

import ast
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
SecretSalt = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=16, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Money = Annotated[Decimal, Field(allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
NonNegative = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]

GENERATOR_VERSION = "sanjaya-m92-synthetic-v1"
FaultKind = Literal[
    "unit_scaling_fault",
    "closing_shares_fault",
    "lookahead_time_fault",
    "unpropagated_correction_fault",
]
_VALID_FAULTS: frozenset[str] = frozenset(
    {
        "unit_scaling_fault",
        "closing_shares_fault",
        "lookahead_time_fault",
        "unpropagated_correction_fault",
    }
)
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)
_ZERO = Decimal("0")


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
    with localcontext(_CTX):
        return Decimal(value.numerator) / Decimal(value.denominator)


def _check_finite_decimal(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise SyntheticHistoryError(f"{name} must be a finite Decimal")
    if non_negative and value < _ZERO:
        raise SyntheticHistoryError(f"{name} cannot be negative")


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
    def _valid_period_and_slices(self) -> Self:
        if self.period_end < self.period_start:
            raise ValueError("period_end cannot precede period_start")
        if self.supersedes_filing_id is not None and self.supersedes_filing_id == self.filing_id:
            raise ValueError("filing cannot supersede itself")
        ordered = sorted(self.share_slices, key=lambda s: (s.start, s.end))
        prev_end: date | None = None
        for sl in ordered:
            if sl.start < self.period_start or sl.end > self.period_end:
                raise ValueError("share_slices must fall within [period_start, period_end]")
            if prev_end is not None and sl.start <= prev_end:
                raise ValueError("share_slices cannot overlap")
            prev_end = sl.end
        return self


class SyntheticTruthRecord(_Record):
    """Secret reference truth kept outside candidate-visible storage until outputs freeze."""

    issuer_id: Ref
    initial_closing_cash: Money
    restated_closing_cash: Money
    initial_weighted_shares: PositiveDecimal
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

    @model_validator(mode="after")
    def _unique_filings(self) -> Self:
        ids = [f.filing_id for f in self.filings]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate filing_id in CandidateVisibleBundle")
        return self


def compute_visible_inputs_sha256(
    *,
    cohort_id: str,
    generator_version: str,
    filings: tuple[SyntheticFilingEvent, ...],
    equity_discount_rate: Decimal,
    rounding_tolerance: Decimal,
) -> str:
    """Canonical SHA-256 digest of all candidate-visible inputs and tolerances."""
    payload = {
        "schema": "sanjaya-m92-visible-inputs-v1",
        "cohort_id": cohort_id.strip(),
        "generator_version": generator_version.strip(),
        "equity_discount_rate": str(equity_discount_rate),
        "rounding_tolerance": str(rounding_tolerance),
        "filings": [f.model_dump(mode="json") for f in filings],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256(encoded).hexdigest()


class SealedTruthBundle(_Record):
    """Access-controlled evaluation bundle storing seed, salt and ground truth separately."""

    cohort_id: Ref
    generator_version: Ref
    seed: StrictInt
    secret_salt: SecretSalt
    rounding_tolerance: NonNegative
    visible_inputs_sha256: Digest
    truth: SyntheticTruthRecord
    commitment_sha256: Digest

    @model_validator(mode="after")
    def _commitment_matches(self) -> Self:
        expected = compute_salted_commitment(
            cohort_id=self.cohort_id,
            generator_version=self.generator_version,
            seed=self.seed,
            secret_salt=self.secret_salt,
            rounding_tolerance=self.rounding_tolerance,
            visible_inputs_sha256=self.visible_inputs_sha256,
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

    @model_validator(mode="after")
    def _temporal_order(self) -> Self:
        if self.pre_restatement_as_of >= self.post_restatement_as_of:
            raise ValueError("pre_restatement_as_of must strictly precede post_restatement_as_of")
        if self.post_restatement_as_of > self.frozen_at:
            raise ValueError("post_restatement_as_of cannot postdate frozen_at")
        return self


@dataclass(frozen=True)
class BlindedCheckOutcome:
    """Result of one independent post-reveal arithmetic or invariance check."""

    check_name: str
    passed: bool
    expected: Decimal
    observed: Decimal
    tolerance: Decimal
    detail: str

    def __post_init__(self) -> None:
        if not self.check_name.strip():
            raise SyntheticHistoryError("check_name cannot be empty")
        if not isinstance(self.passed, bool):
            raise SyntheticHistoryError("passed must be bool")
        _check_finite_decimal(self.expected, "expected")
        _check_finite_decimal(self.observed, "observed")
        _check_finite_decimal(self.tolerance, "tolerance", non_negative=True)
        if not self.detail.strip():
            raise SyntheticHistoryError("detail cannot be empty")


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

    def __post_init__(self) -> None:
        if not self.cohort_id.strip() or not self.candidate_id.strip():
            raise SyntheticHistoryError("cohort_id and candidate_id cannot be empty")
        if not isinstance(self.commitment_verified, bool) or not isinstance(self.passed_all, bool):
            raise SyntheticHistoryError("commitment_verified and passed_all must be bool")
        if self.frozen_at.tzinfo is None or self.frozen_at.utcoffset() is None:
            raise SyntheticHistoryError("frozen_at must be timezone-aware")
        if self.revealed_at.tzinfo is None or self.revealed_at.utcoffset() is None:
            raise SyntheticHistoryError("revealed_at must be timezone-aware")
        if self.revealed_at.astimezone(UTC) < self.frozen_at.astimezone(UTC):
            raise SyntheticHistoryError("revealed_at cannot precede frozen_at")
        if not self.checks:
            raise SyntheticHistoryError("checks cannot be empty")
        expected_passed = self.commitment_verified and all(c.passed for c in self.checks)
        if self.passed_all is not expected_passed:
            raise SyntheticHistoryError("passed_all contradicts commitment_verified and checks")


@dataclass(frozen=True)
class FaultMutationReport:
    """Record of whether an injected named fault was caught by independent checks."""

    fault_kind: FaultKind
    detected: bool
    detecting_checks: tuple[str, ...]
    surviving_mutation: bool

    def __post_init__(self) -> None:
        if self.fault_kind not in _VALID_FAULTS:
            raise SyntheticHistoryError(f"unknown fault_kind: {self.fault_kind!r}")
        if not isinstance(self.detected, bool) or not isinstance(self.surviving_mutation, bool):
            raise SyntheticHistoryError("detected and surviving_mutation must be bool")
        if self.detected is not bool(self.detecting_checks):
            raise SyntheticHistoryError("detected must match whether detecting_checks is non-empty")
        if self.surviving_mutation is self.detected:
            raise SyntheticHistoryError("surviving_mutation must be the negation of detected")


def compute_salted_commitment(
    *,
    cohort_id: str,
    generator_version: str,
    seed: int,
    secret_salt: str,
    rounding_tolerance: Decimal,
    visible_inputs_sha256: str,
    truth: SyntheticTruthRecord,
) -> str:
    """Compute canonical SHA-256 salted commitment over the secret evaluation bundle."""
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise SyntheticHistoryError("seed must be an integer, not bool")
    _check_finite_decimal(rounding_tolerance, "rounding_tolerance", non_negative=True)
    payload = {
        "schema": "sanjaya-m92-commitment-v2",
        "cohort_id": cohort_id.strip(),
        "generator_version": generator_version.strip(),
        "seed": seed,
        "secret_salt": secret_salt.strip(),
        "rounding_tolerance": str(rounding_tolerance),
        "visible_inputs_sha256": visible_inputs_sha256.strip(),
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
    _check_finite_decimal(rounding_tolerance, "rounding_tolerance", non_negative=True)

    rng = random.Random(seed)  # noqa: S311
    issuer_id = f"SYNTH-{cohort_id.strip().upper()}-{rng.randint(1000, 9999)}"
    period_start = date(base_year - 1, 4, 1)
    mid_end = date(base_year - 1, 9, 30)
    mid_next = date(base_year - 1, 10, 1)
    period_end = date(base_year, 3, 31)

    initial_known = datetime(base_year, 5, 15, 10, 0, tzinfo=UTC)
    restated_known = initial_known + timedelta(days=90)

    with localcontext(_CTX):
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

    filings = (f1, f2)
    visible_inputs_digest = compute_visible_inputs_sha256(
        cohort_id=cohort_id,
        generator_version=GENERATOR_VERSION,
        filings=filings,
        equity_discount_rate=discount_rate,
        rounding_tolerance=rounding_tolerance,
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
        rounding_tolerance=rounding_tolerance,
        visible_inputs_sha256=visible_inputs_digest,
        truth=truth,
    )
    visible = CandidateVisibleBundle(
        cohort_id=cohort_id,
        generator_version=GENERATOR_VERSION,
        commitment_sha256=commitment,
        filings=filings,
        equity_discount_rate=discount_rate,
        rounding_tolerance=rounding_tolerance,
    )
    sealed = SealedTruthBundle(
        cohort_id=cohort_id,
        generator_version=GENERATOR_VERSION,
        seed=seed,
        secret_salt=secret_salt,
        rounding_tolerance=rounding_tolerance,
        visible_inputs_sha256=visible_inputs_digest,
        truth=truth,
        commitment_sha256=commitment,
    )
    return visible, sealed


class BlindedCohortRegistry:
    """Enforces freeze-before-reveal and fresh seeds/cohorts for adaptive descendants."""

    def __init__(self) -> None:
        self._revealed_cohorts: set[str] = set()
        self._registered_seeds: set[int] = set()
        self._revealed_seeds: set[int] = set()
        self._sealed_by_cohort: dict[str, SealedTruthBundle] = {}

    def register_sealed(self, sealed: SealedTruthBundle) -> None:
        sealed = SealedTruthBundle.model_validate(sealed)
        if sealed.cohort_id in self._sealed_by_cohort or sealed.cohort_id in self._revealed_cohorts:
            raise SyntheticHistoryError(
                f"cohort_id {sealed.cohort_id!r} already registered or revealed"
            )
        if sealed.seed in self._revealed_seeds or sealed.seed in self._registered_seeds:
            raise SyntheticHistoryError(
                f"seed {sealed.seed} already registered or revealed; "
                "adaptive descendants need fresh seeds"
            )
        self._sealed_by_cohort[sealed.cohort_id] = sealed
        self._registered_seeds.add(sealed.seed)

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
        if sealed.seed in self._revealed_seeds:
            raise SyntheticHistoryError(
                f"seed {sealed.seed} already revealed; reuse requires a fresh seed"
            )
        if visible.generator_version != sealed.generator_version:
            raise SyntheticHistoryError("visible generator_version mismatches sealed bundle")
        if visible.rounding_tolerance != sealed.rounding_tolerance:
            raise SyntheticHistoryError("visible rounding_tolerance mismatches sealed bundle")

        actual_visible_digest = compute_visible_inputs_sha256(
            cohort_id=visible.cohort_id,
            generator_version=visible.generator_version,
            filings=visible.filings,
            equity_discount_rate=visible.equity_discount_rate,
            rounding_tolerance=visible.rounding_tolerance,
        )
        if actual_visible_digest != sealed.visible_inputs_sha256:
            raise SyntheticHistoryError("visible inputs digest mismatches sealed bundle commitment")

        recomputed = compute_salted_commitment(
            cohort_id=sealed.cohort_id,
            generator_version=sealed.generator_version,
            seed=sealed.seed,
            secret_salt=sealed.secret_salt,
            rounding_tolerance=sealed.rounding_tolerance,
            visible_inputs_sha256=sealed.visible_inputs_sha256,
            truth=sealed.truth,
        )
        if recomputed != visible.commitment_sha256:
            raise SyntheticHistoryError("revealed bundle fails salted commitment verification")

        # Validate point-in-time evaluation clocks against the filings' known_at timestamps.
        if len(visible.filings) >= 2:
            f_initial, f_restated = visible.filings[0], visible.filings[1]
            if not (f_initial.known_at <= output.pre_restatement_as_of < f_restated.known_at):
                raise SyntheticHistoryError(
                    "pre_restatement_as_of must fall in [initial.known_at, restated.known_at)"
                )
            if output.post_restatement_as_of < f_restated.known_at:
                raise SyntheticHistoryError(
                    "post_restatement_as_of cannot precede restated filing known_at"
                )

        # Mark cohort & seed permanently revealed so adaptive descendants cannot reuse them.
        self._revealed_cohorts.add(sealed.cohort_id)
        self._revealed_seeds.add(sealed.seed)

        tol = sealed.rounding_tolerance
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
            "pre_split_total_equity",
            truth.pre_split_total_equity_value,
            output.pre_split_total_equity_value,
        )
        _check(
            "pre_split_per_share",
            truth.pre_split_per_share_value,
            output.pre_split_per_share_value,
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
        _check(
            "internal_split_total_equity_invariance",
            output.pre_split_total_equity_value,
            output.post_split_total_equity_value,
        )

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
    clean_output = FrozenCandidateOutput.model_validate(clean_output)
    visible = CandidateVisibleBundle.model_validate(visible)
    f1 = visible.filings[0]
    with localcontext(_CTX):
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
        if fault_kind == "unpropagated_correction_fault":
            return clean_output.model_copy(
                update={
                    "post_restatement_closing_cash": clean_output.pre_restatement_closing_cash,
                    "post_restatement_basic_eps": clean_output.pre_restatement_basic_eps,
                }
            )
    raise SyntheticHistoryError(f"unknown fault_kind: {fault_kind!r}")


def evaluate_fault_detection(
    fault_kind: FaultKind,
    report: BlindedEvaluationReport,
) -> FaultMutationReport:
    """Summarise which independent checks caught an injected fault (or flag surviving mutation)."""
    if fault_kind not in _VALID_FAULTS:
        raise SyntheticHistoryError(f"unknown fault_kind: {fault_kind!r}")
    failed = tuple(c.check_name for c in report.checks if not c.passed)
    return FaultMutationReport(
        fault_kind=fault_kind,
        detected=bool(failed),
        detecting_checks=failed,
        surviving_mutation=not failed,
    )


def verify_no_production_engine_imports(module_source: str) -> tuple[str, ...]:
    """AST guardrail verifying the M92 generator avoids importing production calculation helpers."""
    forbidden_modules = frozenset(
        {
            "accounting",
            "per_share",
            "consolidation",
            "valuation_basis",
            "growth_funding",
            "fundamentals",
        }
    )
    tree = ast.parse(module_source)
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if "engines" in parts and any(p in forbidden_modules for p in parts):
                    violations.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            mod_parts = mod.split(".") if mod else []
            imported_names = [a.name for a in node.names]
            if "engines" in mod_parts:
                if any(p in forbidden_modules for p in mod_parts):
                    violations.append(mod)
                for name in imported_names:
                    if name in forbidden_modules or name == "*":
                        violations.append(f"{mod}.{name}" if mod else name)
    return tuple(sorted(set(violations)))
