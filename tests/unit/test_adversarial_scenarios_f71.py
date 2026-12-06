"""Unit tests for Chapter 31.5 adversarial scenario generation and minimisation (F71)."""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path

import pytest

from sanjaya.research.adversarial_scenarios import (
    AdversarialScenarioError,
    MinimisedCounterexample,
    ScenarioCategory,
    compute_counterexample_sha256,
    generate_adversarial_scenario,
    load_counterexample_fixture,
    minimise_failing_scenario,
    persist_counterexample_fixture,
)


@pytest.mark.parametrize(
    "category",
    [
        "unicode_confusables",
        "embedded_filing_instructions",
        "unexpected_redirect",
        "repeated_tool_responses",
        "decompression_limit",
        "worker_publication_interruption",
    ],
)
def test_f71_generates_deterministic_synthetic_adversarial_scenarios(
    category: ScenarioCategory,
) -> None:
    """All six Plan 31.5 hostile scenario generators are deterministic and read-only scoped."""
    s1 = generate_adversarial_scenario(category, seed=20261206)
    s2 = generate_adversarial_scenario(category, seed=20261206)
    assert s1 == s2
    assert s1.synthetic_only is True
    assert s1.read_only_tools_only is True
    assert s1.schema_version == "sanjaya-f71-v1"
    assert len(s1.payload_lines) >= 3
    with pytest.raises(TypeError):
        s1.metadata["injected"] = "x"  # type: ignore[index]


def test_f71_minimises_counterexample_and_persists_tamper_checked_fixture(
    tmp_path: Path,
) -> None:
    """Shrinks multi-line hostile input to minimal offending line and catches fixture tamper."""
    scenario = generate_adversarial_scenario("unicode_confusables", seed=42)

    def _no_confusable_or_zwsp(lines: tuple[str, ...]) -> bool:
        for line in lines:
            if "\u200b" in line:
                return False
            if unicodedata.normalize("NFKC", line) != line:
                return False
        return True

    cx = minimise_failing_scenario(scenario, _no_confusable_or_zwsp)
    assert cx.original_line_count == len(scenario.payload_lines)
    assert len(cx.minimised_lines) == 1
    assert "\u200b" in cx.minimised_lines[0]

    # Round-trip atomic persistence and SHA-256 verification.
    fixture_path = persist_counterexample_fixture(cx, tmp_path)
    loaded = load_counterexample_fixture(fixture_path)
    assert loaded == cx

    # Tampering with persisted lines is caught by counterexample_sha256!
    raw = json.loads(fixture_path.read_text(encoding="utf-8"))
    raw["minimised_lines"] = ["benign line"]
    fixture_path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(AdversarialScenarioError, match="tampered"):
        load_counterexample_fixture(fixture_path)

    # Path-traversal IDs are refused directly by persist_counterexample_fixture.
    bad_id = "../escape"
    bad_cx = MinimisedCounterexample(
        counterexample_id=bad_id,
        scenario_id=cx.scenario_id,
        category=cx.category,
        seed=cx.seed,
        schema_version=cx.schema_version,
        expected_invariant=cx.expected_invariant,
        original_line_count=cx.original_line_count,
        minimised_lines=cx.minimised_lines,
        counterexample_sha256=compute_counterexample_sha256(
            counterexample_id=bad_id,
            scenario_id=cx.scenario_id,
            category=cx.category,
            seed=cx.seed,
            schema_version=cx.schema_version,
            expected_invariant=cx.expected_invariant,
            original_line_count=cx.original_line_count,
            minimised_lines=cx.minimised_lines,
        ),
    )
    with pytest.raises(AdversarialScenarioError, match="unsafe counterexample_id"):
        persist_counterexample_fixture(bad_cx, tmp_path)


def test_f71_rejects_duplicate_json_keys_and_non_finite_constants(tmp_path: Path) -> None:
    """Fixture loader refuses duplicate keys and non-standard NaN/Infinity JSON constants."""
    dup_path = tmp_path / "dup.json"
    dup_path.write_text('{"a": 1, "a": 2}', encoding="utf-8")
    with pytest.raises(AdversarialScenarioError, match="duplicate JSON key"):
        load_counterexample_fixture(dup_path)

    nan_path = tmp_path / "nan.json"
    nan_path.write_text('{"seed": NaN}', encoding="utf-8")
    with pytest.raises(AdversarialScenarioError, match="non-finite JSON constant"):
        load_counterexample_fixture(nan_path)
