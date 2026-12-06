"""Tests for Engine E10 deterministic tape and microstructure engine."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sanjaya.tape.microstructure import (
    DepthLevel,
    TapeSnapshot,
    analyse_tape_snapshot,
)


def _ts(hour: int = 10) -> datetime:
    return datetime(2026, 12, 4, hour, 0, tzinfo=UTC)


def test_liquid_book_microprice_spread_and_obi() -> None:
    snap = TapeSnapshot(
        symbol="TCS",
        as_of=_ts(),
        last_price_inr=Decimal("4000.00"),
        vwap_inr=Decimal("3990.00"),
        lower_band_inr=Decimal("3600.00"),
        upper_band_inr=Decimal("4400.00"),
        bids=(
            DepthLevel(price_inr=Decimal("4000.00"), quantity=300),
            DepthLevel(price_inr=Decimal("3999.50"), quantity=500),
        ),
        asks=(
            DepthLevel(price_inr=Decimal("4002.00"), quantity=100),
            DepthLevel(price_inr=Decimal("4003.00"), quantity=400),
        ),
        cumulative_volume=50000,
        expected_volume_to_time=Decimal("40000"),
        expected_full_day_volume=100000,
        proposed_order_quantity=5000,
        has_verified_news_or_filing=True,
    )
    out = analyse_tape_snapshot(snap)
    assert out.informs_execution_only is True
    assert out.is_investment_advice is False
    # mid = 4001.00, spread = 2.00 -> spread_bps = (2 / 4001) * 10000 = 4.9987 -> 5.00
    assert out.spread_bps == Decimal("5.00")
    # microprice = (4000*100 + 4002*300)/400 = 4001.5000
    assert out.microprice_inr == Decimal("4001.5000")
    # OBI = (300 - 100)/400 = 0.5000
    assert out.order_book_imbalance == Decimal("0.5000")
    assert out.relative_volume == Decimal("1.2500")
    assert out.distance_from_vwap_bps == Decimal("25.06")
    assert out.within_2pct_of_price_band is False
    assert out.circuit_locked is False
    assert out.exceeds_10pct_daily_volume is False
    assert out.unusual_activity_without_news is False
    assert out.execution_guidance == "limit_normal"


def test_band_circuit_volume_and_defer_auction_guards() -> None:
    near_band = TapeSnapshot(
        symbol="INFY",
        as_of=_ts(),
        last_price_inr=Decimal("1970.00"),
        vwap_inr=Decimal("1950.00"),
        lower_band_inr=Decimal("1800.00"),
        upper_band_inr=Decimal("2000.00"),
        bids=(DepthLevel(price_inr=Decimal("1969.00"), quantity=100),),
        asks=(DepthLevel(price_inr=Decimal("1971.00"), quantity=100),),
        cumulative_volume=20000,
        expected_volume_to_time=Decimal("20000"),
        expected_full_day_volume=100000,
    )
    band_out = analyse_tape_snapshot(near_band)
    assert band_out.band_proximity_pct == Decimal("0.0150")
    assert band_out.within_2pct_of_price_band is True
    assert band_out.execution_guidance == "block_circuit_or_band"

    circuit = TapeSnapshot(
        symbol="INFY",
        as_of=_ts(),
        last_price_inr=Decimal("2000.00"),
        vwap_inr=Decimal("1980.00"),
        lower_band_inr=Decimal("1800.00"),
        upper_band_inr=Decimal("2000.00"),
        bids=(DepthLevel(price_inr=Decimal("2000.00"), quantity=50000),),
        asks=(),
        cumulative_volume=50000,
        expected_volume_to_time=Decimal("20000"),
        expected_full_day_volume=100000,
    )
    circuit_out = analyse_tape_snapshot(circuit)
    assert circuit_out.circuit_locked is True
    assert circuit_out.spread_bps is None
    assert circuit_out.microprice_inr is None
    assert circuit_out.execution_guidance == "block_circuit_or_band"

    large_order = near_band.model_copy(
        update={
            "last_price_inr": Decimal("1900.00"),
            "proposed_order_quantity": 10001,
        }
    )
    assert analyse_tape_snapshot(large_order).exceeds_10pct_daily_volume is True
    assert analyse_tape_snapshot(large_order).execution_guidance == "split_tranches"

    wide_book = TapeSnapshot(
        symbol="SMALLCAP",
        as_of=_ts(),
        last_price_inr=Decimal("500.00"),
        vwap_inr=Decimal("500.00"),
        lower_band_inr=Decimal("400.00"),
        upper_band_inr=Decimal("600.00"),
        bids=(DepthLevel(price_inr=Decimal("498.00"), quantity=100),),
        asks=(DepthLevel(price_inr=Decimal("502.00"), quantity=100),),
        cumulative_volume=1000,
        expected_volume_to_time=Decimal("1000"),
        expected_full_day_volume=10000,
        auction_reference_price_inr=Decimal("500.00"),
    )
    assert analyse_tape_snapshot(wide_book).execution_guidance == "defer_auction"


def test_unusual_activity_without_news_and_book_ordering_validation() -> None:
    spike = TapeSnapshot(
        symbol="MIDCAP",
        as_of=_ts(),
        last_price_inr=Decimal("250.00"),
        vwap_inr=Decimal("245.00"),
        lower_band_inr=Decimal("200.00"),
        upper_band_inr=Decimal("300.00"),
        bids=(DepthLevel(price_inr=Decimal("249.50"), quantity=100),),
        asks=(DepthLevel(price_inr=Decimal("250.50"), quantity=100),),
        cumulative_volume=90000,
        expected_volume_to_time=Decimal("25000"),
        expected_full_day_volume=100000,
        has_verified_news_or_filing=False,
    )
    spike_out = analyse_tape_snapshot(spike)
    assert spike_out.relative_volume == Decimal("3.6000")
    assert spike_out.unusual_activity_without_news is True

    with pytest.raises(ValidationError):
        TapeSnapshot(
            symbol="BAD",
            as_of=_ts(),
            last_price_inr=Decimal("100.00"),
            vwap_inr=Decimal("100.00"),
            lower_band_inr=Decimal("80.00"),
            upper_band_inr=Decimal("120.00"),
            bids=(DepthLevel(price_inr=Decimal("101.00"), quantity=10),),
            asks=(DepthLevel(price_inr=Decimal("100.00"), quantity=10),),
            cumulative_volume=10,
            expected_volume_to_time=Decimal("10"),
            expected_full_day_volume=100,
        )
