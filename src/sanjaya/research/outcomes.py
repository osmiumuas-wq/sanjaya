"""Observable OutcomeContract and target-separation scoring ledger (Chapter 35.1 / Q01).

Implements ADR-074 / Q01:
- Every empirical score requires an explicit ``OutcomeContract`` declaring target quantity,
  unit, issuer/group scope, forecast origin, horizon, issue deadline, observation source,
  availability rule, outcome vintage, censoring/competing-event policy, eligible population
  and baseline.
- Strictly separates filed cash-flow outcomes, realised market returns, qualitative
  business-impairment judgements, observable proxies and latent intrinsic-value scenarios.
- Rejects share prices or peer-model agreements supplied as ground truth for latent
  intrinsic value, enforces independent adjudication for qualitative impairment labels,
  keeps unmatured horizons ``pending``, and preserves original scored vintages alongside
  appended restatement vintages.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)

ClaimKind = Literal[
    "filed_cash_flow",
    "realised_market_return",
    "business_impairment_judgement",
    "intrinsic_value_scenario",
    "observable_proxy",
]
ObservationKind = Literal[
    "filed_cash_flow",
    "realised_market_return",
    "business_impairment_judgement",
    "observable_proxy",
    "share_price",
    "peer_model_estimate",
]
CensoringStatus = Literal["resolved", "censored", "competing_event", "unresolvable"]
ScoreStatus = Literal[
    "scored",
    "pending",
    "censored",
    "competing_event",
    "unresolvable",
    "unscorable_scenario",
    "late_forecast",
]

MAX_HORIZON_DAYS = 365 * 50
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_ZERO = Decimal("0")
_ONE = Decimal("1")


class OutcomeContractError(ValueError):
    """Base error for Q01 outcome contract, typing, independence or ledger violations."""


class OutcomeTypeMismatchError(OutcomeContractError):
    """Raised when an observation kind, unit or issuer scope mismatches its OutcomeContract."""


class OutcomeIndependenceError(OutcomeContractError):
    """Raised when a non-independent or peer-model label is supplied as ground truth."""


class AdjudicationRequiredError(OutcomeContractError):
    """Raised when a qualitative/adjudicated target lacks valid independent adjudication."""


def _clean_text(name: str, value: str) -> str:
    if _CONTROL_CHAR_RE.search(value):
        raise OutcomeContractError(f"{name} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise OutcomeContractError(f"{name} must not be empty")
    return cleaned


def _require_aware(name: str, value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise OutcomeContractError(f"{name} must be timezone-aware")
    return value


def _require_plain_int(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise OutcomeContractError(f"{name} must be an integer, not bool")
    return value


class OutcomeContract(BaseModel):
    """Chapter 35.1 registered contract binding a forecast to one specified observable claim."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    contract_id: str = Field(min_length=1)
    claim_kind: ClaimKind
    target_quantity: str = Field(min_length=1)
    unit: str = Field(min_length=1)
    issuer_scope: str = Field(min_length=1)
    forecast_origin: AwareDatetime
    horizon_days: StrictInt = Field(ge=1, le=MAX_HORIZON_DAYS)
    issue_deadline: AwareDatetime
    observation_source: str = Field(min_length=1)
    observation_availability_rule: str = Field(min_length=1)
    outcome_vintage: str = Field(min_length=1)
    censoring_policy: str = Field(min_length=1)
    eligible_population: str = Field(min_length=1)
    baseline: str = Field(min_length=1)
    requires_independent_adjudication: bool = False
    proxy_interpretation: str | None = None
    proxy_limits: str | None = None

    @field_validator(
        "contract_id",
        "target_quantity",
        "unit",
        "issuer_scope",
        "observation_source",
        "observation_availability_rule",
        "outcome_vintage",
        "censoring_policy",
        "eligible_population",
        "baseline",
    )
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @field_validator("proxy_interpretation", "proxy_limits")
    @classmethod
    def _clean_optional(cls, value: str | None, info: object) -> str | None:
        if value is None:
            return None
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @property
    def horizon_maturity_at(self) -> datetime:
        """Earliest UTC timestamp at which the forecast horizon reaches maturity."""
        return self.forecast_origin.astimezone(UTC) + timedelta(days=self.horizon_days)

    @model_validator(mode="after")
    def _validate_contract_rules(self) -> Self:
        if self.issue_deadline.astimezone(UTC) < self.forecast_origin.astimezone(UTC):
            raise ValueError("issue_deadline cannot precede forecast_origin")
        if self.issue_deadline.astimezone(UTC) > self.horizon_maturity_at:
            raise ValueError("issue_deadline cannot lie past horizon maturity")
        if (
            self.claim_kind == "business_impairment_judgement"
            and not self.requires_independent_adjudication
        ):
            raise ValueError(
                "business_impairment_judgement contracts must set "
                "requires_independent_adjudication=True"
            )
        if self.claim_kind == "observable_proxy" and (
            self.proxy_interpretation is None or self.proxy_limits is None
        ):
            raise ValueError(
                "observable_proxy contracts require proxy_interpretation and proxy_limits"
            )
        return self


class AdjudicationRecord(BaseModel):
    """Independent outcome adjudication record (M91 / Q01) for qualitative labels."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    adjudication_id: str = Field(min_length=1)
    adjudicator_id: str = Field(min_length=1)
    independent_of_forecaster: bool
    rubric_ref: str = Field(min_length=1)
    adjudicated_at: AwareDatetime
    rationale: str = Field(min_length=1)

    @field_validator("adjudication_id", "adjudicator_id", "rubric_ref", "rationale")
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)


class ForecastRecord(BaseModel):
    """One frozen forecast issued under a registered ``OutcomeContract``."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    forecast_id: str = Field(min_length=1)
    contract_id: str = Field(min_length=1)
    forecaster_id: str = Field(min_length=1)
    issued_at: AwareDatetime
    point_estimate: Decimal | None = None
    lower_bound: Decimal | None = None
    upper_bound: Decimal | None = None
    probability: Decimal | None = None
    is_scenario_envelope: bool = False

    @field_validator("forecast_id", "contract_id", "forecaster_id")
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @model_validator(mode="after")
    def _validate_numeric_fields(self) -> Self:
        for attr in ("point_estimate", "lower_bound", "upper_bound", "probability"):
            val = getattr(self, attr)
            if val is not None and not val.is_finite():
                raise ValueError(f"{attr} must be finite")
        if (self.lower_bound is None) != (self.upper_bound is None):
            raise ValueError("lower_bound and upper_bound must both be supplied or both be None")
        if (
            self.lower_bound is not None
            and self.upper_bound is not None
            and self.upper_bound < self.lower_bound
        ):
            raise ValueError("upper_bound cannot be less than lower_bound")
        if self.probability is not None and (self.probability < _ZERO or self.probability > _ONE):
            raise ValueError("probability must lie in [0, 1]")
        if (
            self.point_estimate is None
            and self.probability is None
            and (self.lower_bound is None or self.upper_bound is None)
        ):
            raise ValueError(
                "forecast must supply point_estimate, probability, or a bounded interval"
            )
        return self


class OutcomeObservation(BaseModel):
    """One timestamped, vintage-labelled observation supplied for scoring under Q01."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    observation_id: str = Field(min_length=1)
    contract_id: str = Field(min_length=1)
    observation_kind: ObservationKind
    unit: str = Field(min_length=1)
    issuer_scope: str = Field(min_length=1)
    observed_at: AwareDatetime
    vintage_label: str = Field(min_length=1)
    source: str = Field(min_length=1)
    value: Decimal | bool | None = None
    censoring_status: CensoringStatus = "resolved"
    censoring_reason: str | None = None
    source_independent_of_forecaster: bool = True
    supersedes_observation_id: str | None = None
    adjudication: AdjudicationRecord | None = None

    @field_validator(
        "observation_id",
        "contract_id",
        "unit",
        "issuer_scope",
        "vintage_label",
        "source",
    )
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @field_validator("censoring_reason", "supersedes_observation_id")
    @classmethod
    def _clean_optional(cls, value: str | None, info: object) -> str | None:
        if value is None:
            return None
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @model_validator(mode="after")
    def _validate_observation_invariants(self) -> Self:
        if isinstance(self.value, Decimal) and not self.value.is_finite():
            raise ValueError("observation value must be finite")
        if self.censoring_status == "resolved":
            if self.value is None:
                raise ValueError("resolved observation requires a value")
            if self.censoring_reason is not None:
                raise ValueError("resolved observation cannot carry a censoring_reason")
        else:
            if self.censoring_reason is None:
                raise ValueError("non-resolved observation requires censoring_reason")
            if self.value is not None:
                raise ValueError("non-resolved observation cannot carry a resolved value")
        if self.supersedes_observation_id == self.observation_id:
            raise ValueError("observation cannot supersede itself")
        return self


@dataclass(frozen=True)
class ScoreRecord:
    """Immutable Q01 scoring outcome retaining vintage identity and restatement provenance."""

    forecast_id: str
    contract_id: str
    status: ScoreStatus
    scored_at: datetime
    vintage_label: str | None
    observation_id: str | None
    is_restatement: bool
    supersedes_observation_id: str | None
    score_metric: Literal["absolute_error", "brier_score", "none"]
    score_value: Decimal | None
    contained_in_interval: bool | None
    detail: str

    def __post_init__(self) -> None:
        _clean_text("forecast_id", self.forecast_id)
        _clean_text("contract_id", self.contract_id)
        _clean_text("detail", self.detail)
        if self.vintage_label is not None:
            _clean_text("vintage_label", self.vintage_label)
        if self.observation_id is not None:
            _clean_text("observation_id", self.observation_id)
        if self.supersedes_observation_id is not None:
            _clean_text("supersedes_observation_id", self.supersedes_observation_id)
        _require_aware("scored_at", self.scored_at)
        if self.is_restatement != (self.supersedes_observation_id is not None):
            raise OutcomeContractError(
                "is_restatement must match presence of supersedes_observation_id"
            )
        if (self.score_metric == "none") != (self.score_value is None):
            raise OutcomeContractError("score_metric='none' iff score_value is None")
        if self.score_value is not None:
            if not self.score_value.is_finite() or self.score_value < _ZERO:
                raise OutcomeContractError("score_value must be finite and non-negative")
            if self.score_metric == "brier_score" and self.score_value > _ONE:
                raise OutcomeContractError("brier_score must lie in [0, 1]")
        if self.status == "scored":
            if self.vintage_label is None or self.observation_id is None:
                raise OutcomeContractError(
                    "scored record requires vintage_label and observation_id"
                )
            if self.score_value is None and self.contained_in_interval is None:
                raise OutcomeContractError(
                    "scored record requires score_value or contained_in_interval"
                )
        elif self.status in {"pending", "late_forecast", "unscorable_scenario"}:
            if (
                self.vintage_label is not None
                or self.observation_id is not None
                or self.score_value is not None
                or self.contained_in_interval is not None
                or self.is_restatement
            ):
                raise OutcomeContractError(
                    f"status={self.status!r} cannot carry observation, score or restatement fields"
                )
        else:
            if (
                self.vintage_label is None
                or self.observation_id is None
                or self.score_value is not None
                or self.contained_in_interval is not None
            ):
                raise OutcomeContractError(
                    f"status={self.status!r} requires observation provenance and no numeric score"
                )


def evaluate_outcome(
    contract: OutcomeContract,
    forecast: ForecastRecord,
    *,
    scorer_as_of: datetime,
    observation: OutcomeObservation | None = None,
    scorer_horizon_days: int | None = None,
) -> ScoreRecord:
    """Evaluate one forecast against its ``OutcomeContract`` and optional observation.

    Enforces Chapter 35.1 acceptance rules:
    1. Rejects type mismatches (including share prices supplied for latent intrinsic value
       and scenario envelopes paired with observable contracts).
    2. Rejects peer-model or non-independent labels as ground truth.
    3. Requires independent adjudication for qualitative impairment labels.
    4. Keeps unmatured horizons (e.g. a 3-year forecast fed to a 12-month scorer) ``pending``.
    """
    _require_aware("scorer_as_of", scorer_as_of)
    if scorer_horizon_days is not None:
        _require_plain_int("scorer_horizon_days", scorer_horizon_days)
        if scorer_horizon_days < 1:
            raise OutcomeContractError("scorer_horizon_days must be positive")
    if forecast.contract_id != contract.contract_id:
        raise OutcomeTypeMismatchError(
            f"forecast contract_id {forecast.contract_id!r} != {contract.contract_id!r}"
        )
    if forecast.is_scenario_envelope and contract.claim_kind != "intrinsic_value_scenario":
        raise OutcomeTypeMismatchError(
            "scenario envelope forecast requires an intrinsic_value_scenario contract and "
            "cannot receive empirical coverage labels"
        )

    scorer_utc = scorer_as_of.astimezone(UTC)

    # 1. Latent intrinsic-value scenarios never receive empirical ground-truth labels.
    if contract.claim_kind == "intrinsic_value_scenario":
        if observation is not None:
            if observation.observation_kind == "share_price":
                raise OutcomeTypeMismatchError(
                    "subsequent share price is not ground truth for latent intrinsic value"
                )
            if observation.observation_kind == "peer_model_estimate":
                raise OutcomeIndependenceError(
                    "peer model agreement is not an independent outcome for intrinsic value"
                )
            raise OutcomeTypeMismatchError(
                "latent intrinsic_value_scenario cannot receive empirical ground-truth labels; "
                "use observable component forecasts or a separately labelled observable_proxy"
            )
        return ScoreRecord(
            forecast_id=forecast.forecast_id,
            contract_id=contract.contract_id,
            status="unscorable_scenario",
            scored_at=scorer_utc,
            vintage_label=None,
            observation_id=None,
            is_restatement=False,
            supersedes_observation_id=None,
            score_metric="none",
            score_value=None,
            contained_in_interval=None,
            detail=(
                "scenario envelope retains reconciliation/sensitivity checks only; "
                "no empirical coverage label"
            ),
        )

    # 2. Enforce contract deadline before scoring.
    if forecast.issued_at.astimezone(UTC) > contract.issue_deadline.astimezone(UTC):
        return ScoreRecord(
            forecast_id=forecast.forecast_id,
            contract_id=contract.contract_id,
            status="late_forecast",
            scored_at=scorer_utc,
            vintage_label=None,
            observation_id=None,
            is_restatement=False,
            supersedes_observation_id=None,
            score_metric="none",
            score_value=None,
            contained_in_interval=None,
            detail="forecast issued after contract issue_deadline",
        )

    # 3. Validate supplied observation contract compatibility and independence upfront.
    if observation is not None:
        if observation.contract_id != contract.contract_id:
            raise OutcomeTypeMismatchError(
                f"observation contract_id {observation.contract_id!r} != {contract.contract_id!r}"
            )
        if observation.observation_kind == "peer_model_estimate":
            raise OutcomeIndependenceError(
                "peer model agreement cannot serve as an independent outcome label"
            )
        if not observation.source_independent_of_forecaster:
            raise OutcomeIndependenceError(
                "outcome observation source must be independent of the forecaster"
            )
        if observation.observation_kind != contract.claim_kind:
            raise OutcomeTypeMismatchError(
                f"observation_kind {observation.observation_kind!r} mismatches "
                f"contract claim_kind {contract.claim_kind!r}"
            )
        if observation.unit != contract.unit:
            raise OutcomeTypeMismatchError(
                f"observation unit {observation.unit!r} mismatches contract unit {contract.unit!r}"
            )
        if observation.issuer_scope != contract.issuer_scope:
            raise OutcomeTypeMismatchError(
                f"observation issuer_scope {observation.issuer_scope!r} mismatches "
                f"contract issuer_scope {contract.issuer_scope!r}"
            )
        if observation.observed_at.astimezone(UTC) < contract.forecast_origin.astimezone(UTC):
            raise OutcomeContractError("observation observed_at cannot precede forecast_origin")

    # 4. Unmatured horizon (including feeding a 3-year forecast to a 12-month scorer) stays pending.
    if (
        scorer_horizon_days is not None and scorer_horizon_days < contract.horizon_days
    ) or scorer_utc < contract.horizon_maturity_at:
        return ScoreRecord(
            forecast_id=forecast.forecast_id,
            contract_id=contract.contract_id,
            status="pending",
            scored_at=scorer_utc,
            vintage_label=None,
            observation_id=None,
            is_restatement=False,
            supersedes_observation_id=None,
            score_metric="none",
            score_value=None,
            contained_in_interval=None,
            detail=(
                f"forecast horizon ({contract.horizon_days}d) has not matured at scorer cutoff"
            ),
        )

    # 5. No observation available by scorer_as_of -> pending (no look-ahead leakage).
    if observation is None or observation.observed_at.astimezone(UTC) > scorer_utc:
        return ScoreRecord(
            forecast_id=forecast.forecast_id,
            contract_id=contract.contract_id,
            status="pending",
            scored_at=scorer_utc,
            vintage_label=None,
            observation_id=None,
            is_restatement=False,
            supersedes_observation_id=None,
            score_metric="none",
            score_value=None,
            contained_in_interval=None,
            detail="no observable outcome available on or before scorer_as_of",
        )

    # 6. Non-resolved censoring/competing events are preserved explicitly without fabricated loss.
    if observation.censoring_status != "resolved":
        return ScoreRecord(
            forecast_id=forecast.forecast_id,
            contract_id=contract.contract_id,
            status=observation.censoring_status,
            scored_at=scorer_utc,
            vintage_label=observation.vintage_label,
            observation_id=observation.observation_id,
            is_restatement=observation.supersedes_observation_id is not None,
            supersedes_observation_id=observation.supersedes_observation_id,
            score_metric="none",
            score_value=None,
            contained_in_interval=None,
            detail=observation.censoring_reason or observation.censoring_status,
        )

    # 7. Qualitative/adjudicated outcomes require valid independent adjudication before scoring.
    if contract.requires_independent_adjudication:
        adj = observation.adjudication
        if adj is None:
            raise AdjudicationRequiredError(
                f"contract {contract.contract_id!r} requires independent adjudication "
                "before scoring"
            )
        if not adj.independent_of_forecaster:
            raise AdjudicationRequiredError("adjudication must be independent of the forecaster")
        if adj.adjudicator_id.casefold() == forecast.forecaster_id.casefold():
            raise AdjudicationRequiredError(
                "forecaster cannot adjudicate its own qualitative outcome label"
            )
        if adj.adjudicated_at.astimezone(UTC) < contract.forecast_origin.astimezone(UTC):
            raise OutcomeContractError("adjudicated_at cannot precede forecast_origin")
        if adj.adjudicated_at.astimezone(UTC) > scorer_utc:
            return ScoreRecord(
                forecast_id=forecast.forecast_id,
                contract_id=contract.contract_id,
                status="pending",
                scored_at=scorer_utc,
                vintage_label=None,
                observation_id=None,
                is_restatement=False,
                supersedes_observation_id=None,
                score_metric="none",
                score_value=None,
                contained_in_interval=None,
                detail="independent adjudication not yet available at scorer_as_of",
            )

    # 8. Compute proper score for the resolved observable target.
    obs_val = observation.value
    score_metric: Literal["absolute_error", "brier_score", "none"] = "none"
    score_value: Decimal | None = None
    contained: bool | None = None

    if isinstance(obs_val, bool):
        if forecast.probability is None:
            raise OutcomeTypeMismatchError(
                "boolean event observation requires a probability forecast"
            )
        target_num = _ONE if obs_val else _ZERO
        diff = forecast.probability - target_num
        score_metric = "brier_score"
        score_value = diff * diff
    elif isinstance(obs_val, Decimal):
        if forecast.point_estimate is not None:
            score_metric = "absolute_error"
            score_value = abs(forecast.point_estimate - obs_val)
        if forecast.lower_bound is not None and forecast.upper_bound is not None:
            contained = forecast.lower_bound <= obs_val <= forecast.upper_bound
        if score_value is None and contained is None:
            raise OutcomeTypeMismatchError(
                "numeric observation requires a numeric point_estimate or bounded interval forecast"
            )
    else:
        raise OutcomeContractError("resolved observation value has unsupported type")

    return ScoreRecord(
        forecast_id=forecast.forecast_id,
        contract_id=contract.contract_id,
        status="scored",
        scored_at=scorer_utc,
        vintage_label=observation.vintage_label,
        observation_id=observation.observation_id,
        is_restatement=observation.supersedes_observation_id is not None,
        supersedes_observation_id=observation.supersedes_observation_id,
        score_metric=score_metric,
        score_value=score_value,
        contained_in_interval=contained,
        detail=f"scored cleanly against vintage {observation.vintage_label!r}",
    )


class OutcomeScoreLedger:
    """Append-only Q01 ledger preserving initial scores alongside restatement vintages."""

    def __init__(self) -> None:
        self._contracts: dict[str, OutcomeContract] = {}
        self._forecasts: dict[str, ForecastRecord] = {}
        self._observations: dict[str, OutcomeObservation] = {}
        self._scores: dict[str, list[ScoreRecord]] = {}

    def register_contract(self, contract: OutcomeContract) -> None:
        if contract.contract_id in self._contracts:
            raise OutcomeContractError(f"contract already registered: {contract.contract_id}")
        self._contracts[contract.contract_id] = contract

    def register_forecast(self, forecast: ForecastRecord) -> None:
        if forecast.contract_id not in self._contracts:
            raise OutcomeContractError(f"unknown contract_id: {forecast.contract_id}")
        if forecast.forecast_id in self._forecasts:
            raise OutcomeContractError(f"forecast already registered: {forecast.forecast_id}")
        self._forecasts[forecast.forecast_id] = forecast
        self._scores[forecast.forecast_id] = []

    def record_score(
        self,
        forecast_id: str,
        *,
        scorer_as_of: datetime,
        observation: OutcomeObservation | None = None,
        scorer_horizon_days: int | None = None,
    ) -> ScoreRecord:
        """Evaluate and append a score without mutating or deleting prior scored vintages."""
        try:
            forecast = self._forecasts[forecast_id]
        except KeyError as error:
            raise OutcomeContractError(f"unknown forecast_id: {forecast_id}") from error
        contract = self._contracts[forecast.contract_id]

        existing = self._scores[forecast_id]
        if observation is not None:
            prior_same_id = self._observations.get(observation.observation_id)
            if prior_same_id is not None and prior_same_id != observation:
                raise OutcomeContractError(
                    f"conflicting observation already recorded for {observation.observation_id!r}"
                )
            if any(rec.observation_id == observation.observation_id for rec in existing):
                raise OutcomeContractError(
                    f"observation {observation.observation_id!r} already recorded for "
                    f"{forecast_id!r}"
                )
            if existing and observation.supersedes_observation_id is None:
                raise OutcomeContractError(
                    f"subsequent vintage for {forecast_id!r} must declare supersedes_observation_id"
                )
            if observation.supersedes_observation_id is not None:
                prior_obs = self._observations.get(observation.supersedes_observation_id)
                if prior_obs is None:
                    raise OutcomeContractError(
                        "restatement supersedes unknown observation_id: "
                        f"{observation.supersedes_observation_id}"
                    )
                if prior_obs.contract_id != contract.contract_id:
                    raise OutcomeTypeMismatchError(
                        "restatement cannot supersede an observation from a different contract"
                    )
                if not any(
                    rec.observation_id == observation.supersedes_observation_id for rec in existing
                ):
                    raise OutcomeContractError(
                        "restatement must supersede an observation previously recorded for "
                        f"{forecast_id!r}"
                    )
                if observation.observed_at.astimezone(UTC) < prior_obs.observed_at.astimezone(UTC):
                    raise OutcomeContractError(
                        "restatement observed_at cannot precede superseded observation"
                    )
                if observation.vintage_label == prior_obs.vintage_label:
                    raise OutcomeContractError(
                        "restatement must carry a distinct vintage_label from the original"
                    )
            if any(
                rec.vintage_label == observation.vintage_label
                for rec in existing
                if rec.vintage_label is not None
            ):
                raise OutcomeContractError(
                    f"vintage {observation.vintage_label!r} already recorded for {forecast_id!r}"
                )

        record = evaluate_outcome(
            contract,
            forecast,
            scorer_as_of=scorer_as_of,
            observation=observation,
            scorer_horizon_days=scorer_horizon_days,
        )
        if observation is not None and record.status in {
            "scored",
            "censored",
            "competing_event",
            "unresolvable",
        }:
            self._observations[observation.observation_id] = observation
            existing.append(record)
        return record

    def scores_for(self, forecast_id: str) -> tuple[ScoreRecord, ...]:
        """Return all immutable score vintages recorded for ``forecast_id`` in append order."""
        try:
            return tuple(self._scores[forecast_id])
        except KeyError as error:
            raise OutcomeContractError(f"unknown forecast_id: {forecast_id}") from error
