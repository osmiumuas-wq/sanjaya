"""The repository skeleton matches MASTER_PLAN.md 19.2 and 19.11."""

import importlib
import tomllib
from pathlib import Path

import pytest

import sanjaya

ROOT = Path(__file__).resolve().parents[2]

PACKAGES = [
    # 19.2
    "core",
    "secmaster",
    "ingest",
    "docs",
    "kg",
    "engines",
    "features",
    "models",
    "research",
    "backtest",
    "ledger",
    "agents",
    "portfolio",
    "risk",
    "execution",
    "tax",
    "alerts",
    "api",
    "mcp",
    "orchestration",
    # 19.11
    "tape",
    "odds",
    "value",
    "adapters",
    "decision",
    "autopilot",
    "standing",
    "workflow",
]
INGEST_CONNECTORS = ["broker", "exchange", "govt", "news", "altdata"]
FOLDERS = [
    "config",
    "constitution",
    "third_party",
    "skills",
    "workflows",
    "playbooks",
    "divisions",
    "sessions",
    "proving",
    "ops",
    "ui",
    "notebooks",
    "docs/decisions",
]


@pytest.mark.parametrize("name", PACKAGES)
def test_subpackage_imports_and_says_what_it_is_for(name: str) -> None:
    module = importlib.import_module(f"sanjaya.{name}")
    assert module.__doc__, f"sanjaya.{name} needs a docstring"


@pytest.mark.parametrize("name", INGEST_CONNECTORS)
def test_ingest_connector_imports(name: str) -> None:
    module = importlib.import_module(f"sanjaya.ingest.{name}")
    assert module.__doc__, f"sanjaya.ingest.{name} needs a docstring"


@pytest.mark.parametrize("folder", FOLDERS)
def test_top_level_folder_exists(folder: str) -> None:
    assert (ROOT / folder).is_dir(), f"missing folder: {folder}"


def test_version_matches_pyproject() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["version"] == sanjaya.__version__


def test_python_is_pinned_to_312() -> None:
    assert (ROOT / ".python-version").read_text(encoding="utf-8").strip() == "3.12"
