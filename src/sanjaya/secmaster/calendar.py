"""Exchange trading calendar: holidays, regular sessions and special sessions (E1).

A session is a fact from the exchange, never inferred: the calendar ships no real
holiday list until the licensed source is chosen (O1). Weekends are closed unless a
special session (such as a Muhurat session) is declared for that day.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date, time, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SessionKind = Literal["regular", "special"]
DEFAULT_OPEN = time(9, 15)
DEFAULT_CLOSE = time(15, 30)


class TradingSession(BaseModel):
    """One continuous session; the exchange sets the times, this class only orders them."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: SessionKind = "regular"
    opens: time = DEFAULT_OPEN
    closes: time = DEFAULT_CLOSE
    reason: str = Field(default="", max_length=120)

    @model_validator(mode="after")
    def _opens_before_closes(self) -> TradingSession:
        if self.opens >= self.closes:
            raise ValueError("a session must open before it closes")
        return self


class TradingCalendar:
    """Dates and sessions; a day is tradeable only if the exchange said so."""

    def __init__(
        self,
        holidays: Mapping[date, str] | None = None,
        special_sessions: Mapping[date, tuple[TradingSession, ...]] | None = None,
        regular: TradingSession | None = None,
    ) -> None:
        self._holidays = dict(holidays or {})
        self._special = dict(special_sessions or {})
        self._regular = regular or TradingSession()
        for day, sessions in self._special.items():
            if not sessions:
                raise ValueError(f"special session list is empty for {day.isoformat()}")
            for session in sessions:
                if session.kind != "special":
                    raise ValueError(f"only special sessions may be added for {day.isoformat()}")

    @classmethod
    def from_json(cls, path: Path | str) -> TradingCalendar:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        holidays = {
            date.fromisoformat(day): reason for day, reason in payload.get("holidays", {}).items()
        }
        special = {
            date.fromisoformat(day): tuple(
                TradingSession.model_validate(session) for session in sessions
            )
            for day, sessions in payload.get("special_sessions", {}).items()
        }
        return cls(holidays=holidays, special_sessions=special)

    def sessions(self, on: date) -> tuple[TradingSession, ...]:
        if on in self._special:
            return self._special[on]
        if on.weekday() >= 5 or on in self._holidays:
            return ()
        return (self._regular,)

    def is_trading_day(self, on: date) -> bool:
        return bool(self.sessions(on))

    def next_trading_day(self, on: date, *, include_today: bool = False) -> date:
        day = on if include_today else on + timedelta(days=1)
        for _ in range(3660):
            if self.is_trading_day(day):
                return day
            day += timedelta(days=1)
        raise LookupError(f"no trading day within ten years after {on.isoformat()}")

    def previous_trading_day(self, on: date, *, include_today: bool = False) -> date:
        day = on if include_today else on - timedelta(days=1)
        for _ in range(3660):
            if self.is_trading_day(day):
                return day
            day -= timedelta(days=1)
        raise LookupError(f"no trading day within ten years before {on.isoformat()}")

    def trading_days(self, start: date, end: date) -> tuple[date, ...]:
        if end < start:
            raise ValueError("end is before start")
        days: list[date] = []
        day = start
        while day <= end:
            if self.is_trading_day(day):
                days.append(day)
            day += timedelta(days=1)
        return tuple(days)
