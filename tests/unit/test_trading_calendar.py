"""Exchange sessions, holidays and special sessions (engine E1)."""

from datetime import date, time
from pathlib import Path

import pytest
from pydantic import ValidationError

from sanjaya.secmaster import TradingCalendar, TradingSession

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
MONDAY = date(2026, 1, 5)
SATURDAY = date(2026, 1, 3)


def calendar() -> TradingCalendar:
    return TradingCalendar(
        holidays={date(2026, 1, 26): "Republic Day (synthetic fixture)"},
        special_sessions={
            date(2026, 11, 8): (
                TradingSession(
                    kind="special",
                    opens=time(18, 15),
                    closes=time(19, 15),
                    reason="Synthetic muhurat",
                ),
            )
        },
    )


def test_a_weekday_is_a_trading_day_with_the_regular_session() -> None:
    sessions = calendar().sessions(MONDAY)
    assert calendar().is_trading_day(MONDAY)
    assert len(sessions) == 1
    assert sessions[0].kind == "regular"
    assert sessions[0].opens == time(9, 15)
    assert sessions[0].closes == time(15, 30)


def test_a_weekend_is_not_a_trading_day() -> None:
    assert not calendar().is_trading_day(SATURDAY)
    assert calendar().sessions(SATURDAY) == ()


def test_a_holiday_is_not_a_trading_day() -> None:
    holiday = date(2026, 1, 26)
    assert not calendar().is_trading_day(holiday)
    assert calendar().sessions(holiday) == ()


def test_a_special_session_makes_an_otherwise_closed_day_tradeable() -> None:
    muhurat = date(2026, 11, 8)
    sessions = calendar().sessions(muhurat)
    assert calendar().is_trading_day(muhurat)
    assert [session.kind for session in sessions] == ["special"]
    assert sessions[0].reason == "Synthetic muhurat"


def test_next_and_previous_trading_day_skip_the_weekend_and_the_holiday() -> None:
    assert calendar().next_trading_day(date(2026, 1, 23)) == date(2026, 1, 27)
    assert calendar().previous_trading_day(date(2026, 1, 27)) == date(2026, 1, 23)


def test_trading_days_lists_only_open_days() -> None:
    days = calendar().trading_days(date(2026, 1, 1), date(2026, 1, 31))
    assert len(days) == 21
    assert date(2026, 1, 26) not in days
    assert all(day.weekday() < 5 for day in days)


def test_a_session_must_open_before_it_closes() -> None:
    with pytest.raises(ValidationError):
        TradingSession(kind="regular", opens=time(15, 30), closes=time(9, 15))


def test_the_calendar_reads_the_synthetic_fixture() -> None:
    loaded = TradingCalendar.from_json(FIXTURES / "calendar_synthetic.json")
    assert loaded.is_trading_day(date(2026, 11, 8))
    assert not loaded.is_trading_day(date(2026, 1, 26))
