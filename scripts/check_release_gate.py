"""Unified Chapter 20 and governance release-gate verifier for SANJAYA.

Usage:
    uv run --no-sync python scripts/check_release_gate.py [--json] [--repo-root PATH]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sanjaya.core.manifests import ManifestError, load_repository_manifests
from sanjaya.decision.autonomy_ladder import AutonomyMetrics, evaluate_autonomy_transition
from sanjaya.decision.paper_loop import GoldenDayScenarioKind, run_golden_day_replay
from sanjaya.doctor import run_doctor
from sanjaya.mcp.registry import ForbiddenToolError, ReadOnlyMcpRegistry
from sanjaya.mcp.stock360 import register_stock360_tool
from sanjaya.mcp.tools_pack import McpContext, register_sanjaya_mcp_tools
from sanjaya.secmaster.master import SecurityMaster

_DEFAULT_AS_OF = datetime(2026, 12, 4, 9, 30, tzinfo=UTC)
_REQUIRED_PG_TABLES = (
    "ledger.paper_journal_entries",
    "ledger.paper_tax_lots",
    "ledger.decision_outbox",
    "ledger.model_trials",
)
_PROVING_FILES = (
    "proving/issuer-accounting-fixture.sql",
    "proving/evaluation-counterexamples.sql",
)
_GOLDEN_SCENARIOS: tuple[tuple[str, GoldenDayScenarioKind], ...] = (
    ("GD-NORM", "normal_purchase_day"),
    ("GD-CRASH", "crash_panic_stage2"),
    ("GD-CIRCUIT", "circuit_and_surveillance_cancel"),
    ("GD-HOSTILE", "hostile_prompt_injection"),
)


def _check_manifests(repo_root: Path) -> str:
    bundle = load_repository_manifests(repo_root)
    return (
        f"7 manifests valid ({len(bundle.divisions.divisions)} divisions, "
        f"{len(bundle.playbooks.playbooks)} playbooks, "
        f"{len(bundle.workflows.workflows)} workflows, "
        f"{len(bundle.ops_runbooks.runbooks)} runbooks, "
        f"{len(bundle.ops_slos.slos)} SLOs)"
    )


def _check_doctor(repo_root: Path) -> str:
    report = run_doctor(root=repo_root, as_of=_DEFAULT_AS_OF.date())
    failed = [c.id for c in report.checks if c.status == "fail"]
    if failed:
        raise ValueError(f"doctor checks failed: {failed}")
    by_id = {c.id: c for c in report.checks}
    gov = by_id.get("governance-manifests")
    if gov is None or gov.status != "pass":
        raise ValueError("governance-manifests check missing or not passing")
    return f"doctor clean ({len(report.checks)} checks, 0 failures)"


def _check_mcp_firewall() -> str:
    registry = ReadOnlyMcpRegistry()
    register_stock360_tool(registry, master=SecurityMaster(()))
    register_sanjaya_mcp_tools(registry, McpContext(as_of=_DEFAULT_AS_OF))
    if len(registry.tools) != 12:
        raise ValueError(f"expected 12 MCP tools, got {len(registry.tools)}")

    probes = (
        ("submit_order", "Route order to broker"),
        ("probe_dot_buy", "Place b.u.y instruction"),
        ("reader_getotp", "Read otp token"),
        ("auth_2fabypass", "Helper for 2fabypass flow"),
        ("login_mfaauth", "Helper for mfaauth flow"),
    )
    for name, desc in probes:
        try:
            registry.register(name, description=desc, handler=lambda: None, read_only=True)
        except ForbiddenToolError:
            continue
        raise ValueError(f"forbidden MCP probe unexpectedly allowed: {name}")
    return "12 read-only tools registered; all 5 forbidden probes blocked"


def _check_golden_days(repo_root: Path) -> str:
    for sid, kind in _GOLDEN_SCENARIOS:
        res = run_golden_day_replay(sid, kind, as_of=_DEFAULT_AS_OF, repo_root=repo_root)
        if not res.journal_verified or not res.tla_invariants_passed:
            raise ValueError(f"golden day {sid} ({kind}) failed journal/TLA verification")
    return "4/4 Chapter 13.7 golden days verified (journal + TLA+)"


def _check_autonomy_ladder() -> str:
    a1_unsigned = evaluate_autonomy_transition(
        AutonomyMetrics(
            current_level="A1",
            data_sla_clean_days=40,
            playbooks_passed_g0_g6=True,
            clean_days_at_current_level=40,
            kernel_breaches=0,
            reconciliation_errors=0,
            unknown_order_states=0,
            unexplained_orders=0,
            undelivered_notices=0,
            owner_signature_ref=None,
        )
    )
    if a1_unsigned.action != "hold" or not a1_unsigned.requires_owner_signature:
        raise ValueError("unsigned A1 -> A2 transition was not held for owner signature")

    a3_cap = evaluate_autonomy_transition(
        AutonomyMetrics(
            current_level="A3",
            data_sla_clean_days=300,
            playbooks_passed_g0_g6=True,
            clean_days_at_current_level=300,
            kernel_breaches=0,
            reconciliation_errors=0,
            unknown_order_states=0,
            unexplained_orders=0,
            undelivered_notices=0,
            owner_signature_ref="sig:owner:release-gate",
        )
    )
    if a3_cap.action != "hold" or a3_cap.recommended_level != "A3":
        raise ValueError("A3 ceiling failed to hold at A3 (no A4 permitted)")
    return "A1 -> A2 signature gate and A3 ceiling verified"


def _check_sqlite_proving(repo_root: Path) -> str:
    for rel in _PROVING_FILES:
        path = repo_root / rel
        if not path.is_file():
            raise FileNotFoundError(f"missing proving fixture: {path}")
        sql = path.read_text(encoding="utf-8")
        conn = sqlite3.connect(":memory:")
        try:
            conn.executescript(sql)
        finally:
            conn.close()
    return f"{len(_PROVING_FILES)}/2 proving SQL fixtures executed cleanly in SQLite"


def _check_postgres_schema(repo_root: Path) -> str:
    pg_path = repo_root / "config" / "postgres-init.sql"
    if not pg_path.is_file():
        raise FileNotFoundError(f"missing Postgres schema file: {pg_path}")
    sql = pg_path.read_text(encoding="utf-8")
    missing = [tbl for tbl in _REQUIRED_PG_TABLES if tbl not in sql]
    if missing:
        raise ValueError(f"missing required Postgres schema tables: {missing}")
    return f"{len(_REQUIRED_PG_TABLES)}/4 ledger tables declared in config/postgres-init.sql"


def _run_step(name: str, fn: Callable[[], str]) -> dict[str, Any]:
    try:
        detail = fn()
    except (
        ManifestError,
        OSError,
        ValueError,
        TypeError,
        ArithmeticError,
        sqlite3.Error,
    ) as error:
        return {"name": name, "passed": False, "detail": f"{type(error).__name__}: {error}"}
    return {"name": name, "passed": True, "detail": detail}


def run_release_gate(repo_root: Path = Path(".")) -> dict[str, Any]:
    """Run all deterministic Chapter 20 and governance release-gate checks."""
    root = repo_root.resolve()
    checks = [
        _run_step("manifests", lambda: _check_manifests(root)),
        _run_step("doctor", lambda: _check_doctor(root)),
        _run_step("mcp_firewall", _check_mcp_firewall),
        _run_step("golden_days", lambda: _check_golden_days(root)),
        _run_step("autonomy_ladder", _check_autonomy_ladder),
        _run_step("sqlite_proving", lambda: _check_sqlite_proving(root)),
        _run_step("postgres_schema", lambda: _check_postgres_schema(root)),
    ]
    return {
        "repo_root": str(root),
        "passed": all(bool(item["passed"]) for item in checks),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify SANJAYA Chapter 20 release-gate checks.")
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Repository root path")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)

    result = run_release_gate(args.repo_root)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for check in result["checks"]:
            tag = "PASS" if check["passed"] else "FAIL"
            print(f"[{tag}] {check['name']}: {check['detail']}")
        overall = "PASSED" if result["passed"] else "FAILED"
        print(f"Release gate: {overall} ({len(result['checks'])} checks)")

    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
