"""sanjaya-doctor v0: honest health checks and a static dashboard (T0.12).

A check that cannot run is `unavailable`, never `pass`. The doctor reports what the
repository can prove today and names the evidence it does not yet have.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from sanjaya.core.manifests import load_repository_manifests
from sanjaya.core.settings import SettingsError, load_settings
from sanjaya.execution.market_structure import load_market_structure
from sanjaya.ingest.exchange.eod import IST, loads_strict_json
from sanjaya.ledger.audit import AuditChainError, AuditLog
from sanjaya.quality import BarQualityReport, check_bars
from sanjaya.reconciliation import ReconciliationReport
from sanjaya.restore import RestoreReport
from sanjaya.risk.models import KernelConfig, OrderStateSnapshot, verify_tla_invariants
from sanjaya.secmaster import TradingCalendar
from sanjaya.standing.standing_book import StandingBookSnapshot, verify_standing_book_snapshot

CheckStatus = Literal["pass", "warn", "fail", "unavailable"]
ReportStatus = Literal["healthy", "degraded", "incomplete", "failed"]
MAX_DOCTOR_FILE_BYTES = 20_000_000

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def _sanitize_terminal_text(text: str) -> str:
    without_ansi = _ANSI_ESCAPE_RE.sub("", text)
    return _CTRL_CHARS_RE.sub(" ", without_ansi)


def _read_bounded_bytes(path: Path) -> bytes:
    size = path.stat().st_size
    if size <= 0 or size > MAX_DOCTOR_FILE_BYTES:
        raise ValueError(f"file size out of bounds ({size} bytes)")
    return path.read_bytes()


def _load_strict_json_file(path: Path) -> object:
    raw = _read_bounded_bytes(path)
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    return loads_strict_json(raw)


class Check(BaseModel):
    """One doctor check; `unavailable` means the evidence does not exist yet."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    status: CheckStatus
    detail: str = Field(min_length=1)
    findings: tuple[str, ...] = ()


def _overall(checks: Sequence[Check]) -> ReportStatus:
    statuses = {check.status for check in checks}
    if "fail" in statuses:
        return "failed"
    if "warn" in statuses:
        return "degraded"
    if "unavailable" in statuses:
        return "incomplete"
    return "healthy"


class DoctorReport(BaseModel):
    """The complete v0 report; no wall-clock secret is included."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    generated_at: AwareDatetime
    as_of: date
    checks: tuple[Check, ...] = Field(min_length=1)
    status: ReportStatus

    @model_validator(mode="after")
    def _status_matches_checks(self) -> Self:
        expected = _overall(self.checks)
        if self.status != expected:
            raise ValueError(f"status must be {expected} for these checks")
        return self


def _configuration(env_file: Path | None, environ: Mapping[str, str] | None) -> Check:
    try:
        settings = load_settings(env_file=env_file, environ=environ)
    except SettingsError:
        return Check(
            id="configuration",
            status="fail",
            detail="settings could not be loaded safely",
        )
    return Check(
        id="configuration",
        status="pass",
        detail=f"settings loaded; {len(settings.secrets())} secret fields masked",
    )


def _market_structure(root: Path) -> Check:
    try:
        structure = load_market_structure(root / "config" / "market_structure.json")
    except (OSError, ValueError, TypeError, ArithmeticError, RecursionError) as error:
        return Check(
            id="market-structure",
            status="fail",
            detail=f"registry failed: {error}",
        )
    return Check(
        id="market-structure",
        status="pass",
        detail=(
            f"{len(structure.breaks)} breaks, {len(structure.costs)} costs, "
            f"{len(structure.sessions)} regimes"
        ),
    )


def _finding_lines(report: BarQualityReport) -> tuple[str, ...]:
    lines = tuple(
        f"{issue.code}: {issue.subject} - {issue.message}" for issue in report.issues[:12]
    )
    if len(report.issues) > 12:
        lines += (f"... {len(report.issues) - 12} more",)
    return lines


def _price_data(
    bars_path: Path | None,
    calendar_path: Path | None,
    as_of: date,
    max_age_days: int,
) -> Check:
    if bars_path is None:
        return Check(
            id="price-data",
            status="unavailable",
            detail="no bar file supplied; T0.10 has no licensed price source",
        )
    try:
        payload = _load_strict_json_file(bars_path)
        rows = payload["bars"] if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            raise ValueError("the bar payload must be a list or an object with a bars list")
        calendar = TradingCalendar.from_json(calendar_path) if calendar_path else None
        report = check_bars(
            rows,
            as_of=as_of,
            max_age_days=max_age_days,
            calendar=calendar,
        )
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, RecursionError) as error:
        return Check(
            id="price-data",
            status="fail",
            detail=f"bar check failed: {error}",
        )
    if report.rows == 0 or report.accepted == 0:
        return Check(
            id="price-data",
            status="fail",
            detail=("bar file is empty" if report.rows == 0 else f"0/{report.rows} bars accepted"),
            findings=_finding_lines(report),
        )
    errors = sum(1 for issue in report.issues if issue.severity == "error")
    warnings = sum(1 for issue in report.issues if issue.severity == "warning")
    if report.status == "failed":
        status: CheckStatus = "fail"
    elif report.status == "degraded":
        status = "warn"
    else:
        status = "pass"
    return Check(
        id="price-data",
        status=status,
        detail=(
            f"{report.accepted}/{report.rows} bars accepted; {errors} errors, {warnings} warnings"
        ),
        findings=_finding_lines(report),
    )


def _reconciliation(path: Path | None, as_of: date) -> Check:
    if path is None:
        return Check(
            id="reconciliation",
            status="unavailable",
            detail="no second-source report supplied; T0.14 still needs a licensed source",
        )
    try:
        report = ReconciliationReport.model_validate(_load_strict_json_file(path))
    except (OSError, ValueError, TypeError, ArithmeticError, RecursionError) as error:
        return Check(
            id="reconciliation",
            status="fail",
            detail=f"reconciliation report could not be read: {error}",
        )
    if report.as_of != as_of:
        return Check(
            id="reconciliation",
            status="fail",
            detail=(
                f"report cutoff {report.as_of.isoformat()} does not match doctor cutoff "
                f"{as_of.isoformat()}"
            ),
        )
    findings = tuple(
        f"{issue.code}: {issue.subject} - {issue.message}" for issue in report.issues[:12]
    )
    if len(report.issues) > 12:
        findings += (f"... {len(report.issues) - 12} more",)
    has_warning = any(issue.severity == "warning" for issue in report.issues)
    has_error = any(issue.severity == "error" for issue in report.issues)
    if report.status != "passed" or has_error:
        status: CheckStatus = "fail"
    elif has_warning:
        status = "warn"
    else:
        status = "pass"
    return Check(
        id="reconciliation",
        status=status,
        detail=(
            f"{report.status}; coverage={report.coverage} denominator={report.denominator}; "
            f"missing={report.missing_secondary} mismatched={report.mismatched} "
            f"extra={report.missing_primary} future={report.future}"
        ),
        findings=findings,
    )


def _restore(path: Path | None, as_of: date) -> Check:
    if path is None:
        return Check(
            id="restore",
            status="unavailable",
            detail="no restore report supplied; T0.14 restore drill awaits a dataset",
        )
    try:
        report = RestoreReport.model_validate(_load_strict_json_file(path))
    except (OSError, ValueError, TypeError, ArithmeticError, RecursionError) as error:
        return Check(
            id="restore",
            status="fail",
            detail=f"restore report could not be read: {error}",
        )
    if report.as_of != as_of:
        return Check(
            id="restore",
            status="fail",
            detail=(
                f"restore report cutoff {report.as_of.isoformat()} does not match doctor cutoff "
                f"{as_of.isoformat()}"
            ),
        )
    findings = tuple(
        f"{issue.code}: {issue.subject} - {issue.message}" for issue in report.issues[:12]
    )
    if len(report.issues) > 12:
        findings += (f"... {len(report.issues) - 12} more",)
    has_warning = any(issue.severity == "warning" for issue in report.issues)
    has_error = any(issue.severity == "error" for issue in report.issues)
    if report.status != "passed" or has_error:
        status: CheckStatus = "fail"
    elif has_warning:
        status = "warn"
    else:
        status = "pass"
    return Check(
        id="restore",
        status=status,
        detail=(
            f"{report.status}; commits={report.recovered_snapshots}/{report.expected_snapshots} "
            f"objects={report.verified_objects}/{report.expected_objects} "
            f"rpo={report.rpo_loss_seconds}s rto={report.rto_elapsed_seconds}s"
        ),
        findings=findings,
    )


def _hash_chain(path: Path | None) -> Check:
    if path is None:
        return Check(
            id="hash-chain",
            status="unavailable",
            detail="no audit hash-chain file supplied",
        )
    try:
        log = AuditLog.from_json(_read_bounded_bytes(path), require_nonempty=True)
    except (
        OSError,
        AuditChainError,
        ValueError,
        TypeError,
        ArithmeticError,
        RecursionError,
    ) as error:
        return Check(
            id="hash-chain",
            status="fail",
            detail=f"hash chain verification failed: {error}",
        )
    return Check(
        id="hash-chain",
        status="pass",
        detail=f"{len(log.entries)} audit entries verified; tip={log.tip_hash[:12]}",
    )


class _RiskStateBundle(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    state: OrderStateSnapshot
    config: KernelConfig


def _risk_limits(path: Path | None, as_of: date) -> Check:
    if path is None:
        return Check(
            id="risk-limits",
            status="unavailable",
            detail="no Risk Kernel state bundle supplied",
        )
    try:
        bundle = _RiskStateBundle.model_validate(_load_strict_json_file(path))
    except (OSError, ValueError, TypeError, ArithmeticError, RecursionError) as error:
        return Check(
            id="risk-limits",
            status="fail",
            detail=f"risk state bundle could not be read: {error}",
        )
    state_day = bundle.state.as_of.astimezone(IST).date()
    if state_day != as_of:
        return Check(
            id="risk-limits",
            status="fail",
            detail=(
                f"risk state date {state_day.isoformat()} does not match doctor cutoff "
                f"{as_of.isoformat()}"
            ),
        )
    if bundle.state.mode != bundle.config.mode:
        return Check(
            id="risk-limits",
            status="fail",
            detail=(
                f"risk state mode {bundle.state.mode} does not match config mode "
                f"{bundle.config.mode}"
            ),
        )
    report = verify_tla_invariants(bundle.state, bundle.config)
    if not report.all_passed:
        findings = report.violated_invariants[:12]
        if len(report.violated_invariants) > 12:
            findings += (f"... {len(report.violated_invariants) - 12} more",)
        return Check(
            id="risk-limits",
            status="fail",
            detail=(
                f"{len(report.violated_invariants)} TLA+ invariant violation(s); "
                f"mode={bundle.state.mode}"
            ),
            findings=findings,
        )
    return Check(
        id="risk-limits",
        status="pass",
        detail=(
            f"all TLA+ invariants passed; mode={bundle.state.mode}; "
            f"positions={len(bundle.state.positions_inr)}; "
            f"decisions={len(bundle.state.decisions)}; killed={bundle.state.killed}"
        ),
    )


def _standing_orders(path: Path | None, as_of: date) -> Check:
    if path is None:
        return Check(
            id="standing-orders",
            status="unavailable",
            detail="no standing-order book snapshot supplied",
        )
    try:
        snapshot = StandingBookSnapshot.model_validate(_load_strict_json_file(path))
    except (OSError, ValueError, TypeError, ArithmeticError, RecursionError) as error:
        return Check(
            id="standing-orders",
            status="fail",
            detail=f"standing-order snapshot could not be read: {error}",
        )
    snap_day = snapshot.as_of.astimezone(IST).date()
    if snap_day != as_of:
        return Check(
            id="standing-orders",
            status="fail",
            detail=(
                f"standing-order snapshot date {snap_day.isoformat()} does not match "
                f"doctor cutoff {as_of.isoformat()}"
            ),
        )
    verification = verify_standing_book_snapshot(snapshot)
    if not verification.all_passed:
        findings = verification.violations[:12]
        if len(verification.violations) > 12:
            findings += (f"... {len(verification.violations) - 12} more",)
        return Check(
            id="standing-orders",
            status="fail",
            detail=(
                f"{len(verification.violations)} standing-order violation(s); mode={snapshot.mode}"
            ),
            findings=findings,
        )
    return Check(
        id="standing-orders",
        status="pass",
        detail=(
            f"standing book verified; mode={snapshot.mode}; "
            f"active={verification.active_count}; frozen={verification.frozen_count}; "
            f"killed={snapshot.killed}"
        ),
    )


def _governance_manifests(root: Path) -> Check:
    try:
        bundle = load_repository_manifests(root)
    except (OSError, ValueError, TypeError, ArithmeticError, RecursionError) as error:
        return Check(
            id="governance-manifests",
            status="fail",
            detail=f"governance manifests failed: {error}",
        )
    return Check(
        id="governance-manifests",
        status="pass",
        detail=(
            f"mandate signed={bundle.mandate.signed}; max={bundle.mandate.max_autonomy_level}; "
            f"{len(bundle.divisions.divisions)} divisions, "
            f"{len(bundle.playbooks.playbooks)} playbooks, "
            f"{len(bundle.workflows.workflows)} workflows, "
            f"{len(bundle.ops_runbooks.runbooks)} runbooks, "
            f"{len(bundle.ops_slos.slos)} SLOs"
        ),
    )


def run_doctor(
    *,
    root: Path = Path("."),
    bars_path: Path | None = None,
    calendar_path: Path | None = None,
    reconciliation_path: Path | None = None,
    restore_path: Path | None = None,
    audit_log_path: Path | None = None,
    risk_state_path: Path | None = None,
    standing_book_path: Path | None = None,
    as_of: date | None = None,
    max_age_days: int = 3,
    env_file: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> DoctorReport:
    """Run the v0 checks; absent systems stay explicitly unavailable."""
    if max_age_days < 0:
        raise ValueError("max_age_days cannot be negative")
    cutoff = date.today() if as_of is None else as_of
    checks = [
        _configuration(env_file, environ),
        _market_structure(root),
        _governance_manifests(root),
        _price_data(bars_path, calendar_path, cutoff, max_age_days),
        _reconciliation(reconciliation_path, cutoff),
        _restore(restore_path, cutoff),
        _hash_chain(audit_log_path),
        _risk_limits(risk_state_path, cutoff),
        _standing_orders(standing_book_path, cutoff),
    ]
    return DoctorReport(
        generated_at=datetime.now(UTC),
        as_of=cutoff,
        checks=tuple(checks),
        status=_overall(checks),
    )


def render_text(report: DoctorReport) -> str:
    """A stable plain-text report for a terminal or a log; strips control/ANSI bytes."""
    lines = [
        f"sanjaya-doctor v0  status={report.status}  as_of={report.as_of.isoformat()}",
        f"generated={report.generated_at.isoformat()}",
    ]
    for check in report.checks:
        safe_id = _sanitize_terminal_text(check.id)
        safe_detail = _sanitize_terminal_text(check.detail)
        lines.append(f"{check.status:<11} {safe_id:<18} {safe_detail}")
        lines.extend(f"    {_sanitize_terminal_text(finding)}" for finding in check.findings)
    return "\n".join(lines)


def render_html(report: DoctorReport) -> str:
    """A self-contained dashboard; every value is escaped."""
    rows = []
    for check in report.checks:
        findings = "".join(f"<li>{html.escape(finding)}</li>" for finding in check.findings)
        rows.append(
            "<tr>"
            f"<td>{html.escape(check.id)}</td>"
            f'<td class="s-{check.status}">{check.status}</td>'
            f"<td>{html.escape(check.detail)}"
            + (f"<ul>{findings}</ul>" if findings else "")
            + "</td></tr>"
        )
    style = (
        "body{font-family:system-ui,sans-serif;margin:2rem;color:#1f2933;background:#f8fafc}"
        "table{border-collapse:collapse;width:100%;background:#fff}"
        "th,td{border:1px solid #cbd5e1;padding:.55rem;text-align:left;vertical-align:top}"
        "th{background:#e2e8f0}.s-pass{color:#166534}.s-warn{color:#92400e}"
        ".s-fail{color:#b91c1c}.s-unavailable{color:#475569}"
    )
    return (
        '<!doctype html>\n<html lang="en">\n<head><meta charset="utf-8">'
        "<title>SANJAYA doctor</title>"
        f"<style>{style}</style></head><body>"
        "<h1>sanjaya-doctor v0</h1>"
        f"<p>Status: <strong>{report.status}</strong> &middot; "
        f"as of {report.as_of.isoformat()} &middot; generated "
        f"{report.generated_at.isoformat()}</p>"
        "<table><thead><tr><th>Check</th><th>Status</th><th>Detail</th></tr></thead>"
        "<tbody>" + "".join(rows) + "</tbody></table></body></html>"
    )


def write_html(report: DoctorReport, path: Path) -> None:
    """Write the dashboard; the caller chooses the path and owns retention."""
    path.write_text(render_html(report), encoding="utf-8")


def _parse_day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _parse_nonnegative(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if number < 0:
        raise argparse.ArgumentTypeError("must be non-negative")
    return number


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sanjaya-doctor", description="SANJAYA health check v0")
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root")
    parser.add_argument("--bars", type=Path, help="JSON bar batch")
    parser.add_argument("--calendar", type=Path, help="trading-calendar JSON")
    parser.add_argument("--reconciliation", type=Path, help="two-source reconciliation JSON")
    parser.add_argument("--restore", type=Path, help="restore-drill verification JSON")
    parser.add_argument("--audit-log", type=Path, help="hash-chained audit log JSON")
    parser.add_argument("--risk-state", type=Path, help="Two-Key Risk Kernel state bundle JSON")
    parser.add_argument("--standing-book", type=Path, help="standing-order book snapshot JSON")
    parser.add_argument("--as-of", type=_parse_day, default=date.today(), help="cutoff date")
    parser.add_argument(
        "--max-age-days", type=_parse_nonnegative, default=3, help="freshness limit"
    )
    parser.add_argument("--env-file", type=Path, help="explicit settings file")
    parser.add_argument("--html", type=Path, help="write a static dashboard here")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)
    report = run_doctor(
        root=args.root,
        bars_path=args.bars,
        calendar_path=args.calendar,
        reconciliation_path=args.reconciliation,
        restore_path=args.restore,
        audit_log_path=args.audit_log,
        risk_state_path=args.risk_state,
        standing_book_path=args.standing_book,
        as_of=args.as_of,
        max_age_days=args.max_age_days,
        env_file=args.env_file,
    )
    if args.html is not None:
        try:
            write_html(report, args.html)
        except OSError as error:
            print(f"doctor could not write the dashboard: {error}", file=sys.stderr)
            return 2
        print(f"dashboard: {args.html}", file=sys.stderr)
    if args.json:
        print(json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True))
    else:
        print(render_text(report))
    return {"healthy": 0, "degraded": 1, "incomplete": 1, "failed": 2}[report.status]


if __name__ == "__main__":
    raise SystemExit(main())
