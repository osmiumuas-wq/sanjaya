"""End-of-day bar quality checks: schema, OHLC, duplicates and freshness (T0.12)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from sanjaya.secmaster import TradingCalendar, isin_is_valid

Severity = Literal["error", "warning", "info"]
QualityStatus = Literal["healthy", "degraded", "failed"]
_SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}


class Bar(BaseModel):
    """One end-of-day bar; business rules are checked separately."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    isin: str = Field(min_length=1)
    on: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    source: str = Field(min_length=1)


class Issue(BaseModel):
    """A deterministic finding, safe to show without the source payload."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(min_length=1)
    severity: Severity
    subject: str = Field(min_length=1)
    message: str = Field(min_length=1)


def _status(issues: Iterable[Issue]) -> QualityStatus:
    severities = {issue.severity for issue in issues}
    if "error" in severities:
        return "failed"
    if "warning" in severities:
        return "degraded"
    return "healthy"


class BarQualityReport(BaseModel):
    """The result of scanning one batch; no database or source version is implied."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    as_of: date
    rows: int = Field(ge=0)
    accepted: int = Field(ge=0)
    securities: int = Field(ge=0)
    issues: tuple[Issue, ...]
    status: QualityStatus

    @model_validator(mode="after")
    def _status_matches_issues(self) -> Self:
        expected = _status(self.issues)
        if self.status != expected:
            raise ValueError(f"status must be {expected} for these issues")
        return self


def _issue(code: str, severity: Severity, subject: str, message: str) -> Issue:
    return Issue(code=code, severity=severity, subject=subject, message=message)


def check_bars(
    rows: Iterable[object],
    *,
    as_of: date,
    max_age_days: int = 3,
    calendar: TradingCalendar | None = None,
) -> BarQualityReport:
    """Scan raw bar rows; malformed rows are findings, not exceptions."""
    if max_age_days < 0:
        raise ValueError("max_age_days cannot be negative")
    items = list(rows)
    issues: list[Issue] = []
    bars: list[Bar] = []
    for index, item in enumerate(items):
        if isinstance(item, Bar):
            bars.append(item)
            continue
        try:
            bars.append(Bar.model_validate(item))
        except ValidationError as error:
            first = error.errors()[0]
            location = ".".join(str(part) for part in first["loc"]) or "row"
            issues.append(
                _issue(
                    "invalid-bar",
                    "error",
                    f"row-{index}",
                    f"schema validation failed at {location}: {first['msg']}",
                )
            )
    seen: dict[tuple[str, date], int] = {}
    for bar in bars:
        subject = f"{bar.isin}@{bar.on.isoformat()}"
        seen[(bar.isin, bar.on)] = seen.get((bar.isin, bar.on), 0) + 1
        if not isin_is_valid(bar.isin):
            issues.append(_issue("invalid-isin", "error", subject, "not a valid ISO 6166 ISIN"))
        prices = (("open", bar.open), ("high", bar.high), ("low", bar.low), ("close", bar.close))
        if not all(value.is_finite() for _, value in prices):
            issues.append(_issue("non-finite-price", "error", subject, "prices must be finite"))
        else:
            for name, value in prices:
                if value <= 0:
                    issues.append(
                        _issue("non-positive-price", "error", subject, f"{name} must be positive")
                    )
        if all(value.is_finite() and value > 0 for _, value in prices):
            if bar.high < bar.low:
                issues.append(_issue("ohlc-order", "error", subject, "high is below low"))
            elif bar.high < max(bar.open, bar.close):
                issues.append(_issue("ohlc-range", "error", subject, "high is below open or close"))
            elif bar.low > min(bar.open, bar.close):
                issues.append(_issue("ohlc-range", "error", subject, "low is above open or close"))
        if bar.volume < 0:
            issues.append(_issue("negative-volume", "error", subject, "volume is negative"))
        if bar.on > as_of:
            issues.append(
                _issue("future-bar", "error", subject, "bar date is after the as-of cutoff")
            )
    for (isin, on), count in seen.items():
        if count > 1:
            issues.append(
                _issue(
                    "duplicate-bar",
                    "error",
                    f"{isin}@{on.isoformat()}",
                    f"{count} rows share this security and date",
                )
            )
    by_isin: dict[str, list[Bar]] = {}
    for bar in bars:
        by_isin.setdefault(bar.isin, []).append(bar)
    for isin, series in by_isin.items():
        dated = sorted({bar.on for bar in series if bar.on <= as_of})
        if not dated:
            continue
        latest = dated[-1]
        age = (as_of - latest).days
        if age > max_age_days:
            issues.append(
                _issue(
                    "stale-bar",
                    "warning",
                    f"{isin}@{latest.isoformat()}",
                    f"latest bar is {age} days old; limit is {max_age_days}",
                )
            )
        if calendar is None:
            continue
        for previous, following in pairwise(dated):
            expected = calendar.trading_days(
                previous + timedelta(days=1), following - timedelta(days=1)
            )
            if expected:
                shown = ", ".join(day.isoformat() for day in expected[:5])
                suffix = "" if len(expected) <= 5 else f" (+{len(expected) - 5} more)"
                issues.append(
                    _issue(
                        "missing-session",
                        "warning",
                        f"{isin}@{previous.isoformat()}",
                        f"{len(expected)} expected sessions missing: {shown}{suffix}",
                    )
                )
    ordered = tuple(
        sorted(issues, key=lambda item: (_SEVERITY_ORDER[item.severity], item.code, item.subject))
    )
    return BarQualityReport(
        as_of=as_of,
        rows=len(items),
        accepted=len(bars),
        securities=len(by_isin),
        issues=ordered,
        status=_status(ordered),
    )
