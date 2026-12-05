"""The formal specification and its mutation control cannot rot silently.

TLC needs Java and the pinned jar, so it runs through ``scripts/check_formal.py``
and CI rather than in this suite. These tests are offline and check what makes that
run meaningful: the configuration names real invariants, the model instantiates the
specification, and every mutant still matches the specification exactly once.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from scripts.check_formal import CONFIG, LOCK, MODEL, MUTANTS, SPEC

DEFINITION = re.compile(r"^([A-Z][A-Za-z0-9_]*) ==$", re.MULTILINE)
INVARIANT_LINE = re.compile(r"^    (\w+)$", re.MULTILINE)


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _listed_invariants() -> list[str]:
    section = _text(CONFIG).split("INVARIANTS", 1)[1]
    return INVARIANT_LINE.findall(section)


def test_the_configuration_checks_real_invariants() -> None:
    listed = _listed_invariants()
    defined = set(DEFINITION.findall(_text(SPEC)))
    assert listed, "the configuration lists no invariants"
    assert set(listed) <= defined, set(listed) - defined
    assert {
        "TypeOK",
        "NoOrderWithoutNotice",
        "NoPositionAboveCap",
        "NoShortPosition",
        "NoLeverage",
        "NoExecutableAfterKill",
    } <= set(listed)


def _specified_variables() -> list[str]:
    section = _text(SPEC).split("VARIABLES", 1)[1].split("vars ==", 1)[0]
    names: list[str] = []
    for line in section.splitlines():
        code = line.split("\\*", 1)[0].strip().rstrip(",")
        if code:
            names.append(code)
    return names


def test_the_model_instantiates_every_specified_variable() -> None:
    names = _specified_variables()
    assert names == [
        "cash",
        "position",
        "session",
        "killed",
        "status",
        "delivered",
        "standing",
        "frozen",
    ]
    model = _text(MODEL)
    assert "INSTANCE OrderStateMachine WITH" in model
    for name in names:
        assert f"    {name} <- {name}," in model, name


def test_every_mutant_still_matches_the_specification_once() -> None:
    specification = _text(SPEC)
    listed = set(_listed_invariants())
    assert len(MUTANTS) >= 4
    for name, edits, invariant in MUTANTS:
        assert edits, name
        assert invariant in listed, (name, invariant)
        mutated = specification
        for old, new in edits:
            assert old != new, name
            assert mutated.count(old) == 1, name
            mutated = mutated.replace(old, new)
        assert mutated != specification


def test_the_tool_pin_is_complete() -> None:
    lock = json.loads(_text(LOCK))
    assert re.fullmatch(r"[0-9a-f]{64}", lock["sha256"])
    assert lock["bytes"] > 0
    assert lock["url"].startswith("https://")
    assert lock["version"] in lock["url"]
