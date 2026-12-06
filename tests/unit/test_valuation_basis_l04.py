from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from sanjaya.engines.valuation_basis import (
    AnnualCashFlow,
    DiscountRate,
    EquityBridge,
    InflationAssumption,
    MoneyBasis,
    TaxAssumption,
    convert_discount_rate,
    discount_cash_flows,
)

ON = date(2026, 12, 6)
DUE = date(2027, 12, 6)
KNOWN = datetime(2026, 12, 6, 4, tzinfo=UTC)
BASIS = MoneyBasis(claimant="enterprise", currency="INR", prices="nominal", unit_scale="millions")


def rate(**changes: object) -> DiscountRate:
    return DiscountRate.model_validate(
        {
            "basis": BASIS,
            "annual_rate": "0.10",
            "valuation_on": ON,
            "known_at": KNOWN,
            "source_ref": "synthetic-rate-1",
            **changes,
        }
    )


def cash(**changes: object) -> AnnualCashFlow:
    return AnnualCashFlow.model_validate(
        {
            "basis": BASIS,
            "amount": 110,
            "year": 1,
            "paid_on": DUE,
            "known_at": KNOWN,
            "source_ref": "synthetic-flow-1",
            **changes,
        }
    )


def test_enterprise_discount_and_reviewed_equity_bridge() -> None:
    bridge = EquityBridge(
        basis=BASIS,
        on=ON,
        known_at=KNOWN,
        source_ref="synthetic-bridge",
        excess_cash=Decimal(10),
        non_operating_assets=Decimal(5),
        debt=Decimal(20),
        non_controlling_interests=Decimal(3),
        other_claims=Decimal(2),
    )
    result = discount_cash_flows(rate(), (cash(),), as_of=KNOWN, equity_bridge=bridge)
    assert result.enterprise_value == 100
    assert result.equity_value == 90
    assert result.bridge == bridge
    assert result.as_of == KNOWN
    assert result.lines[0].source_ref == "synthetic-flow-1"
    assert result.lines[0].known_at == KNOWN
    assert discount_cash_flows(rate(), (cash(),), as_of=KNOWN).equity_value is None


@pytest.mark.parametrize(
    "field,value",
    [
        ("claimant", "equity"),
        ("currency", "USD"),
        ("prices", "real"),
        ("unit_scale", "crores"),
    ],
)
def test_rate_and_cash_flow_must_have_exact_matching_basis(field: str, value: str) -> None:
    updates: dict[str, str | date] = {field: value}
    if field == "prices":
        updates["price_base_on"] = ON
    mismatch = BASIS.model_copy(update=updates)
    with pytest.raises(ValueError, match="basis"):
        discount_cash_flows(rate(basis=mismatch), (cash(),), as_of=KNOWN)


def test_explicit_inflation_conversion_can_be_applied_only_once() -> None:
    inflation = InflationAssumption(
        currency="INR",
        annual_rate=Decimal("0.05"),
        on=ON,
        known_at=KNOWN,
        source_ref="synthetic-inflation",
    )
    real = rate(
        basis=BASIS.model_copy(update={"prices": "real", "price_base_on": ON}), annual_rate="0.04"
    )
    nominal = convert_discount_rate(real, inflation, target="nominal", as_of=KNOWN)
    assert nominal.annual_rate == Decimal("0.092")
    assert nominal.inflation == inflation
    assert (
        discount_cash_flows(nominal, (cash(amount="109.2"),), as_of=KNOWN).enterprise_value == 100
    )
    with pytest.raises(ValueError, match="already converted"):
        convert_discount_rate(nominal, inflation, target="real", as_of=KNOWN)


def test_dates_and_tax_assumptions_are_checked_without_applying_tax_twice() -> None:
    tax = TaxAssumption(
        ref="tax-case",
        jurisdiction="IN",
        effective_from=ON,
        effective_to=DUE,
        annual_rate=Decimal("0.25"),
        known_at=KNOWN,
    )
    flow = cash(tax_ref=tax.ref)
    result = discount_cash_flows(rate(), (flow,), as_of=KNOWN, taxes=(tax,))
    assert result.tax_assumptions == (tax,)
    assert result.enterprise_value == 100
    with pytest.raises(ValueError, match="tax"):
        discount_cash_flows(
            rate(),
            (flow,),
            as_of=KNOWN,
            taxes=(
                tax.model_copy(
                    update={"effective_from": ON + timedelta(days=1)},
                ),
            ),
        )
    with pytest.raises(ValueError, match="period"):
        discount_cash_flows(rate(), (cash(paid_on=DUE + timedelta(days=1)),), as_of=KNOWN)
    with pytest.raises(ValueError, match="available"):
        discount_cash_flows(rate(), (cash(known_at=KNOWN + timedelta(days=1)),), as_of=KNOWN)


def test_equity_value_comes_directly_from_matching_equity_flows() -> None:
    basis = BASIS.model_copy(update={"claimant": "equity"})
    result = discount_cash_flows(rate(basis=basis), (cash(basis=basis),), as_of=KNOWN)
    assert result.equity_value == 100
    assert result.enterprise_value is None


def test_mandate_rate_and_backdated_forecast_cannot_be_used_as_valuation_inputs() -> None:
    with pytest.raises(ValueError, match="valuation"):
        rate(purpose="mandate")
    late = KNOWN + timedelta(days=1)
    with pytest.raises(ValueError, match="available"):
        discount_cash_flows(rate(), (cash(known_at=late),), as_of=late)


def test_consistent_real_basis_still_requires_the_valuation_dates_price_level() -> None:
    basis = BASIS.model_copy(update={"prices": "real", "price_base_on": ON - timedelta(days=1)})
    with pytest.raises(ValueError, match="valuation-date prices"):
        discount_cash_flows(rate(basis=basis), (cash(basis=basis),), as_of=KNOWN)


def test_converted_rate_retains_original_clock_and_valid_near_boundary_rate() -> None:
    inflation = InflationAssumption(
        currency="INR",
        annual_rate=Decimal(0),
        on=ON,
        known_at=KNOWN,
        source_ref="zero-inflation",
    )
    earlier = KNOWN - timedelta(days=2)
    boundary = rate(
        basis=BASIS.model_copy(update={"prices": "real", "price_base_on": ON}),
        annual_rate="-0.99999999999999999999999999999",
        known_at=earlier,
    )
    converted = convert_discount_rate(boundary, inflation, target="nominal", as_of=KNOWN)
    assert converted.known_at == KNOWN
    assert converted.pre_conversion_known_at == earlier
    assert converted.annual_rate == boundary.annual_rate
    assert (
        discount_cash_flows(converted, (cash(amount="1e-29"),), as_of=KNOWN).enterprise_value == 1
    )
