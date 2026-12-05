"""Source-independent two-source EOD reconciliation (T0.14 core).

The engine compares a primary and a secondary bar batch for the same security and date.
It does not fetch either source, adjust corporate actions or claim that a vendor is right.
Its denominator is explicit: unique, schema-valid, usable primary bars at or before the
cutoff. Missing and mismatched secondary bars reduce coverage; extra secondary bars are
reported separately and do not flatter the ratio.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from sanjaya.quality import Bar, Issue
from sanjaya.secmaster import isin_is_valid

FieldName = Literal["open", "high", "low", "close", "volume"]
ReconciliationStatus = Literal["passed", "failed", "empty"]
DEFAULT_FIELDS: tuple[FieldName, ...] = ("open", "high", "low", "close", "volume")
_ALLOWED_FIELDS = frozenset(DEFAULT_FIELDS)


def _status(denominator: int, coverage: Decimal, threshold: Decimal) -> ReconciliationStatus:
    if denominator == 0:
        return "empty"
    return "passed" if coverage >= threshold else "failed"


class ReconciliationReport(BaseModel):
    """A coverage result with its denominator and every excluded row accounted for."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    as_of: date
    tolerance: Decimal = Field(ge=0)
    threshold: Decimal = Field(ge=0, le=1)
    fields: tuple[FieldName, ...] = Field(min_length=1)
    primary_rows: int = Field(ge=0)
    secondary_rows: int = Field(ge=0)
    denominator: int = Field(ge=0)
    reconciled: int = Field(ge=0)
    missing_secondary: int = Field(ge=0)
    missing_primary: int = Field(ge=0)
    mismatched: int = Field(ge=0)
    duplicates: int = Field(ge=0)
    invalid: int = Field(ge=0)
    future: int = Field(ge=0)
    coverage: Decimal = Field(ge=0, le=1)
    status: ReconciliationStatus
    issues: tuple[Issue, ...] = ()

    @model_validator(mode="after")
    def _counts_and_status_agree(self) -> Self:
        if len(set(self.fields)) != len(self.fields):
            raise ValueError("fields must be unique")
        if self.reconciled + self.missing_secondary + self.mismatched != self.denominator:
            raise ValueError("reconciled counts do not add up to the denominator")
        expected_coverage = (
            Decimal(self.reconciled) / Decimal(self.denominator) if self.denominator else Decimal(0)
        )
        if self.coverage != expected_coverage:
            raise ValueError("coverage must equal reconciled / denominator")
        expected_status = _status(self.denominator, self.coverage, self.threshold)
        if self.status != expected_status:
            raise ValueError(f"status must be {expected_status} for this coverage")
        return self


def _issue(code: str, severity: Literal["error", "warning"], subject: str, message: str) -> Issue:
    return Issue(code=code, severity=severity, subject=subject, message=message)


def _usable(bar: Bar) -> bool:
    prices = (bar.open, bar.high, bar.low, bar.close)
    return (
        isin_is_valid(bar.isin)
        and all(value.is_finite() and value > 0 for value in prices)
        and bar.high >= max(bar.open, bar.close)
        and bar.low <= min(bar.open, bar.close)
        and bar.high >= bar.low
        and bar.volume >= 0
    )


def _index(
    rows: Iterable[object],
    label: str,
    as_of: date,
    issues: list[Issue],
) -> tuple[dict[tuple[str, date], Bar], set[tuple[str, date]], int, int]:
    indexed: dict[tuple[str, date], Bar] = {}
    duplicates: set[tuple[str, date]] = set()
    invalid = 0
    future = 0
    for index, item in enumerate(rows):
        try:
            bar = item if isinstance(item, Bar) else Bar.model_validate(item)
        except ValidationError as error:
            first = error.errors()[0]
            location = ".".join(str(part) for part in first["loc"]) or "row"
            invalid += 1
            issues.append(
                _issue(
                    f"invalid-{label}",
                    "error",
                    f"{label}-row-{index}",
                    f"schema validation failed at {location}: {first['msg']}",
                )
            )
            continue
        if not _usable(bar):
            invalid += 1
            issues.append(
                _issue(
                    f"invalid-{label}",
                    "error",
                    f"{bar.isin}@{bar.on.isoformat()}",
                    "bar is unusable (identity, price, OHLC or volume)",
                )
            )
            continue
        if bar.on > as_of:
            future += 1
            issues.append(
                _issue(
                    f"future-{label}",
                    "error",
                    f"{bar.isin}@{bar.on.isoformat()}",
                    "bar date is after the as-of cutoff",
                )
            )
            continue
        key = (bar.isin, bar.on)
        if key in indexed:
            duplicates.add(key)
            issues.append(
                _issue(
                    f"duplicate-{label}",
                    "error",
                    f"{bar.isin}@{bar.on.isoformat()}",
                    f"more than one {label} row shares this security and date",
                )
            )
            continue
        indexed[key] = bar
    for key in duplicates:
        indexed.pop(key, None)
    return indexed, duplicates, invalid, future


def _differs(first: Bar, second: Bar, field: FieldName, tolerance: Decimal) -> bool:
    if field == "volume":
        return first.volume != second.volume
    left = Decimal(getattr(first, field))
    right = Decimal(getattr(second, field))
    if left == right:
        return False
    scale = max(abs(left), abs(right))
    return abs(left - right) > tolerance * scale


def _normalise_fields(fields: Iterable[FieldName]) -> tuple[FieldName, ...]:
    unique = tuple(dict.fromkeys(fields))
    if not unique or any(field not in _ALLOWED_FIELDS for field in unique):
        raise ValueError("fields must be a non-empty subset of OHLC and volume")
    return unique


def _decimal(value: Decimal | str, name: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a decimal") from error
    if not result.is_finite():
        raise ValueError(f"{name} must be finite")
    return result


def reconcile(
    primary: Iterable[object],
    secondary: Iterable[object],
    *,
    as_of: date,
    tolerance: Decimal = Decimal("0.0005"),
    threshold: Decimal = Decimal("0.995"),
    fields: Iterable[FieldName] = DEFAULT_FIELDS,
) -> ReconciliationReport:
    """Compare two bar batches; the primary source defines the denominator."""
    tolerance = _decimal(tolerance, "tolerance")
    threshold = _decimal(threshold, "threshold")
    if tolerance < 0:
        raise ValueError("tolerance cannot be negative")
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between zero and one")
    selected = _normalise_fields(fields)
    primary_items = list(primary)
    secondary_items = list(secondary)
    issues: list[Issue] = []
    primary_index, primary_duplicates, primary_invalid, primary_future = _index(
        primary_items, "primary", as_of, issues
    )
    secondary_index, secondary_duplicates, secondary_invalid, secondary_future = _index(
        secondary_items, "secondary", as_of, issues
    )
    denominator = len(primary_index)
    missing = 0
    mismatched = 0
    for key, first in primary_index.items():
        second = secondary_index.get(key)
        subject = f"{key[0]}@{key[1].isoformat()}"
        if second is None:
            missing += 1
            issues.append(
                _issue("missing-secondary", "error", subject, "no secondary bar for this date")
            )
            continue
        differing = tuple(field for field in selected if _differs(first, second, field, tolerance))
        if differing:
            mismatched += 1
            message = "fields differ beyond tolerance: " + ", ".join(differing)
            issues.append(
                _issue(
                    "value-mismatch",
                    "error",
                    subject,
                    message,
                )
            )
    missing_primary = 0
    for key in secondary_index:
        if key not in primary_index:
            missing_primary += 1
            issues.append(
                _issue(
                    "extra-secondary",
                    "warning",
                    f"{key[0]}@{key[1].isoformat()}",
                    "secondary bar has no primary counterpart",
                )
            )
    reconciled = denominator - missing - mismatched
    coverage = Decimal(reconciled) / Decimal(denominator) if denominator else Decimal(0)
    ordered = tuple(sorted(issues, key=lambda item: (item.severity, item.code, item.subject)))
    return ReconciliationReport(
        as_of=as_of,
        tolerance=tolerance,
        threshold=threshold,
        fields=selected,
        primary_rows=len(primary_items),
        secondary_rows=len(secondary_items),
        denominator=denominator,
        reconciled=reconciled,
        missing_secondary=missing,
        missing_primary=missing_primary,
        mismatched=mismatched,
        duplicates=len(primary_duplicates | secondary_duplicates),
        invalid=primary_invalid + secondary_invalid,
        future=primary_future + secondary_future,
        coverage=coverage,
        status=_status(denominator, coverage, threshold),
        issues=ordered,
    )


def _load_bars(path: Path) -> list[object]:
    payload = json.loads(path.read_bytes())
    rows = payload["bars"] if isinstance(payload, Mapping) else payload
    if not isinstance(rows, list):
        raise ValueError("the bar payload must be a list or an object with a bars list")
    return rows


def render_text(report: ReconciliationReport) -> str:
    """A compact report; the full issue list stays in JSON."""
    lines = [
        f"reconciliation status={report.status} coverage={report.coverage} "
        f"threshold={report.threshold}",
        f"as_of={report.as_of.isoformat()} denominator={report.denominator} "
        f"reconciled={report.reconciled}",
        f"missing_secondary={report.missing_secondary} mismatched={report.mismatched} "
        f"extra_secondary={report.missing_primary}",
        f"duplicates={report.duplicates} invalid={report.invalid} future={report.future} "
        f"primary_rows={report.primary_rows} secondary_rows={report.secondary_rows}",
    ]
    for issue in report.issues[:20]:
        lines.append(f"{issue.severity:<7} {issue.code:<18} {issue.subject}: {issue.message}")
    if len(report.issues) > 20:
        lines.append(f"... {len(report.issues) - 20} more issues")
    return "\n".join(lines)


def _parse_decimal(value: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation as error:
        raise argparse.ArgumentTypeError("must be a decimal") from error


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="sanjaya-reconcile", description="Compare two EOD bar batches"
    )
    parser.add_argument("--primary", type=Path, required=True, help="primary bar batch")
    parser.add_argument("--secondary", type=Path, required=True, help="secondary bar batch")
    parser.add_argument(
        "--as-of", type=date.fromisoformat, default=date.today(), help="cutoff date"
    )
    parser.add_argument("--tolerance", type=_parse_decimal, default=Decimal("0.0005"))
    parser.add_argument("--threshold", type=_parse_decimal, default=Decimal("0.995"))
    parser.add_argument(
        "--fields",
        default="open,high,low,close,volume",
        help="comma-separated comparison fields",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)
    fields = tuple(field.strip() for field in args.fields.split(",") if field.strip())
    try:
        report = reconcile(
            _load_bars(args.primary),
            _load_bars(args.secondary),
            as_of=args.as_of,
            tolerance=args.tolerance,
            threshold=args.threshold,
            fields=fields,
        )
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"reconciliation failed: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True))
    else:
        print(render_text(report))
    has_warning = any(issue.severity == "warning" for issue in report.issues)
    return 0 if report.status == "passed" and not has_warning else 1


if __name__ == "__main__":
    raise SystemExit(main())
