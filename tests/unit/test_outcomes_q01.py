"""Unit tests for Chapter 35.1 Q01 OutcomeContract and observable target separation."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.ingest.exchange.eod import IST
from sanjaya.research.outcomes import (
    AdjudicationRecord,
    AdjudicationRequiredError,
    ForecastRecord,
    OutcomeContract,
    OutcomeContractError,
    OutcomeIndependenceError,
    OutcomeObservation,
    OutcomeScoreLedger,
    OutcomeTypeMismatchError,
    evaluate_outcome,
)


def _contract(
    *,
    contract_id: str = "oc-cf-3y",
    claim_kind: str = "filed_cash_flow",
    target_quantity: str = "operating_cash_flow_fy29",
    unit: str = "INR_crore",
    horizon_days: int = 1095,
    requires_independent_adjudication: bool = False,
    proxy_interpretation: str | None = None,
    proxy_limits: str | None = None,
) -> OutcomeContract:
    origin = datetime(2026, 4, 1, 9, 0, tzinfo=IST)
    return OutcomeContract(
        contract_id=contract_id,
        claim_kind=claim_kind,  # type: ignore[arg-type]
        target_quantity=target_quantity,
        unit=unit,
        issuer_scope="INE002A01018",
        forecast_origin=origin,
        horizon_days=horizon_days,
        issue_deadline=origin + timedelta(days=7),
        observation_source="NSE_XBRL_AUDITED",
        observation_availability_rule="dissemination_timestamp_of_audited_annual_filing",
        outcome_vintage="first_audited_plus_restatements",
        censoring_policy="delisting_and_merger_reported_explicitly",
        eligible_population="nifty_500_non_financial_2026_04_01",
        baseline="trailing_3y_median_ocf",
        requires_independent_adjudication=requires_independent_adjudication,
        proxy_interpretation=proxy_interpretation,
        proxy_limits=proxy_limits,
    )


def test_q01_three_year_forecast_in_twelve_month_scorer_stays_pending() -> None:
    contract = _contract(contract_id="oc-3y", horizon_days=1095)
    forecast = ForecastRecord(
        forecast_id="fc-3y-1",
        contract_id="oc-3y",
        forecaster_id="model-e12-v1",
        issued_at=contract.forecast_origin + timedelta(days=1),
        point_estimate=Decimal("250.0"),
        lower_bound=Decimal("220.0"),
        upper_bound=Decimal("280.0"),
    )

    # 12-month scorer cutoff (365 days) keeps the 3-year forecast pending.
    at_12m = evaluate_outcome(
        contract,
        forecast,
        scorer_as_of=contract.forecast_origin + timedelta(days=365),
        scorer_horizon_days=365,
    )
    assert at_12m.status == "pending"
    assert at_12m.score_value is None

    # Even if scorer_as_of is later, a 12-month scorer horizon keeps 3-year contract pending.
    wrong_horizon = evaluate_outcome(
        contract,
        forecast,
        scorer_as_of=contract.forecast_origin + timedelta(days=1200),
        scorer_horizon_days=365,
    )
    assert wrong_horizon.status == "pending"


def test_q01_share_price_or_peer_model_for_intrinsic_value_is_rejected() -> None:
    iv_contract = _contract(
        contract_id="oc-iv-1",
        claim_kind="intrinsic_value_scenario",
        target_quantity="per_share_intrinsic_value_range",
        unit="INR_per_share",
        horizon_days=1095,
    )
    iv_forecast = ForecastRecord(
        forecast_id="fc-iv-1",
        contract_id="oc-iv-1",
        forecaster_id="valuation-v1",
        issued_at=iv_contract.forecast_origin + timedelta(days=1),
        lower_bound=Decimal("900"),
        upper_bound=Decimal("1200"),
        is_scenario_envelope=True,
    )

    # Without an empirical label, intrinsic-value scenarios stay explicitly unscorable_scenario.
    unscorable = evaluate_outcome(
        iv_contract,
        iv_forecast,
        scorer_as_of=iv_contract.forecast_origin + timedelta(days=1200),
    )
    assert unscorable.status == "unscorable_scenario"
    assert unscorable.score_value is None

    # Supplying a subsequent share price as ground truth for latent intrinsic value fails closed.
    later_price = OutcomeObservation(
        observation_id="obs-price-1",
        contract_id="oc-iv-1",
        observation_kind="share_price",
        unit="INR_per_share",
        issuer_scope="INE002A01018",
        observed_at=iv_contract.forecast_origin + timedelta(days=1100),
        vintage_label="eod_close_2029",
        source="NSE_CM_EOD",
        value=Decimal("1050"),
    )
    with pytest.raises(OutcomeTypeMismatchError, match="share price is not ground truth"):
        evaluate_outcome(
            iv_contract,
            iv_forecast,
            scorer_as_of=iv_contract.forecast_origin + timedelta(days=1105),
            observation=later_price,
        )

    # Peer model agreement is rejected as non-independent for both scenario & observable contracts.
    peer_obs = OutcomeObservation(
        observation_id="obs-peer-1",
        contract_id="oc-iv-1",
        observation_kind="peer_model_estimate",
        unit="INR_per_share",
        issuer_scope="INE002A01018",
        observed_at=iv_contract.forecast_origin + timedelta(days=1100),
        vintage_label="peer_model_v2",
        source="peer_llm_analyst",
        value=Decimal("1080"),
    )
    with pytest.raises(OutcomeIndependenceError, match="peer model"):
        evaluate_outcome(
            iv_contract,
            iv_forecast,
            scorer_as_of=iv_contract.forecast_origin + timedelta(days=1105),
            observation=peer_obs,
        )


def test_q01_restatement_preserves_original_score_and_appends_new_vintage() -> None:
    ledger = OutcomeScoreLedger()
    contract = _contract(contract_id="oc-ocf-1", horizon_days=365)
    forecast = ForecastRecord(
        forecast_id="fc-ocf-1",
        contract_id="oc-ocf-1",
        forecaster_id="e12-cash-v1",
        issued_at=contract.forecast_origin + timedelta(days=2),
        point_estimate=Decimal("100"),
        lower_bound=Decimal("90"),
        upper_bound=Decimal("110"),
    )
    ledger.register_contract(contract)
    ledger.register_forecast(forecast)

    first_filing = OutcomeObservation(
        observation_id="obs-v1",
        contract_id="oc-ocf-1",
        observation_kind="filed_cash_flow",
        unit="INR_crore",
        issuer_scope="INE002A01018",
        observed_at=contract.forecast_origin + timedelta(days=400),
        vintage_label="audited_fy27_initial",
        source="NSE_XBRL_AUDITED",
        value=Decimal("104"),
    )
    rec1 = ledger.record_score(
        "fc-ocf-1",
        scorer_as_of=contract.forecast_origin + timedelta(days=405),
        observation=first_filing,
    )
    assert rec1.status == "scored"
    assert rec1.score_value == Decimal("4")
    assert rec1.contained_in_interval is True
    assert rec1.is_restatement is False

    # Later restatement must preserve rec1 untouched and append a separately labelled vintage.
    restatement = OutcomeObservation(
        observation_id="obs-v2",
        contract_id="oc-ocf-1",
        observation_kind="filed_cash_flow",
        unit="INR_crore",
        issuer_scope="INE002A01018",
        observed_at=contract.forecast_origin + timedelta(days=520),
        vintage_label="audited_fy27_restated_2027q3",
        source="NSE_XBRL_RESTATED",
        value=Decimal("85"),
        supersedes_observation_id="obs-v1",
    )
    rec2 = ledger.record_score(
        "fc-ocf-1",
        scorer_as_of=contract.forecast_origin + timedelta(days=525),
        observation=restatement,
    )
    assert rec2.status == "scored"
    assert rec2.score_value == Decimal("15")
    assert rec2.contained_in_interval is False
    assert rec2.is_restatement is True
    assert rec2.supersedes_observation_id == "obs-v1"

    history = ledger.scores_for("fc-ocf-1")
    assert len(history) == 2
    assert history[0] == rec1
    assert history[1] == rec2

    # Reusing the same vintage_label is refused.
    dup_vintage = restatement.model_copy(
        update={"observation_id": "obs-v3", "supersedes_observation_id": "obs-v2"}
    )
    with pytest.raises(OutcomeContractError, match="distinct vintage_label"):
        ledger.record_score(
            "fc-ocf-1",
            scorer_as_of=contract.forecast_origin + timedelta(days=530),
            observation=dup_vintage,
        )


def test_q01_qualitative_impairment_requires_independent_adjudication() -> None:
    impairment_contract = _contract(
        contract_id="oc-imp-1",
        claim_kind="business_impairment_judgement",
        target_quantity="permanent_business_impairment_3y",
        unit="binary_event",
        horizon_days=365,
        requires_independent_adjudication=True,
    )
    forecast = ForecastRecord(
        forecast_id="fc-imp-1",
        contract_id="oc-imp-1",
        forecaster_id="analyst-alpha",
        issued_at=impairment_contract.forecast_origin + timedelta(days=1),
        probability=Decimal("0.20"),
    )
    obs_no_adj = OutcomeObservation(
        observation_id="obs-imp-1",
        contract_id="oc-imp-1",
        observation_kind="business_impairment_judgement",
        unit="binary_event",
        issuer_scope="INE002A01018",
        observed_at=impairment_contract.forecast_origin + timedelta(days=380),
        vintage_label="adjudication_v1",
        source="independent_committee",
        value=True,
        adjudication=None,
    )

    # Missing adjudication is rejected.
    with pytest.raises(AdjudicationRequiredError, match="requires independent adjudication"):
        evaluate_outcome(
            impairment_contract,
            forecast,
            scorer_as_of=impairment_contract.forecast_origin + timedelta(days=390),
            observation=obs_no_adj,
        )

    # Self-adjudication by the forecaster is rejected.
    self_adj = AdjudicationRecord(
        adjudication_id="adj-self",
        adjudicator_id="analyst-alpha",
        independent_of_forecaster=True,
        rubric_ref="M91-rubric-v1",
        adjudicated_at=impairment_contract.forecast_origin + timedelta(days=382),
        rationale="Self-assessed impairment.",
    )
    with pytest.raises(AdjudicationRequiredError, match="cannot adjudicate its own"):
        evaluate_outcome(
            impairment_contract,
            forecast,
            scorer_as_of=impairment_contract.forecast_origin + timedelta(days=390),
            observation=obs_no_adj.model_copy(update={"adjudication": self_adj}),
        )

    # Independent adjudication allows proper Brier scoring: (0.20 - 1.0)^2 = 0.64.
    indep_adj = AdjudicationRecord(
        adjudication_id="adj-indep",
        adjudicator_id="committee-m91",
        independent_of_forecaster=True,
        rubric_ref="M91-rubric-v1",
        adjudicated_at=impairment_contract.forecast_origin + timedelta(days=382),
        rationale="Core plant licence revoked with permanent capacity loss.",
    )
    scored = evaluate_outcome(
        impairment_contract,
        forecast,
        scorer_as_of=impairment_contract.forecast_origin + timedelta(days=390),
        observation=obs_no_adj.model_copy(update={"adjudication": indep_adj}),
    )
    assert scored.status == "scored"
    assert scored.score_metric == "brier_score"
    assert scored.score_value == Decimal("0.64")


def test_q01_validation_proxy_limits_lookahead_censoring_and_late_forecast() -> None:
    # Observable proxy requires explicit interpretation and limits.
    with pytest.raises(ValidationError, match="proxy_interpretation"):
        _contract(contract_id="bad-proxy", claim_kind="observable_proxy")

    # Impairment contract cannot disable requires_independent_adjudication.
    with pytest.raises(ValidationError, match="requires_independent_adjudication"):
        _contract(
            contract_id="bad-imp",
            claim_kind="business_impairment_judgement",
            requires_independent_adjudication=False,
        )

    contract = _contract(
        contract_id="oc-ret-1", claim_kind="realised_market_return", unit="ratio", horizon_days=365
    )
    on_time = ForecastRecord(
        forecast_id="fc-ret-1",
        contract_id="oc-ret-1",
        forecaster_id="m1",
        issued_at=contract.forecast_origin + timedelta(days=1),
        point_estimate=Decimal("0.12"),
    )
    late = on_time.model_copy(
        update={
            "forecast_id": "fc-ret-late",
            "issued_at": contract.issue_deadline + timedelta(seconds=1),
        }
    )
    assert (
        evaluate_outcome(
            contract,
            late,
            scorer_as_of=contract.forecast_origin + timedelta(days=400),
        ).status
        == "late_forecast"
    )

    # Future observation relative to scorer_as_of stays pending (no look-ahead).
    obs_future = OutcomeObservation(
        observation_id="obs-fut",
        contract_id="oc-ret-1",
        observation_kind="realised_market_return",
        unit="ratio",
        issuer_scope="INE002A01018",
        observed_at=contract.forecast_origin + timedelta(days=410),
        vintage_label="eod_2027",
        source="NSE_CM_EOD",
        value=Decimal("0.15"),
    )
    assert (
        evaluate_outcome(
            contract,
            on_time,
            scorer_as_of=contract.forecast_origin + timedelta(days=390),
            observation=obs_future,
        ).status
        == "pending"
    )

    # Competing event (delisting/merger) is preserved explicitly without fabricating a numeric loss.
    obs_competing = OutcomeObservation(
        observation_id="obs-delist",
        contract_id="oc-ret-1",
        observation_kind="realised_market_return",
        unit="ratio",
        issuer_scope="INE002A01018",
        observed_at=contract.forecast_origin + timedelta(days=370),
        vintage_label="delisting_event_2027",
        source="NSE_CORPORATE_ACTIONS",
        value=None,
        censoring_status="competing_event",
        censoring_reason="cash acquisition delisting prior to horizon maturity",
    )
    competing = evaluate_outcome(
        contract,
        on_time,
        scorer_as_of=contract.forecast_origin + timedelta(days=380),
        observation=obs_competing,
    )
    assert competing.status == "competing_event"
    assert competing.score_value is None


def test_q01_hardening_scenario_envelope_guard_half_bounds_and_cross_contract_restatement() -> None:
    obs_contract = _contract(contract_id="oc-hard-1", horizon_days=365)
    # Scenario envelope forecast cannot receive empirical scores on an observable contract.
    scen_fc = ForecastRecord(
        forecast_id="fc-scen-misplaced",
        contract_id="oc-hard-1",
        forecaster_id="m1",
        issued_at=obs_contract.forecast_origin + timedelta(days=1),
        lower_bound=Decimal("90"),
        upper_bound=Decimal("110"),
        is_scenario_envelope=True,
    )
    with pytest.raises(OutcomeTypeMismatchError, match="scenario envelope"):
        evaluate_outcome(
            obs_contract,
            scen_fc,
            scorer_as_of=obs_contract.forecast_origin + timedelta(days=400),
        )

    # Half-bounded interval is refused at construction.
    with pytest.raises(ValidationError, match="lower_bound and upper_bound"):
        ForecastRecord(
            forecast_id="fc-half",
            contract_id="oc-hard-1",
            forecaster_id="m1",
            issued_at=obs_contract.forecast_origin + timedelta(days=1),
            point_estimate=Decimal("100"),
            lower_bound=Decimal("90"),
        )

    # Cross-contract restatement and observation_id overwrite are rejected by OutcomeScoreLedger.
    c2 = _contract(contract_id="oc-hard-2", horizon_days=365)
    ledger = OutcomeScoreLedger()
    ledger.register_contract(obs_contract)
    ledger.register_contract(c2)
    f1 = ForecastRecord(
        forecast_id="f1",
        contract_id="oc-hard-1",
        forecaster_id="m1",
        issued_at=obs_contract.forecast_origin + timedelta(days=1),
        point_estimate=Decimal("100"),
    )
    f2 = ForecastRecord(
        forecast_id="f2",
        contract_id="oc-hard-2",
        forecaster_id="m1",
        issued_at=c2.forecast_origin + timedelta(days=1),
        point_estimate=Decimal("100"),
    )
    ledger.register_forecast(f1)
    ledger.register_forecast(f2)

    o1 = OutcomeObservation(
        observation_id="obs-shared-id",
        contract_id="oc-hard-1",
        observation_kind="filed_cash_flow",
        unit="INR_crore",
        issuer_scope="INE002A01018",
        observed_at=obs_contract.forecast_origin + timedelta(days=380),
        vintage_label="v1",
        source="NSE_XBRL",
        value=Decimal("102"),
    )
    ledger.record_score(
        "f1",
        scorer_as_of=obs_contract.forecast_origin + timedelta(days=390),
        observation=o1,
    )
    cross = o1.model_copy(
        update={
            "observation_id": "obs-cross",
            "contract_id": "oc-hard-2",
            "vintage_label": "v2",
            "supersedes_observation_id": "obs-shared-id",
        }
    )
    with pytest.raises(OutcomeTypeMismatchError, match="different contract"):
        ledger.record_score(
            "f2",
            scorer_as_of=c2.forecast_origin + timedelta(days=390),
            observation=cross,
        )
    overwrite = o1.model_copy(update={"vintage_label": "v2", "value": Decimal("999")})
    with pytest.raises(OutcomeContractError, match="conflicting observation"):
        ledger.record_score(
            "f1",
            scorer_as_of=obs_contract.forecast_origin + timedelta(days=395),
            observation=overwrite,
        )
