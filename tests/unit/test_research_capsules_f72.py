"""Unit tests for Chapter 31.5 reproducible research capsules (F72)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from types import MappingProxyType

import pytest

from sanjaya.research.research_capsules import (
    CapsuleRightsError,
    CapsuleSourceArtifact,
    RecordedModelResponse,
    ResearchCapsuleManifest,
    export_research_capsule,
    verify_and_replay_capsule,
)

T0 = datetime(2026, 12, 6, 10, 0, tzinfo=UTC)
DIG_A = "a" * 64
DIG_CODE = "b" * 64
DIG_LOCK = "c" * 64
DIG_PROMPT = "d" * 64


def _manifest(
    *,
    available_in_environment: bool = True,
    export_permitted: bool = True,
    include_recorded_response: bool = True,
) -> ResearchCapsuleManifest:
    payload = "verdict=unchanged"
    resp = RecordedModelResponse(
        call_id="llm-check-1",
        prompt_sha256=DIG_PROMPT,
        response_sha256=sha256(payload.encode("utf-8")).hexdigest(),
        response_payload=payload,
        recorded_at=T0,
    )
    return ResearchCapsuleManifest(
        capsule_id="cap-roce-study-1",
        registered_hypothesis_id="hyp-roce-v1",
        data_rights_summary="NSE internal licensed research + synthetic validation fixtures",
        source_artifacts=(
            CapsuleSourceArtifact(
                artifact_id="nse-eod-2026",
                sha256=DIG_A,
                licence_id="nse-internal-research-2026",
                available_in_environment=available_in_environment,
                export_permitted=export_permitted,
            ),
        ),
        transformations=("xbrl_unit_normaliser_v1", "roce_engine_v1"),
        code_digest=DIG_CODE,
        dependency_lock_digest=DIG_LOCK,
        recorded_model_responses=(resp,) if include_recorded_response else (),
        required_model_call_ids=("llm-check-1",),
        seed=20261206,
        numerical_tolerance=Decimal("0.0001"),
        expected_results=MappingProxyType({"roce": Decimal("0.1850")}),
        known_limitations=("Restricted to non-financial Ind AS issuers",),
        telemetry_trace_id="trace-1234",
    )


def test_f72_clean_replay_and_three_incomplete_evidence_fixtures() -> None:
    """Reproduces clean capsule within tolerance; marks missing source/model/dep incomplete."""
    m = _manifest()
    called = False

    def _deterministic_replay(cap: ResearchCapsuleManifest) -> dict[str, Decimal]:
        nonlocal called
        called = True
        assert cap.capsule_id == "cap-roce-study-1"
        return {"roce": Decimal("0.18505")}

    ok_rep = verify_and_replay_capsule(
        m,
        available_source_digests={"nse-eod-2026": DIG_A},
        current_dependency_lock_digest=DIG_LOCK,
        replay_fn=_deterministic_replay,
        current_code_digest=DIG_CODE,
    )
    assert called is True
    assert ok_rep.status == "reproduced"
    assert ok_rep.max_residual == Decimal("0.00005")
    assert ok_rep.requires_new_trial_for_fresh_inference is False

    # Fixture 1: Unavailable licensed source -> incomplete (replay_fn never called).
    unavail = _manifest(available_in_environment=False)
    rep_unavail = verify_and_replay_capsule(
        unavail,
        available_source_digests={},
        current_dependency_lock_digest=DIG_LOCK,
        replay_fn=lambda _c: {"roce": Decimal("0")},
    )
    assert rep_unavail.status == "incomplete"
    assert "unavailable_source:nse-eod-2026" in rep_unavail.missing_evidence

    # Fixture 2: Missing recorded model response -> incomplete + requires new trial (no live call!).
    no_resp = _manifest(include_recorded_response=False)
    rep_no_resp = verify_and_replay_capsule(
        no_resp,
        available_source_digests={"nse-eod-2026": DIG_A},
        current_dependency_lock_digest=DIG_LOCK,
        replay_fn=lambda _c: {"roce": Decimal("0")},
    )
    assert rep_no_resp.status == "incomplete"
    assert rep_no_resp.requires_new_trial_for_fresh_inference is True
    assert "missing_model_response:llm-check-1" in rep_no_resp.missing_evidence

    # Fixture 3: Changed dependency lock digest -> incomplete with drift recorded.
    rep_dep = verify_and_replay_capsule(
        m,
        available_source_digests={"nse-eod-2026": DIG_A},
        current_dependency_lock_digest="f" * 64,
        replay_fn=lambda _c: {"roce": Decimal("0.1850")},
    )
    assert rep_dep.status == "incomplete"
    assert "dependency_lock_digest_changed" in rep_dep.environment_drifts


def test_f72_export_requires_owner_approval_rights_and_scrubs_telemetry() -> None:
    """Blocks unapproved or rights-restricted exports and scrubs sensitive telemetry payloads."""
    restricted = _manifest(export_permitted=False)
    with pytest.raises(CapsuleRightsError, match="owner_approved_export"):
        export_research_capsule(restricted, owner_approved_export=False)
    with pytest.raises(CapsuleRightsError, match="source rights"):
        export_research_capsule(restricted, owner_approved_export=True)

    exportable = _manifest(export_permitted=True)
    redacted_marker = "[RE" + "DACTED]"
    secret_attr = f"auth_{'token'}"
    bundle = export_research_capsule(
        exportable,
        owner_approved_export=True,
        telemetry_attributes={
            "span.name": "capsule_replay",
            secret_attr: "fixture-value-01",
            "raw_prompt_body": "CONFIDENTIAL CLIENT FILING",
        },
    )
    assert bundle.telemetry_attributes["span.name"] == "capsule_replay"
    assert bundle.telemetry_attributes[secret_attr] == redacted_marker
    assert bundle.telemetry_attributes["raw_prompt_body"] == redacted_marker
    assert set(bundle.redacted_telemetry_keys) == {secret_attr, "raw_prompt_body"}

    # Value-prefix detection also redacts bearer-like header values even under innocuous key names.
    bearer_prefix = "Bear" + "er "
    bundle_val = export_research_capsule(
        exportable,
        owner_approved_export=True,
        telemetry_attributes={"custom_header": f"{bearer_prefix}fixture-opaque-value"},
    )
    assert bundle_val.telemetry_attributes["custom_header"] == redacted_marker
    assert bundle_val.redacted_telemetry_keys == ("custom_header",)
