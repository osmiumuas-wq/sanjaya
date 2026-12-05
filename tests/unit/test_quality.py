"""RED tests for end-of-day bar quality checks (T0.12)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from sanjaya.quality import Bar, check_bars
from sanjaya.secmaster import TradingCalendar


def row(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "isin": "INE002A01018",
        "on": "2026-12-04",
        "open": "100",
        "high": "105",
        "low": "99",
        "close": "104",
        "volume": 1000,
        "source": "fixture",
    }
    data.update(overrides)
    return data


def codes(report: object) -> set[str]:
    return {issue.code for issue in report.issues}  # type: ignore[attr-defined]


def test_a_clean_bar_is_healthy() -> None:
    report = check_bars([row()], as_of=date(2026, 12, 4))
    assert report.status == "healthy"
    assert report.accepted == 1
    assert report.securities == 1
    assert report.issues == ()


def test_an_invalid_row_is_reported_and_not_accepted() -> None:
    report = check_bars([{"isin": "INE002A01018"}], as_of=date(2026, 12, 4))
    assert report.status == "failed"
    assert report.accepted == 0
    assert "invalid-bar" in codes(report)


def test_an_invalid_isin_is_a_quality_error() -> None:
    report = check_bars([row(isin="INE002A01019")], as_of=date(2026, 12, 4))
    assert "invalid-isin" in codes(report)
    assert report.status == "failed"


def test_a_non_positive_price_is_refused() -> None:
    report = check_bars([row(close="0")], as_of=date(2026, 12, 4))
    assert "non-positive-price" in codes(report)


def test_a_non_finite_price_is_refused_without_crashing() -> None:
    bad = Bar.model_construct(
        isin="INE002A01018",
        on=date(2026, 12, 4),
        open=Decimal("100"),
        high=Decimal("105"),
        low=Decimal("99"),
        close=Decimal("NaN"),
        volume=1000,
        source="fixture",
    )
    report = check_bars([bad], as_of=date(2026, 12, 4))
    assert "non-finite-price" in codes(report)
    assert report.status == "failed"


def test_high_below_low_is_refused() -> None:
    report = check_bars([row(high="98", low="99")], as_of=date(2026, 12, 4))
    assert "ohlc-order" in codes(report)


def test_a_high_below_open_or_close_is_refused() -> None:
    report = check_bars([row(high="101", close="104")], as_of=date(2026, 12, 4))
    assert "ohlc-range" in codes(report)


def test_a_low_above_open_or_close_is_refused() -> None:
    report = check_bars([row(low="103", open="100")], as_of=date(2026, 12, 4))
    assert "ohlc-range" in codes(report)


def test_negative_volume_is_refused() -> None:
    report = check_bars([row(volume=-1)], as_of=date(2026, 12, 4))
    assert "negative-volume" in codes(report)


def test_duplicate_bars_are_refused() -> None:
    report = check_bars([row(), row()], as_of=date(2026, 12, 4))
    assert "duplicate-bar" in codes(report)
    assert report.accepted == 2
    assert report.securities == 1


def test_a_stale_latest_bar_is_a_warning() -> None:
    report = check_bars([row()], as_of=date(2026, 12, 10), max_age_days=3)
    assert "stale-bar" in codes(report)
    assert report.status == "degraded"


def test_a_bar_after_the_cutoff_is_an_error() -> None:
    report = check_bars([row(on="2026-12-05")], as_of=date(2026, 12, 4))
    assert "future-bar" in codes(report)
    assert report.status == "failed"


def test_a_missing_session_is_a_warning_when_a_calendar_is_supplied() -> None:
    calendar = TradingCalendar(holidays={date(2026, 12, 7): "synthetic holiday"})
    rows = [row(on="2026-12-03"), row(on="2026-12-08")]
    report = check_bars(rows, as_of=date(2026, 12, 8), calendar=calendar)
    assert "missing-session" in codes(report)
    assert report.status == "degraded"


def test_without_a_calendar_a_gap_is_not_invented() -> None:
    rows = [row(on="2026-12-03"), row(on="2026-12-08")]
    report = check_bars(rows, as_of=date(2026, 12, 8))
    assert "missing-session" not in codes(report)


def test_a_negative_freshness_limit_is_refused() -> None:
    with pytest.raises(ValueError, match="negative"):
        check_bars([row()], as_of=date(2026, 12, 4), max_age_days=-1)
