"""Dated direct-member consolidation and equity-method attribution bridges."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from fractions import Fraction
from itertools import pairwise
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from sanjaya.engines.accounting import AccountingScopeMeta
from sanjaya.ingest.exchange.eod import IST

Money = Annotated[Decimal, Field(allow_inf_nan=False)]
PositiveMoney = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
Interest = Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
Clock = Annotated[AwareDatetime, AfterValidator(lambda value: value.astimezone(UTC))]
ZERO = Decimal(0)


class _Input(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class ReportedIncome(_Input):
    scope: AccountingScopeMeta
    turnover: PositiveMoney
    profit: Money


class MemberFlow(_Input):
    """Sourced subsidiary flow under one continuous effective interest."""

    income: ReportedIncome
    control_start: date
    control_end: date | None = None
    effective_interest: Interest
    perimeter_ref: Ref | None
    control_known_at: Clock

    @model_validator(mode="after")
    def _valid_control_window(self) -> Self:
        if self.control_end is not None and self.control_end < self.control_start:
            raise ValueError("control_end cannot precede control_start")
        return self


class GroupElimination(_Input):
    """One reviewed transaction elimination and its supplied profit allocation effects."""

    elimination_id: Ref
    seller: Ref
    buyer: Ref
    on: date
    turnover: PositiveMoney
    profit_effect: Money
    nci_effect: Money
    nci_member: Ref | None = None
    source_ref: Ref
    known_at: Clock


class EquityMethodPosition(_Input):
    scope: AccountingScopeMeta
    opening: PositiveMoney
    profit_share: Money
    distributions: PositiveMoney
    other_changes: Money | None
    reported_closing: PositiveMoney | None
    basis_ref: Ref | None
    basis_known_at: Clock
    presentation_turnover: PositiveMoney | None = None


class ExpectedSlice(_Input):
    """A member and interval named in the reviewed consolidation perimeter."""

    member_id: Ref
    start: date
    end: date
    effective_interest: Interest

    @model_validator(mode="after")
    def _valid_window(self) -> Self:
        if self.start > self.end:
            raise ValueError("expected slice start cannot exceed end")
        return self


class ConsolidationCase(_Input):
    parent: ReportedIncome
    perimeter_ref: Ref | None
    basis_known_at: Clock
    parent_basis_ref: Ref | None = None
    parent_profit_adjustment: Money | None = None
    elimination_review_ref: Ref | None = None
    expected_members: tuple[ExpectedSlice, ...] | None = None
    expected_associates: tuple[Ref, ...] | None = None
    members: tuple[MemberFlow, ...] = ()
    associates: tuple[EquityMethodPosition, ...] = ()
    eliminations: tuple[GroupElimination, ...] = ()
    reported_nci: Money | None = None
    reported_included: tuple[Ref, ...] = ()


@dataclass(frozen=True)
class EquityMethodBridge:
    status: Literal["reconciled", "unexplained_residual", "unresolved"]
    expected_closing: Decimal | None = None
    unexplained_residual: Decimal | None = None


@dataclass(frozen=True)
class MemberAttribution:
    member_id: str
    start: date
    end: date
    effective_interest: Decimal
    nci_profit: Decimal
    parent_profit: Decimal
    perimeter_ref: str
    source_vintage: str


@dataclass(frozen=True)
class ConsolidationResult:
    status: Literal["reconstructed", "reported", "unresolved"]
    turnover: Decimal | None = None
    group_profit: Decimal | None = None
    nci_profit: Decimal | None = None
    parent_profit: Decimal | None = None
    associate_profit: Decimal | None = None
    eliminated_turnover: Decimal | None = None
    members: tuple[MemberAttribution, ...] = ()
    applied_eliminations: tuple[GroupElimination, ...] = ()
    associate_positions: tuple[EquityMethodPosition, ...] = ()
    parent_profit_adjustment: Decimal | None = None
    reported_included: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    issues: tuple[str, ...] = ()


def _decimal(value: Fraction) -> Decimal:
    with localcontext(Context(prec=28, rounding=ROUND_HALF_EVEN)):
        return Decimal(value.numerator) / Decimal(value.denominator)


def _utc(at: datetime) -> datetime:
    if at.tzinfo is None or at.utcoffset() is None:
        raise ValueError("consolidation cut-off must be timezone-aware")
    return at.astimezone(UTC)


def _equity_method(position: EquityMethodPosition, cutoff: datetime) -> EquityMethodBridge:
    if (
        position.scope.known_at.astimezone(UTC) > cutoff
        or position.basis_ref is None
        or position.basis_known_at > cutoff
        or position.other_changes is None
        or position.reported_closing is None
    ):
        return EquityMethodBridge("unresolved")
    expected = (
        Fraction(position.opening)
        + Fraction(position.profit_share)
        - Fraction(position.distributions)
        + Fraction(position.other_changes)
    )
    residual = Fraction(position.reported_closing) - expected
    state = (
        "reconciled"
        if expected >= 0 and abs(residual) <= Fraction(position.scope.rounding_tolerance)
        else "unexplained_residual"
    )
    return EquityMethodBridge(state, _decimal(expected), _decimal(residual))


def reconcile_equity_method(
    position: EquityMethodPosition, *, as_of: datetime
) -> EquityMethodBridge:
    return _equity_method(
        EquityMethodPosition.model_validate_json(position.model_dump_json()), _utc(as_of)
    )


def _same_basis(left: AccountingScopeMeta, right: AccountingScopeMeta) -> bool:
    return (left.currency, left.unit_scale, left.framework) == (
        right.currency,
        right.unit_scale,
        right.framework,
    )


def _member_attribution(
    case: ConsolidationCase,
    cutoff: datetime,
) -> tuple[list[MemberAttribution], dict[str, list[ReportedIncome]], list[str]]:
    parent = case.parent.scope
    flows: dict[str, list[ReportedIncome]] = defaultdict(list)
    flows[parent.issuer_id].append(case.parent)
    terms: list[MemberAttribution] = []
    issues: list[str] = []
    for member in case.members:
        scope = member.income.scope
        start = max(parent.period_start, member.control_start)
        end = min(parent.period_end, member.control_end or date.max)
        if (
            scope.issuer_id == parent.issuer_id
            or not _same_basis(parent, scope)
            or scope.basis != "standalone"
            or scope.known_at.astimezone(UTC) > cutoff
            or start > end
            or (scope.period_start, scope.period_end) != (start, end)
            or member.perimeter_ref is None
            or member.control_known_at > cutoff
        ):
            issues.append("subsidiary flow or dated control evidence is incompatible")
            continue
        profit_frac = Fraction(member.income.profit)
        nci_frac = profit_frac * (Fraction(1) - Fraction(member.effective_interest))
        terms.append(
            MemberAttribution(
                scope.issuer_id,
                start,
                end,
                member.effective_interest,
                _decimal(nci_frac),
                _decimal(profit_frac - nci_frac),
                member.perimeter_ref,
                scope.source_vintage,
            )
        )
        flows[scope.issuer_id].append(member.income)
    for group in flows.values():
        group.sort(key=lambda income: income.scope.period_start)
        if any(
            left.scope.period_end >= right.scope.period_start for left, right in pairwise(group)
        ):
            issues.append("overlapping member cash-flow windows")
    return terms, flows, issues


def _equity_method_profit(
    case: ConsolidationCase,
    flows: dict[str, list[ReportedIncome]],
    cutoff: datetime,
) -> tuple[Fraction, list[str]]:
    parent = case.parent.scope
    profit = Fraction(0)
    issues: list[str] = []
    seen = set(flows)
    for associate in case.associates:
        scope = associate.scope
        if (
            scope.issuer_id in seen
            or not _same_basis(parent, scope)
            or (scope.period_start, scope.period_end) != (parent.period_start, parent.period_end)
            or _equity_method(associate, cutoff).status != "reconciled"
        ):
            issues.append("associate roll-forward or period is incompatible")
            continue
        seen.add(scope.issuer_id)
        profit += Fraction(associate.profit_share)
    return profit, issues


def _elimination_issues(
    eliminations: tuple[GroupElimination, ...],
    flows: dict[str, list[ReportedIncome]],
    terms: list[MemberAttribution],
    cutoff: datetime,
) -> list[str]:
    def active_flow(issuer: str, on: date) -> ReportedIncome | None:
        return next(
            (
                part
                for part in flows.get(issuer, ())
                if part.scope.period_start <= on <= part.scope.period_end
            ),
            None,
        )

    issues: list[str] = []
    seen: set[str] = set()
    used: dict[tuple[str, date], Fraction] = defaultdict(lambda: Fraction(0))
    for item in eliminations:
        selling_flow = active_flow(item.seller, item.on)
        if (
            item.seller == item.buyer
            or item.known_at > cutoff
            or active_flow(item.buyer, item.on) is None
            or selling_flow is None
            or item.elimination_id in seen
            or item.known_at.astimezone(IST).date() < item.on
        ):
            issues.append(
                "elimination is duplicated, unavailable or outside the shared control period"
            )
            continue
        seen.add(item.elimination_id)
        if item.nci_effect and (
            item.nci_member not in (item.seller, item.buyer)
            or not any(
                term.member_id == item.nci_member
                and term.start <= item.on <= term.end
                and term.effective_interest < 1
                for term in terms
            )
        ):
            issues.append(
                "non-controlling interest adjustment requires an affected minority interest"
            )
        key = (item.seller, selling_flow.scope.period_start)
        used[key] += Fraction(item.turnover)
        if used[key] > Fraction(selling_flow.turnover):
            issues.append("intragroup turnover exceeds the reported selling flow")
    return issues


def reconcile_consolidation(case: ConsolidationCase, *, as_of: datetime) -> ConsolidationResult:
    """Reconcile supplied direct-member flows with explicit dated elimination evidence."""
    cutoff = _utc(as_of)
    case = ConsolidationCase.model_validate_json(case.model_dump_json())
    parent = case.parent
    if (
        parent.scope.known_at.astimezone(UTC) > cutoff
        or case.basis_known_at > cutoff
        or case.perimeter_ref is None
    ):
        return ConsolidationResult(
            "unresolved", issues=("parent reporting or perimeter unavailable",)
        )
    if parent.scope.basis == "consolidated":
        included = set(case.reported_included)
        if (
            case.reported_nci is None
            or len(included) != len(case.reported_included)
            or parent.scope.issuer_id in included
            or (case.reported_nci != ZERO and not case.reported_included)
        ):
            return ConsolidationResult(
                "unresolved", issues=("reported consolidation basis is inconsistent",)
            )
        parent_profit_frac = Fraction(parent.profit) - Fraction(case.reported_nci)
        return ConsolidationResult(
            "reported",
            parent.turnover,
            parent.profit,
            case.reported_nci,
            _decimal(parent_profit_frac),
            reported_included=case.reported_included,
            evidence_refs=(parent.scope.source_vintage, case.perimeter_ref),
        )
    if (
        case.elimination_review_ref is None
        or case.parent_basis_ref is None
        or case.parent_profit_adjustment is None
        or case.expected_members is None
        or case.expected_associates is None
        or case.reported_nci is not None
        or case.reported_included
    ):
        return ConsolidationResult(
            "unresolved", issues=("standalone base or elimination evidence is incomplete",)
        )
    terms, flows, issues = _member_attribution(case, cutoff)
    actual = Counter((t.member_id, t.start, t.end, t.effective_interest) for t in terms)
    expected = Counter(
        (t.member_id, t.start, t.end, t.effective_interest) for t in case.expected_members
    )
    if actual != expected or Counter(row.scope.issuer_id for row in case.associates) != Counter(
        case.expected_associates
    ):
        issues.append("contributions do not cover the reviewed group perimeter")
    associate_profit, equity_issues = _equity_method_profit(case, flows, cutoff)
    issues.extend(equity_issues)
    issues.extend(_elimination_issues(case.eliminations, flows, terms, cutoff))
    if issues:
        return ConsolidationResult("unresolved", issues=tuple(dict.fromkeys(issues)))
    eliminated = sum((Fraction(item.turnover) for item in case.eliminations), Fraction(0))
    turnover = (
        sum((Fraction(part.turnover) for group in flows.values() for part in group), Fraction(0))
        - eliminated
    )
    profit = (
        sum((Fraction(part.profit) for group in flows.values() for part in group), Fraction(0))
        + associate_profit
    )
    profit += sum((Fraction(item.profit_effect) for item in case.eliminations), Fraction(0))
    profit += Fraction(case.parent_profit_adjustment)
    nci = sum(
        (
            Fraction(member.income.profit) * (Fraction(1) - Fraction(member.effective_interest))
            for member in case.members
        ),
        Fraction(0),
    )
    nci += sum((Fraction(item.nci_effect) for item in case.eliminations), Fraction(0))
    return ConsolidationResult(
        "reconstructed",
        _decimal(turnover),
        _decimal(profit),
        _decimal(nci),
        _decimal(profit - nci),
        _decimal(associate_profit),
        _decimal(eliminated),
        members=tuple(terms),
        applied_eliminations=case.eliminations,
        associate_positions=case.associates,
        parent_profit_adjustment=case.parent_profit_adjustment,
        evidence_refs=tuple(
            dict.fromkeys(
                (
                    parent.scope.source_vintage,
                    case.perimeter_ref,
                    case.parent_basis_ref,
                    case.elimination_review_ref,
                    *(item.source_ref for item in case.eliminations),
                    *(row.scope.source_vintage for row in case.associates),
                    *(row.basis_ref for row in case.associates if row.basis_ref is not None),
                )
            )
        ),
    )
