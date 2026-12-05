"""Securities, identifiers, corporate actions and adjustments (engine E1).

Point-in-time identity, the trading calendar and backward price adjustment, with no
order path and no runtime dependency. The master refuses contradictory records rather
than choosing a winner; the calendar refuses invented sessions; the adjustment refuses
mergers and demergers whose cost split belongs to the tax ledger.
"""

from sanjaya.secmaster.actions import (
    AdjustedPoint,
    Bonus,
    CorporateAction,
    Demerger,
    Dividend,
    Merger,
    PricePoint,
    Rights,
    Split,
    UnsupportedAction,
    adjust_series,
    adjustment_factor,
    validate_actions,
)
from sanjaya.secmaster.calendar import TradingCalendar, TradingSession
from sanjaya.secmaster.master import (
    NotListed,
    SecurityMaster,
    SecurityMasterError,
    SecurityState,
    UnknownSecurity,
)
from sanjaya.secmaster.models import (
    Exchange,
    LifecycleEvent,
    NamePeriod,
    Security,
    SymbolPeriod,
    isin_is_valid,
)

__all__ = [
    "AdjustedPoint",
    "Bonus",
    "CorporateAction",
    "Demerger",
    "Dividend",
    "Exchange",
    "LifecycleEvent",
    "Merger",
    "NamePeriod",
    "NotListed",
    "PricePoint",
    "Rights",
    "Security",
    "SecurityMaster",
    "SecurityMasterError",
    "SecurityState",
    "Split",
    "SymbolPeriod",
    "TradingCalendar",
    "TradingSession",
    "UnknownSecurity",
    "UnsupportedAction",
    "adjust_series",
    "adjustment_factor",
    "isin_is_valid",
    "validate_actions",
]
