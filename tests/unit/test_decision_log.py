"""The decision log is complete, well formed and indexed."""

from __future__ import annotations

import re
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
DECISIONS = REPOSITORY / "docs" / "decisions"
PLAN = REPOSITORY / "MASTER_PLAN.md"

SECTIONS = ("## Status", "## Context", "## Decision", "## Consequences")
RECORD_NAME = re.compile(r"^ADR-(\d{3})-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
PLAN_ROW = re.compile(r"^\| ADR-(\d{3}) \|", re.MULTILINE)
LINK = re.compile(r"\]\((ADR-[\w.-]+\.md)\)")


def _record_paths() -> dict[str, Path]:
    """Every decision record, keyed by its three-digit number."""
    numbered: dict[str, Path] = {}
    for path in sorted(DECISIONS.glob("ADR-*.md")):
        match = RECORD_NAME.match(path.name)
        assert match is not None, f"Unnamed decision record: {path.name}"
        number = match.group(1)
        assert number not in numbered, f"Duplicate decision number: {number}"
        numbered[number] = path
    return numbered


def test_every_plan_decision_has_a_record() -> None:
    planned = set(PLAN_ROW.findall(PLAN.read_text(encoding="utf-8")))
    assert len(planned) == 74
    assert set(_record_paths()) == planned


def test_each_record_keeps_the_four_parts() -> None:
    for number, path in _record_paths().items():
        text = path.read_text(encoding="utf-8")
        assert text.startswith(f"# ADR-{number} "), path.name
        positions = [text.index(f"\n{section}\n") for section in SECTIONS]
        for section in SECTIONS:
            assert text.count(f"\n{section}\n") == 1, f"{path.name}: {section}"
        assert positions == sorted(positions), f"{path.name}: sections out of order"
        status = text.split("## Status", 1)[1].split("## Context", 1)[0].strip()
        assert status, f"{path.name}: empty status"
        assert "Superseded" not in status or "ADR-" in status, path.name


def test_the_index_lists_every_record_and_nothing_else() -> None:
    index = (DECISIONS / "README.md").read_text(encoding="utf-8")
    linked = set(LINK.findall(index))
    assert linked == {path.name for path in _record_paths().values()}
