from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from sanjaya.engines.accounting import AccountingScopeMeta
from sanjaya.engines.consolidation import (
    ConsolidationCase,
    EquityMethodPosition,
    ExpectedSlice,
    GroupElimination,
    MemberFlow,
    ReportedIncome,
    reconcile_consolidation,
    reconcile_equity_method,
)

START = date(2025, 1, 1)
ACQUISITION = date(2025, 7, 1)
DISPOSAL = date(2025, 10, 1)
END = date(2025, 12, 31)
KNOWN = datetime(2026, 1, 10, 9, tzinfo=UTC)


def scope(issuer: str, **changes: object) -> AccountingScopeMeta:
    return AccountingScopeMeta.model_validate(
        {
            "issuer_id": issuer,
            "basis": "standalone",
            "currency": "INR",
            "unit_scale": "millions",
            "period_start": START,
            "period_end": END,
            "known_at": KNOWN,
            "source_vintage": f"fixture:{issuer}",
            "framework": "Ind AS",
            **changes,
        }
    )


def income(issuer: str, *, turnover: int, profit: int, **changes: object) -> ReportedIncome:
    return ReportedIncome(
        scope=scope(issuer, **changes),
        turnover=Decimal(turnover),
        profit=Decimal(profit),
    )


def member(**changes: object) -> MemberFlow:
    return MemberFlow.model_validate(
        {
            "income": income("child", turnover=40, profit=20, period_start=ACQUISITION),
            "control_start": ACQUISITION,
            "effective_interest": "0.8",
            "perimeter_ref": "fixture:board-control",
            "control_known_at": KNOWN,
            **changes,
        }
    )


def case(**changes: object) -> ConsolidationCase:
    # Fixtures declare the case perimeter alongside the amounts under test.
    members = changes.get("members", (member(),))
    assert isinstance(members, tuple)
    associates = changes.get("associates", ())
    assert isinstance(associates, tuple)
    return ConsolidationCase.model_validate(
        {
            "parent": income("parent", turnover=100, profit=30),
            "members": (member(),),
            "perimeter_ref": "fixture:reviewed-perimeter",
            "parent_basis_ref": "fixture:parent-income-net-of-associate-items",
            "elimination_review_ref": "fixture:elimination-review",
            "basis_known_at": KNOWN,
            "eliminations": (),
            "parent_profit_adjustment": Decimal(0),
            "expected_members": tuple(
                ExpectedSlice(
                    member_id=row.income.scope.issuer_id,
                    start=row.control_start,
                    end=row.control_end or END,
                    effective_interest=row.effective_interest,
                )
                for row in members
            ),
            "expected_associates": tuple(row.scope.issuer_id for row in associates),
            **changes,
        }
    )


def test_post_acquisition_income_has_full_turnover_and_split_attribution() -> None:
    elimination = GroupElimination(
        elimination_id="elimination-1",
        seller="parent",
        buyer="child",
        on=ACQUISITION,
        turnover=Decimal(10),
        profit_effect=Decimal(0),
        nci_effect=Decimal(0),
        source_ref="fixture:paired-expense",
        known_at=KNOWN,
    )
    result = reconcile_consolidation(case(eliminations=(elimination,)), as_of=KNOWN)
    assert result.status == "reconstructed"
    assert (result.turnover, result.group_profit) == (130, 50)
    assert (result.nci_profit, result.parent_profit) == (4, 46)
    assert (result.members[0].nci_profit, result.members[0].parent_profit) == (4, 16)
    assert result.members[0].member_id == "child"


def test_changed_ownership_and_disposal_use_their_supplied_earnings_windows() -> None:
    first = member(
        income=income(
            "child",
            turnover=30,
            profit=16,
            period_start=ACQUISITION,
            period_end=DISPOSAL - timedelta(days=1),
        ),
        control_end=DISPOSAL - timedelta(days=1),
    )
    second = member(
        income=income(
            "child", turnover=11, profit=4, period_start=DISPOSAL, period_end=date(2025, 10, 31)
        ),
        effective_interest=Decimal("0.5"),
        control_start=DISPOSAL,
        control_end=date(2025, 10, 31),
    )
    result = reconcile_consolidation(case(members=(first, second)), as_of=KNOWN)
    assert result.nci_profit == Decimal("5.2")
    assert result.parent_profit == Decimal("44.8")
    incompatible = member(income=income("child", turnover=50, profit=39))
    assert (
        reconcile_consolidation(case(members=(incompatible,)), as_of=KNOWN).status == "unresolved"
    )
    after_disposal = GroupElimination(
        elimination_id="elimination-after-disposal",
        seller="child",
        buyer="parent",
        on=END,
        turnover=Decimal(10),
        profit_effect=Decimal(0),
        nci_effect=Decimal(0),
        source_ref="fixture:outside-control",
        known_at=KNOWN,
    )
    assert (
        reconcile_consolidation(
            case(members=(first, second), eliminations=(after_disposal,)), as_of=KNOWN
        ).status
        == "unresolved"
    )


def test_reported_consolidated_total_does_not_add_the_child_again() -> None:
    reported = case(
        parent=income("parent", turnover=130, profit=50, basis="consolidated"),
        reported_nci=Decimal(4),
        reported_included=("child",),
    )
    result = reconcile_consolidation(reported, as_of=KNOWN)
    assert (result.status, result.turnover, result.parent_profit) == ("reported", 130, 46)
    assert result.reported_included == ("child",)


def test_associate_closing_bridge_does_not_gross_up_turnover() -> None:
    associate = EquityMethodPosition(
        scope=scope("associate"),
        opening=Decimal(30),
        profit_share=Decimal(3),
        distributions=Decimal(1),
        other_changes=Decimal(0),
        reported_closing=Decimal(32),
        basis_ref="fixture:equity-method",
        basis_known_at=KNOWN,
        presentation_turnover=Decimal(500),
    )
    bridge = reconcile_equity_method(associate, as_of=KNOWN)
    assert (bridge.status, bridge.expected_closing) == ("reconciled", 32)
    result = reconcile_consolidation(
        case(
            associates=(associate,),
            parent=income("parent", turnover=100, profit=31),
            parent_profit_adjustment=Decimal(-1),
        ),
        as_of=KNOWN,
    )
    assert (result.turnover, result.group_profit, result.parent_profit) == (140, 53, 49)
    assert result.associate_profit == 3
    assert result.associate_positions[0].presentation_turnover == 500


def test_missing_member_does_not_clear_a_reviewed_perimeter() -> None:
    missing_flow = case().model_copy(update={"members": ()})
    result = reconcile_consolidation(missing_flow, as_of=KNOWN)
    assert result.status == "unresolved" and result.turnover is None


def test_future_side_disclosure_cannot_change_published_group_total() -> None:
    reported = case(
        parent=income("parent", turnover=130, profit=50, basis="consolidated"),
        reported_nci=Decimal(4),
        reported_included=("child",),
    )
    later_vintage = member(
        income=income(
            "unknown-later",
            turnover=40,
            profit=20,
            period_start=ACQUISITION,
            known_at=KNOWN + timedelta(days=1),
        ),
    )
    assert reconcile_consolidation(
        reported.model_copy(update={"members": (*reported.members, later_vintage)}),
        as_of=KNOWN,
    ) == reconcile_consolidation(reported, as_of=KNOWN)


def test_nci_adjustment_cannot_be_allocated_to_wholly_owned_member() -> None:
    elimination = GroupElimination(
        elimination_id="adjustment",
        seller="parent",
        buyer="child",
        on=ACQUISITION,
        turnover=Decimal(0),
        profit_effect=Decimal(0),
        nci_effect=Decimal(5),
        nci_member="child",
        source_ref="fixture:paired-effects",
        known_at=KNOWN,
    )
    result = reconcile_consolidation(
        case(members=(member(effective_interest=Decimal(1)),), eliminations=(elimination,)),
        as_of=KNOWN,
    )
    assert result.status == "unresolved"


def test_sale_cannot_be_eliminated_twice_under_different_citations() -> None:
    record = GroupElimination(
        elimination_id="invoice-line-a",
        seller="parent",
        buyer="child",
        on=ACQUISITION,
        turnover=Decimal(10),
        profit_effect=Decimal(0),
        nci_effect=Decimal(0),
        source_ref="fixture:invoice",
        known_at=KNOWN,
    )
    same_sale = record.model_copy(update={"source_ref": "fixture:contract"})
    different_sale = record.model_copy(update={"elimination_id": "invoice-line-b"})
    result = reconcile_consolidation(case(eliminations=(record, same_sale)), as_of=KNOWN)
    assert result.status == "unresolved" and result.eliminated_turnover is None
    result = reconcile_consolidation(case(eliminations=(record, different_sale)), as_of=KNOWN)
    assert result.eliminated_turnover == 20
    assert result.applied_eliminations == (record, different_sale)


@pytest.mark.parametrize(
    "problem",
    [
        "undisclosed_eliminations",
        "currency",
        "future",
        "future_perimeter",
        "future_control",
        "cycle",
        "overlap",
    ],
)
def test_missing_or_incompatible_inputs_cannot_publish_a_total(problem: str) -> None:
    changes: dict[str, object] = {}
    cut = KNOWN
    if problem == "undisclosed_eliminations":
        changes["elimination_review_ref"] = None
    elif problem == "currency":
        changes["members"] = (
            member(
                income=income(
                    "child",
                    turnover=40,
                    profit=20,
                    period_start=ACQUISITION,
                    currency="USD",
                )
            ),
        )
    elif problem == "future":
        cut -= timedelta(seconds=1)
    elif problem == "future_perimeter":
        changes["basis_known_at"] = KNOWN + timedelta(seconds=1)
    elif problem == "future_control":
        changes["members"] = (member(control_known_at=KNOWN + timedelta(seconds=1)),)
    elif problem == "cycle":
        changes["members"] = (
            member(
                income=income(
                    "parent",
                    turnover=40,
                    profit=20,
                    period_start=ACQUISITION,
                )
            ),
        )
    else:
        changes["members"] = (member(), member())
    result = reconcile_consolidation(case(**changes), as_of=cut)
    assert result.status == "unresolved" and result.turnover is None and result.issues


def test_consolidation_resists_low_precision_ambient_decimal_and_empty_nci() -> None:
    from decimal import Inexact, localcontext

    from sanjaya.engines.consolidation import EquityMethodPosition, reconcile_equity_method

    pos = EquityMethodPosition(
        scope=income("assoc", turnover=0, profit=0).scope.model_copy(
            update={"rounding_tolerance": Decimal(0)}
        ),
        opening=Decimal(10000),
        profit_share=Decimal(1),
        distributions=Decimal(0),
        other_changes=Decimal(0),
        reported_closing=Decimal(10000),
        basis_ref="b1",
        basis_known_at=KNOWN,
    )
    with localcontext() as ctx:
        ctx.prec = 4
        ctx.traps[Inexact] = True
        bridge = reconcile_equity_method(pos, as_of=KNOWN)
    assert bridge.status == "unexplained_residual"
    assert bridge.unexplained_residual == Decimal(-1)

    # Reported consolidated basis with non-zero NCI and empty reported_included is unresolved.
    cons_parent = income("parent", turnover=100, profit=50, basis="consolidated")
    bad_reported = ConsolidationCase(
        parent=cons_parent,
        perimeter_ref="perim-1",
        basis_known_at=KNOWN,
        reported_nci=Decimal(10),
        reported_included=(),
    )
    assert reconcile_consolidation(bad_reported, as_of=KNOWN).status == "unresolved"
