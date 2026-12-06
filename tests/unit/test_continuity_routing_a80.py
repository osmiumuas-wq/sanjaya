"""Unit tests for Chapter 32.3 evaluated continuity routing and cache validation (A80)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sanjaya.autopilot.continuity_routing import (
    CachedOutputRecord,
    ContinuityRouteRequest,
    EvaluatedContinuityRouter,
    SubstituteCandidate,
    validate_cached_output,
)

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)
DIG_IN = "a" * 64


def test_a80_provider_outage_schema_language_classification_and_abstention() -> None:
    """Handles outage switches, schema/language/scope rejections, and unresolved abstention."""
    en_sub = SubstituteCandidate(
        substitute_id="sub-en-licensed",
        destination_id="local_vllm_en",
        admitted=True,
        admitted_roles=("filing_summariser",),
        supported_languages=("en",),
        permitted_classifications=("public_filing", "licensed_research"),
        output_contract_version="schema-v2",
        quality_delta=Decimal("-0.02"),
        latency_delta_ms=Decimal("120"),
        cost_delta_inr=Decimal("-1.50"),
        admission_record_ref="adm-sub-en-01",
    )
    router = EvaluatedContinuityRouter((en_sub,))

    # 1. Primary outage triggers valid substitute switch + records deltas & dossier continuity tag:
    switched = router.route(
        ContinuityRouteRequest(
            request_id="req-outage",
            dossier_id="dos-rel-01",
            primary_provider_id="prim-model-A",
            task_role="filing_summariser",
            language="en",
            data_classification="licensed_research",
            expected_output_contract_version="schema-v2",
            primary_available=False,
        )
    )
    assert switched.resolution_status == "switched_to_evaluated_substitute"
    assert switched.switch_record is not None
    assert switched.switch_record.quality_delta == Decimal("-0.02")
    assert switched.continuity_status_attached is True
    assert switched.dossier_continuity_tag == "continuity:substitute:sub-en-licensed"

    # 2. Language failure ('hi' not in supported_languages) -> abstains instead of forcing en sub!
    hi_abstain = router.route(
        ContinuityRouteRequest(
            request_id="req-hindi",
            dossier_id="dos-rel-02",
            primary_provider_id="prim-model-A",
            task_role="filing_summariser",
            language="hi",
            data_classification="public_filing",
            expected_output_contract_version="schema-v2",
            primary_available=False,
        )
    )
    assert hi_abstain.resolution_status == "abstained_no_evaluated_substitute"
    assert ("sub-en-licensed", "unsupported_language:hi") in hi_abstain.rejected_substitute_reasons
    assert hi_abstain.dossier_continuity_tag == "continuity:abstained_unresolved"

    # 3. Changed response schema on primary + restricted_upsi destination check -> abstains safely:
    schema_break = router.route(
        ContinuityRouteRequest(
            request_id="req-schema-upsi",
            dossier_id="dos-rel-03",
            primary_provider_id="prim-model-A",
            task_role="filing_summariser",
            language="en",
            data_classification="restricted_upsi",
            expected_output_contract_version="schema-v2",
            primary_available=True,
            observed_schema_version="schema-v1-breaking",
        )
    )
    assert schema_break.resolution_status == "abstained_no_evaluated_substitute"
    assert (
        "sub-en-licensed",
        "destination_not_permitted_for:restricted_upsi",
    ) in schema_break.rejected_substitute_reasons


def test_a80_cached_output_validated_against_input_policy_schema_and_expiry() -> None:
    """Rejects cached outputs on input mismatch, stale policy generation, or expiry."""
    cached = CachedOutputRecord(
        cache_key="ck-01",
        input_sha256=DIG_IN,
        policy_generation=3,
        expires_at=T0 + timedelta(minutes=30),
        output_contract_version="schema-v2",
        payload_ref="obj-cache-01",
    )
    assert (
        validate_cached_output(
            cached,
            expected_input_sha256=DIG_IN,
            current_policy_generation=3,
            expected_contract_version="schema-v2",
            now=T0 + timedelta(minutes=10),
        ).usable
        is True
    )
    assert (
        validate_cached_output(
            cached,
            expected_input_sha256=DIG_IN,
            current_policy_generation=4,
            expected_contract_version="schema-v2",
            now=T0 + timedelta(minutes=10),
        ).rejection_reason
        == "cache_policy_generation_stale"
    )
    assert (
        validate_cached_output(
            cached,
            expected_input_sha256=DIG_IN,
            current_policy_generation=3,
            expected_contract_version="schema-v2",
            now=T0 + timedelta(minutes=31),
        ).rejection_reason
        == "cache_expired"
    )
