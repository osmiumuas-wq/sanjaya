"""Point-in-time accounting EPS using dated outstanding shares and disclosed effects."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from fractions import Fraction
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

from sanjaya.engines.accounting import AccountingScopeMeta
from sanjaya.ingest.exchange.eod import IST

Money = Annotated[Decimal, Field(allow_inf_nan=False)]
Positive = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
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


class _Input(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class ShareInterval(_Input):
    """Actual pre-restatement issued and treasury share counts on inclusive dates."""

    start: date
    end: date
    issued: Annotated[StrictInt, Field(ge=0)]
    treasury: Annotated[StrictInt, Field(ge=0)]
    source_ref: Ref
    known_at: Clock

    @model_validator(mode="after")
    def _valid_interval(self) -> Self:
        if self.end < self.start:
            raise ValueError("share interval end cannot precede start")
        if self.treasury > self.issued:
            raise ValueError("treasury shares cannot exceed issued shares")
        return self


class CapitalChange(_Input):
    change_id: Ref
    kind: Literal["split", "bonus"]
    effective_on: date
    post_shares: Annotated[StrictInt, Field(gt=0)]
    pre_shares: Annotated[StrictInt, Field(gt=0)]
    source_ref: Ref
    known_at: Clock


class PotentialShareEffect(_Input):
    """Issuer-disclosed accounting effects aligned to the vintage's share basis."""

    effect_id: Ref
    weighted_shares: Positive
    profit_adjustment: Money
    continuing_adjustment: Money
    source_ref: Ref
    known_at: Clock
    basis_ref: Ref
    capital_change_ids: tuple[Ref, ...] = ()


class EarningsVintage(_Input):
    scope: AccountingScopeMeta
    attributable_profit: Money
    continuing_profit: Money
    money_multiplier: Positive
    share_intervals: tuple[ShareInterval, ...]
    share_basis_ref: Ref
    dilution_review_ref: Ref | None
    dilution_review_at: Clock | None
    capital_changes: tuple[CapitalChange, ...] = ()
    effects: tuple[PotentialShareEffect, ...] = ()


@dataclass(frozen=True)
class ShareContribution:
    start: date
    end: date
    outstanding: int
    restatement_factor: Fraction
    share_days: Fraction
    source_ref: str


@dataclass(frozen=True)
class EarningsPerShare:
    status: Literal["computed", "basic_only", "unresolved"]
    source_vintage: str | None = None
    share_basis_ref: str | None = None
    weighted_shares: Decimal | None = None
    basic_earnings: Decimal | None = None
    basic_eps: Decimal | None = None
    diluted_shares: Decimal | None = None
    diluted_earnings: Decimal | None = None
    diluted_eps: Decimal | None = None
    diluted_continuing_eps: Decimal | None = None
    included_effects: tuple[str, ...] = ()
    excluded_effects: tuple[str, ...] = ()
    contributions: tuple[ShareContribution, ...] = ()
    capital_changes: tuple[CapitalChange, ...] = ()
    issues: tuple[str, ...] = ()
    disclosed_effects: tuple[PotentialShareEffect, ...] = ()
    currency: str | None = None
    money_multiplier: Decimal | None = None
    dilution_review_ref: str | None = None
    known_at: datetime | None = None


def _to_decimal(value: Fraction) -> Decimal:
    with localcontext(Context(prec=28, rounding=ROUND_HALF_EVEN)):
        return Decimal(value.numerator) / Decimal(value.denominator)


def _reporting_basis(item: EarningsVintage) -> tuple[object, ...]:
    scope = item.scope
    return (
        scope.issuer_id,
        scope.basis,
        scope.currency,
        scope.unit_scale,
        item.money_multiplier,
        scope.framework,
        scope.period_start,
        scope.period_end,
    )


def _contributions(
    vintage: EarningsVintage, *, at: datetime
) -> tuple[ShareContribution, ...] | None:
    scope = vintage.scope
    changes = vintage.capital_changes
    dated = {(item.kind, item.effective_on) for item in changes}
    if (
        len(dated) != len(changes)
        or len({item.change_id for item in changes}) != len(changes)
        or any(
            item.known_at > at
            or item.effective_on > at.astimezone(IST).date()
            or (item.kind == "bonus" and item.post_shares <= item.pre_shares)
            or (item.kind == "split" and item.post_shares == item.pre_shares)
            for item in changes
        )
    ):
        return None
    terms: list[ShareContribution] = []
    next_day = scope.period_start.toordinal()
    end_day = scope.period_end.toordinal()
    for row in sorted(vintage.share_intervals, key=lambda item: item.start):
        if (
            row.start.toordinal() != next_day
            or row.end < row.start
            or row.end > scope.period_end
            or row.treasury > row.issued
            or row.known_at > at
            or row.known_at.astimezone(IST).date() < row.end
        ):
            return None
        factor = Fraction(1)
        for change in changes:
            if row.start < change.effective_on <= row.end:
                return None
            if row.end < change.effective_on:
                factor *= Fraction(change.post_shares, change.pre_shares)
        outstanding = row.issued - row.treasury
        days = (row.end - row.start).days + 1
        terms.append(
            ShareContribution(
                row.start,
                row.end,
                outstanding,
                factor,
                outstanding * days * factor,
                row.source_ref,
            )
        )
        next_day = row.end.toordinal() + 1
    return tuple(terms) if next_day == end_day + 1 else None


def earnings_per_share(versions: Sequence[EarningsVintage], *, as_of: datetime) -> EarningsPerShare:
    """Select the published vintage and reconstruct basic and diluted accounting EPS."""
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("earnings cut-off must be timezone-aware")
    cutoff = as_of.astimezone(UTC)
    validated = [EarningsVintage.model_validate_json(item.model_dump_json()) for item in versions]
    visible = [item for item in validated if item.scope.known_at.astimezone(UTC) <= cutoff]
    if not visible:
        return EarningsPerShare("unresolved", issues=("no published earnings vintage",))
    if len({_reporting_basis(item) for item in visible}) != 1:
        raise ValueError("EPS vintages have incompatible reporting bases")
    at = max(item.scope.known_at.astimezone(UTC) for item in visible)
    newest = [item for item in visible if item.scope.known_at.astimezone(UTC) == at]
    if any(item != newest[0] for item in newest[1:]):
        raise ValueError("ambiguous latest earnings vintage")
    by_vintage: dict[str, EarningsVintage] = {}
    for item in visible:
        if by_vintage.setdefault(item.scope.source_vintage, item) != item:
            raise ValueError("reused source vintage has conflicting earnings or share evidence")
    vintage = newest[0]
    scope = vintage.scope
    terms = _contributions(vintage, at=at)
    share_days = sum((term.share_days for term in terms or ()), Fraction(0))
    if share_days <= 0 or terms is None:
        return EarningsPerShare(
            "unresolved",
            source_vintage=scope.source_vintage,
            share_basis_ref=vintage.share_basis_ref,
            issues=("share history is incomplete, inconsistent or unavailable in this vintage",),
        )
    weighted = share_days / ((scope.period_end - scope.period_start).days + 1)
    scale = Fraction(vintage.money_multiplier)
    total = Fraction(vintage.attributable_profit) * scale
    continuing = Fraction(vintage.continuing_profit) * scale
    effects = vintage.effects
    change_ids = {change.change_id for change in vintage.capital_changes}
    basic = _to_decimal(total / weighted)
    if (
        vintage.dilution_review_ref is None
        or vintage.dilution_review_at is None
        or vintage.dilution_review_at > at
        or vintage.dilution_review_at.astimezone(IST).date() < scope.period_end
        or len({item.effect_id for item in effects}) != len(effects)
        or any(
            item.known_at > at
            or item.known_at.astimezone(IST).date() < scope.period_end
            or item.basis_ref != vintage.share_basis_ref
            or set(item.capital_change_ids) != change_ids
            or len(item.capital_change_ids) != len(change_ids)
            for item in effects
        )
    ):
        return EarningsPerShare(
            "basic_only",
            scope.source_vintage,
            vintage.share_basis_ref,
            _to_decimal(weighted),
            _to_decimal(total),
            basic,
            contributions=terms,
            capital_changes=vintage.capital_changes,
            issues=("dilution review or comparable disclosed effects are unavailable",),
            currency=scope.currency,
            money_multiplier=vintage.money_multiplier,
            known_at=at,
        )
    diluted_shares = weighted
    diluted_total = total
    diluted_continuing = continuing
    included: list[str] = []
    excluded: list[str] = []
    for item in sorted(
        effects,
        key=lambda effect: (
            Fraction(effect.continuing_adjustment) / Fraction(effect.weighted_shares),
            effect.effect_id,
        ),
    ):
        proposed_shares = diluted_shares + Fraction(item.weighted_shares)
        proposed_continuing = diluted_continuing + Fraction(item.continuing_adjustment) * scale
        if proposed_continuing / proposed_shares >= diluted_continuing / diluted_shares:
            excluded.append(item.effect_id)
            continue
        included.append(item.effect_id)
        diluted_shares = proposed_shares
        diluted_continuing = proposed_continuing
        diluted_total += Fraction(item.profit_adjustment) * scale
    return EarningsPerShare(
        status="computed",
        source_vintage=scope.source_vintage,
        share_basis_ref=vintage.share_basis_ref,
        weighted_shares=_to_decimal(weighted),
        basic_earnings=_to_decimal(total),
        basic_eps=basic,
        diluted_shares=_to_decimal(diluted_shares),
        diluted_earnings=_to_decimal(diluted_total),
        diluted_eps=_to_decimal(diluted_total / diluted_shares),
        diluted_continuing_eps=_to_decimal(diluted_continuing / diluted_shares),
        included_effects=tuple(included),
        excluded_effects=tuple(excluded),
        contributions=terms,
        capital_changes=vintage.capital_changes,
        disclosed_effects=effects,
        currency=scope.currency,
        money_multiplier=vintage.money_multiplier,
        dilution_review_ref=vintage.dilution_review_ref,
        known_at=at,
    )
