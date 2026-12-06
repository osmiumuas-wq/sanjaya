"""L09 statutory vs intangible-adjusted, going-concern, and liquidation scenarios (ADR-046)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]

IntangibleScenarioStatus = Literal["available", "unavailable"]
AlternativeValuationMode = Literal["going_concern", "liquidation_recovery"]

ZERO = Decimal("0")
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class ScenarioIntangibleError(ValueError):
    """Illegal additive valuation, missing disclosure check, or ADR-046 invariant breach."""


def _check_finite(value: Decimal, name: str, *, non_negative: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ScenarioIntangibleError(f"{name} must be a finite Decimal")
    if non_negative and value < ZERO:
        raise ScenarioIntangibleError(f"{name} cannot be negative")


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class StatutoryAccountsInput(_Record):
    """Reported statutory accounts paired with optional research capitalisation assumptions."""

    entity_id: Ref
    period: Ref
    reported_ebit_inr_cr: FiniteDecimal
    reported_net_income_inr_cr: FiniteDecimal
    reported_operating_cash_flow_inr_cr: FiniteDecimal
    reported_ending_cash_inr_cr: NonNegativeDecimal
    reported_equity_book_value_inr_cr: FiniteDecimal
    reported_going_concern_value_inr_cr: NonNegativeDecimal
    liquidation_recovery_value_inr_cr: NonNegativeDecimal
    valuation_multiple_on_ebit: PositiveDecimal = Decimal("10")
    research_spend_disclosed: StrictBool
    expensed_research_spend_inr_cr: NonNegativeDecimal | None = None
    useful_life_years: StrictInt | None = Field(default=None, ge=1, le=20)
    prior_research_amortisation_inr_cr: NonNegativeDecimal | None = None
    assumption_source_ref: Ref | None = None

    @model_validator(mode="after")
    def _validate_research_disclosure(self) -> Self:
        if not self.research_spend_disclosed:
            if self.expensed_research_spend_inr_cr is not None:
                raise ValueError(
                    "expensed_research_spend_inr_cr cannot be supplied when undisclosed"
                )
        else:
            if (
                self.expensed_research_spend_inr_cr is None
                or self.useful_life_years is None
                or self.assumption_source_ref is None
            ):
                raise ValueError(
                    "disclosed research capitalisation requires expensed spend, useful_life_years, "
                    "and assumption_source_ref"
                )
        return self


@dataclass(frozen=True)
class LabelledIntangibleScenario:
    """Analytical intangible-capitalisation scenario separated from statutory accounts."""

    scenario_label: str
    status: IntangibleScenarioStatus
    useful_life_years: int | None
    expensed_research_spend_inr_cr: Decimal | None
    capitalisation_amortisation_inr_cr: Decimal | None
    analytical_intangible_asset_inr_cr: Decimal | None
    adjusted_ebit_inr_cr: Decimal | None
    adjusted_operating_cash_flow_inr_cr: Decimal
    adjusted_ending_cash_inr_cr: Decimal
    adjusted_going_concern_value_inr_cr: Decimal | None
    analytical_intangible_is_saleable_asset: bool
    assumption_source_ref: str | None

    def __post_init__(self) -> None:
        if self.scenario_label != "analytical_intangible_capitalisation":
            raise ScenarioIntangibleError("scenario_label must explicitly identify analytical view")
        if self.analytical_intangible_is_saleable_asset is not False:
            raise ScenarioIntangibleError(
                "analytical intangible value is never evidence of a saleable asset"
            )
        _check_finite(
            self.adjusted_operating_cash_flow_inr_cr,
            "adjusted_operating_cash_flow_inr_cr",
        )
        _check_finite(
            self.adjusted_ending_cash_inr_cr,
            "adjusted_ending_cash_inr_cr",
            non_negative=True,
        )
        if self.status == "unavailable":
            if (
                self.expensed_research_spend_inr_cr is not None
                or self.adjusted_ebit_inr_cr is not None
                or self.adjusted_going_concern_value_inr_cr is not None
            ):
                raise ScenarioIntangibleError(
                    "unavailable scenario cannot fabricate adjusted figures"
                )
        else:
            if (
                self.expensed_research_spend_inr_cr is None
                or self.useful_life_years is None
                or self.adjusted_ebit_inr_cr is None
                or self.adjusted_going_concern_value_inr_cr is None
            ):
                raise ScenarioIntangibleError("available scenario requires adjusted metrics")


@dataclass(frozen=True)
class ExclusiveValuationScenarios:
    """Mutually exclusive going-concern vs liquidation modes under ADR-046 conservative floor."""

    statutory_reported_going_concern_inr_cr: Decimal
    analytical_adjusted_going_concern_inr_cr: Decimal | None
    conservative_going_concern_basis_inr_cr: Decimal
    liquidation_recovery_alternative_inr_cr: Decimal
    going_concern_and_liquidation_mutually_exclusive: bool
    combined_additive_proceeds_allowed: bool
    analytical_intangible_is_saleable_asset: bool

    def __post_init__(self) -> None:
        _check_finite(
            self.statutory_reported_going_concern_inr_cr,
            "statutory_reported_going_concern_inr_cr",
            non_negative=True,
        )
        _check_finite(
            self.conservative_going_concern_basis_inr_cr,
            "conservative_going_concern_basis_inr_cr",
            non_negative=True,
        )
        _check_finite(
            self.liquidation_recovery_alternative_inr_cr,
            "liquidation_recovery_alternative_inr_cr",
            non_negative=True,
        )
        if not self.going_concern_and_liquidation_mutually_exclusive:
            raise ScenarioIntangibleError(
                "going-concern and liquidation values must remain mutually exclusive"
            )
        if self.combined_additive_proceeds_allowed is not False:
            raise ScenarioIntangibleError(
                "combined additive going-concern + liquidation proceeds are forbidden"
            )
        if self.analytical_intangible_is_saleable_asset is not False:
            raise ScenarioIntangibleError(
                "analytical intangible value cannot be treated as saleable collateral"
            )
        if self.analytical_adjusted_going_concern_inr_cr is not None:
            _check_finite(
                self.analytical_adjusted_going_concern_inr_cr,
                "analytical_adjusted_going_concern_inr_cr",
                non_negative=True,
            )
            expected_min = min(
                self.statutory_reported_going_concern_inr_cr,
                self.analytical_adjusted_going_concern_inr_cr,
            )
        else:
            expected_min = self.statutory_reported_going_concern_inr_cr
        if self.conservative_going_concern_basis_inr_cr != expected_min:
            raise ScenarioIntangibleError(
                "ADR-046 violation: conservative_going_concern_basis_inr_cr "
                "must be min(reported, adjusted)"
            )


@dataclass(frozen=True)
class ScenarioSeparationReport:
    """Full side-by-side statutory ledger, intangible scenario, and alternative liquidation view."""

    entity_id: str
    period: str
    statutory_filed_figures: Mapping[str, Decimal]
    intangible_scenario: LabelledIntangibleScenario
    exclusive_scenarios: ExclusiveValuationScenarios
    statutory_cash_and_filings_unchanged: bool
    valuation_raised_by_intangible_adjustment: bool


def evaluate_scenario_intangibles(
    inputs: StatutoryAccountsInput,
    *,
    adjusted_valuation_inr_cr: Decimal | None = None,
) -> ScenarioSeparationReport:
    """Evaluate statutory accounts alongside labelled intangible and liquidation alternatives."""
    inputs = StatutoryAccountsInput.model_validate(inputs)
    if adjusted_valuation_inr_cr is not None:
        _check_finite(
            adjusted_valuation_inr_cr,
            "adjusted_valuation_inr_cr",
            non_negative=True,
        )

    statutory_map = MappingProxyType(
        {
            "reported_ebit_inr_cr": inputs.reported_ebit_inr_cr,
            "reported_net_income_inr_cr": inputs.reported_net_income_inr_cr,
            "reported_operating_cash_flow_inr_cr": inputs.reported_operating_cash_flow_inr_cr,
            "reported_ending_cash_inr_cr": inputs.reported_ending_cash_inr_cr,
            "reported_equity_book_value_inr_cr": inputs.reported_equity_book_value_inr_cr,
            "reported_going_concern_value_inr_cr": inputs.reported_going_concern_value_inr_cr,
        }
    )

    if not inputs.research_spend_disclosed:
        intangible = LabelledIntangibleScenario(
            scenario_label="analytical_intangible_capitalisation",
            status="unavailable",
            useful_life_years=None,
            expensed_research_spend_inr_cr=None,
            capitalisation_amortisation_inr_cr=None,
            analytical_intangible_asset_inr_cr=None,
            adjusted_ebit_inr_cr=None,
            adjusted_operating_cash_flow_inr_cr=inputs.reported_operating_cash_flow_inr_cr,
            adjusted_ending_cash_inr_cr=inputs.reported_ending_cash_inr_cr,
            adjusted_going_concern_value_inr_cr=None,
            analytical_intangible_is_saleable_asset=False,
            assumption_source_ref=None,
        )
        conservative_gc = inputs.reported_going_concern_value_inr_cr
        adj_gc: Decimal | None = None
    else:
        spend = inputs.expensed_research_spend_inr_cr
        life = inputs.useful_life_years
        if spend is None or life is None:
            raise ScenarioIntangibleError(
                "disclosed research scenario requires expensed spend and useful_life_years"
            )
        with localcontext(_CTX):
            amort = (
                inputs.prior_research_amortisation_inr_cr
                if inputs.prior_research_amortisation_inr_cr is not None
                else spend / Decimal(life)
            )
            net_ebit_delta = spend - amort
            intangible_asset = max(ZERO, spend - amort)
            adj_ebit = inputs.reported_ebit_inr_cr + net_ebit_delta
            if adjusted_valuation_inr_cr is not None:
                adj_gc = adjusted_valuation_inr_cr
            else:
                adj_gc = max(
                    ZERO,
                    inputs.reported_going_concern_value_inr_cr
                    + net_ebit_delta * inputs.valuation_multiple_on_ebit,
                )
            conservative_gc = min(inputs.reported_going_concern_value_inr_cr, adj_gc)

        intangible = LabelledIntangibleScenario(
            scenario_label="analytical_intangible_capitalisation",
            status="available",
            useful_life_years=inputs.useful_life_years,
            expensed_research_spend_inr_cr=spend,
            capitalisation_amortisation_inr_cr=amort,
            analytical_intangible_asset_inr_cr=intangible_asset,
            adjusted_ebit_inr_cr=adj_ebit,
            adjusted_operating_cash_flow_inr_cr=inputs.reported_operating_cash_flow_inr_cr,
            adjusted_ending_cash_inr_cr=inputs.reported_ending_cash_inr_cr,
            adjusted_going_concern_value_inr_cr=adj_gc,
            analytical_intangible_is_saleable_asset=False,
            assumption_source_ref=inputs.assumption_source_ref,
        )

    exclusive = ExclusiveValuationScenarios(
        statutory_reported_going_concern_inr_cr=inputs.reported_going_concern_value_inr_cr,
        analytical_adjusted_going_concern_inr_cr=adj_gc,
        conservative_going_concern_basis_inr_cr=conservative_gc,
        liquidation_recovery_alternative_inr_cr=inputs.liquidation_recovery_value_inr_cr,
        going_concern_and_liquidation_mutually_exclusive=True,
        combined_additive_proceeds_allowed=False,
        analytical_intangible_is_saleable_asset=False,
    )

    return ScenarioSeparationReport(
        entity_id=inputs.entity_id,
        period=inputs.period,
        statutory_filed_figures=statutory_map,
        intangible_scenario=intangible,
        exclusive_scenarios=exclusive,
        statutory_cash_and_filings_unchanged=(
            intangible.adjusted_operating_cash_flow_inr_cr
            == inputs.reported_operating_cash_flow_inr_cr
            and intangible.adjusted_ending_cash_inr_cr == inputs.reported_ending_cash_inr_cr
        ),
        valuation_raised_by_intangible_adjustment=(
            exclusive.conservative_going_concern_basis_inr_cr
            > inputs.reported_going_concern_value_inr_cr
        ),
    )


def select_exclusive_valuation_scenario(
    report: ScenarioSeparationReport,
    *,
    mode: AlternativeValuationMode,
    attempt_additive_proceeds: bool = False,
) -> Decimal:
    """Return conservative going-concern OR liquidation recovery, refusing additive combination."""
    if attempt_additive_proceeds:
        raise ScenarioIntangibleError(
            "going-concern value and liquidation recoveries are mutually exclusive "
            "alternative scenarios and cannot be added together"
        )
    if mode == "going_concern":
        return report.exclusive_scenarios.conservative_going_concern_basis_inr_cr
    if mode == "liquidation_recovery":
        return report.exclusive_scenarios.liquidation_recovery_alternative_inr_cr
    raise ScenarioIntangibleError(f"invalid AlternativeValuationMode: {mode!r}")
