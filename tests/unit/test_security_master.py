"""Identity, symbols and lifecycle: the point-in-time security master (engine E1)."""

from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from sanjaya.secmaster import (
    LifecycleEvent,
    NamePeriod,
    NotListed,
    Security,
    SecurityMaster,
    SecurityMasterError,
    SymbolPeriod,
    UnknownSecurity,
)
from sanjaya.secmaster.models import isin_is_valid

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
RELIANCE = "INE002A01018"


def security(
    *,
    isin: str = RELIANCE,
    name: str = "Synthetic Energy Ltd",
    symbols: tuple[SymbolPeriod, ...] | None = None,
    names: tuple[NamePeriod, ...] | None = None,
    events: tuple[LifecycleEvent, ...] | None = None,
) -> Security:
    return Security(
        isin=isin,
        names=names or (NamePeriod(name=name, valid_from=date(2000, 1, 1)),),
        symbols=symbols
        or (
            SymbolPeriod(
                symbol="SYNENG",
                exchange="NSE",
                series="EQ",
                valid_from=date(2000, 1, 1),
                valid_to=date(2010, 6, 30),
            ),
            SymbolPeriod(
                symbol="SYNENRG",
                exchange="NSE",
                series="EQ",
                valid_from=date(2010, 7, 1),
            ),
        ),
        events=events
        or (LifecycleEvent(kind="listed", exchange="NSE", effective_on=date(2000, 1, 1)),),
    )


def test_the_isin_check_digit_accepts_a_valid_code_and_rejects_a_bad_one() -> None:
    assert isin_is_valid(RELIANCE)
    assert not isin_is_valid("INE002A01019")
    assert not isin_is_valid("ine002a01018")
    assert not isin_is_valid("INE002A0101")


def test_a_symbol_resolves_on_its_own_dates() -> None:
    master = SecurityMaster([security()])
    assert master.symbol_on(RELIANCE, "NSE", date(2005, 1, 1)) == "SYNENG"
    assert master.symbol_on(RELIANCE, "NSE", date(2010, 6, 30)) == "SYNENG"
    assert master.symbol_on(RELIANCE, "NSE", date(2010, 7, 1)) == "SYNENRG"


def test_nothing_resolves_before_the_listing_or_after_the_delisting() -> None:
    events = (
        LifecycleEvent(kind="listed", exchange="NSE", effective_on=date(2000, 1, 1)),
        LifecycleEvent(kind="delisted", exchange="NSE", effective_on=date(2020, 1, 1)),
    )
    symbols = (
        SymbolPeriod(
            symbol="SYNENG",
            exchange="NSE",
            series="EQ",
            valid_from=date(2000, 1, 1),
            valid_to=date(2010, 6, 30),
        ),
        SymbolPeriod(
            symbol="SYNENRG",
            exchange="NSE",
            series="EQ",
            valid_from=date(2010, 7, 1),
            valid_to=date(2019, 12, 31),
        ),
    )
    master = SecurityMaster([security(symbols=symbols, events=events)])
    assert master.is_listed(RELIANCE, "NSE", date(2019, 12, 31))
    assert not master.is_listed(RELIANCE, "NSE", date(2020, 1, 1))
    with pytest.raises(NotListed):
        master.symbol_on(RELIANCE, "NSE", date(2020, 6, 1))
    with pytest.raises(NotListed):
        master.symbol_on(RELIANCE, "NSE", date(1999, 12, 31))


def test_a_suspension_hides_the_security_until_it_resumes() -> None:
    events = (
        LifecycleEvent(kind="listed", exchange="NSE", effective_on=date(2000, 1, 1)),
        LifecycleEvent(kind="suspended", exchange="NSE", effective_on=date(2015, 1, 1)),
        LifecycleEvent(kind="resumed", exchange="NSE", effective_on=date(2015, 6, 1)),
    )
    master = SecurityMaster([security(events=events)])
    assert not master.is_listed(RELIANCE, "NSE", date(2015, 3, 1))
    with pytest.raises(NotListed):
        master.symbol_on(RELIANCE, "NSE", date(2015, 3, 1))
    assert master.is_listed(RELIANCE, "NSE", date(2015, 7, 1))


def test_a_symbol_resolves_back_to_its_isin_on_that_exchange_only() -> None:
    master = SecurityMaster([security()])
    assert master.resolve("SYNENG", "NSE", date(2005, 1, 1)) == RELIANCE
    with pytest.raises(UnknownSecurity):
        master.resolve("SYNENG", "BSE", date(2005, 1, 1))
    with pytest.raises(UnknownSecurity):
        master.resolve("SYNENRG", "NSE", date(2005, 1, 1))


def test_a_renamed_company_keeps_its_old_name_until_the_new_one_applies() -> None:
    names = (
        NamePeriod(
            name="Synthetic Energy Ltd",
            valid_from=date(2000, 1, 1),
            valid_to=date(2010, 6, 30),
        ),
        NamePeriod(name="Synthetic Energy and Power Ltd", valid_from=date(2010, 7, 1)),
    )
    master = SecurityMaster([security(names=names)])
    assert master.name_on(RELIANCE, date(2005, 1, 1)) == "Synthetic Energy Ltd"
    assert master.name_on(RELIANCE, date(2015, 1, 1)) == "Synthetic Energy and Power Ltd"


def test_two_securities_may_not_share_a_symbol_on_the_same_exchange_at_once() -> None:
    other = security(isin="INE009A01021", name="Synthetic Power Ltd")
    renamed = other.symbols[0].model_copy(update={"symbol": "SYNENG"})
    other = other.model_copy(update={"symbols": (renamed,)})
    with pytest.raises(SecurityMasterError, match="SYNENG"):
        SecurityMaster([security(), other])


def test_one_security_may_not_have_two_symbols_at_once() -> None:
    symbols = (
        SymbolPeriod(
            symbol="SYNENG",
            exchange="NSE",
            series="EQ",
            valid_from=date(2000, 1, 1),
            valid_to=date(2011, 12, 31),
        ),
        SymbolPeriod(symbol="SYNENRG", exchange="NSE", series="EQ", valid_from=date(2010, 7, 1)),
    )
    with pytest.raises(SecurityMasterError, match="overlap"):
        SecurityMaster([security(symbols=symbols)])


def test_a_bad_isin_is_rejected_when_the_record_is_built() -> None:
    with pytest.raises(ValidationError):
        security(isin="INE002A01019")


def test_the_master_reads_the_synthetic_fixture() -> None:
    master = SecurityMaster.from_json(FIXTURES / "secmaster_synthetic.json")
    assert len(master.securities) == 2
    assert master.symbol_on("INE009A01021", "NSE", date(2024, 1, 1)) == "SYNPWR"
