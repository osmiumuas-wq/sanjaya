"""Unit tests for balanced double-entry A1 paper portfolio journal."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from sanjaya.portfolio.paper_journal import (
    JournalLine,
    PaperJournalEntry,
    PaperJournalError,
    PaperPortfolioJournal,
    _compute_entry_sha256,
    verify_journal_entries,
)

T0 = datetime(2026, 12, 6, 9, 30, tzinfo=UTC)


def test_paper_journal_deposit_buy_partial_sell_gain_loss_and_trial_balance() -> None:
    """Verifies balanced debits == credits, FIFO lots, charges, and hash-chain verification."""
    j = PaperPortfolioJournal()
    j.deposit_capital(
        amount_inr=Decimal("100000"),
        posted_at=T0,
        idempotency_key="dep-1",
    )
    j.record_paper_buy(
        symbol="RELIANCE",
        quantity=10,
        price_inr=Decimal("2000"),
        charges_inr=Decimal("50"),
        posted_at=T0 + timedelta(minutes=1),
        idempotency_key="buy-rel-1",
    )
    j.record_paper_buy(
        symbol="RELIANCE",
        quantity=10,
        price_inr=Decimal("2500"),
        charges_inr=Decimal("60"),
        posted_at=T0 + timedelta(minutes=2),
        idempotency_key="buy-rel-2",
    )
    # Cash = 100000 - (20050 + 25060) = 54890
    assert j.cash_inr == Decimal("54890")
    assert j.positions["RELIANCE"].quantity == 20
    assert j.positions["RELIANCE"].cost_basis_inr == Decimal("45000")

    # FIFO sell 15 shares @ 2400 (proceeds 36000, charges 80 -> net cash in 35920):
    # FIFO cost removed = 10*2000 + 5*2500 = 32500 -> gross gain = +3500!
    j.record_paper_sell(
        symbol="RELIANCE",
        quantity=15,
        price_inr=Decimal("2400"),
        charges_inr=Decimal("80"),
        posted_at=T0 + timedelta(minutes=3),
        idempotency_key="sell-rel-1",
    )
    assert j.cash_inr == Decimal("90810")
    assert j.positions["RELIANCE"].quantity == 5
    assert j.positions["RELIANCE"].cost_basis_inr == Decimal("12500")

    audit = j.verify_chain_and_trial_balance()
    assert audit.verified is True
    assert audit.entry_count == 4
    assert audit.total_debits_inr == audit.total_credits_inr
    assert audit.account_net_balances["cash"] == Decimal("90810")
    assert audit.account_net_balances["equity_holdings"] == Decimal("12500")
    assert audit.account_net_balances["transaction_charges"] == Decimal("190")
    assert audit.account_net_balances["realised_pnl"] == Decimal("-3500")


def test_paper_journal_idempotency_no_leverage_no_short_and_tamper_detection() -> None:
    """Enforces idempotent retry, conflicting-payload error, NoLeverage, NoShort, hash check."""
    j = PaperPortfolioJournal()
    d1 = j.deposit_capital(amount_inr=Decimal("10000"), posted_at=T0, idempotency_key="k1")
    d1_retry = j.deposit_capital(amount_inr=Decimal("10000"), posted_at=T0, idempotency_key="k1")
    assert d1_retry == d1
    assert len(j.entries) == 1

    with pytest.raises(PaperJournalError, match="conflicting payload"):
        j.deposit_capital(amount_inr=Decimal("20000"), posted_at=T0, idempotency_key="k1")

    with pytest.raises(PaperJournalError, match="NoLeverage"):
        j.record_paper_buy(
            symbol="TCS",
            quantity=10,
            price_inr=Decimal("4000"),
            charges_inr=Decimal("0"),
            posted_at=T0,
            idempotency_key="buy-too-big",
        )

    with pytest.raises(PaperJournalError, match="NoShortPosition"):
        j.record_paper_sell(
            symbol="TCS",
            quantity=1,
            price_inr=Decimal("4000"),
            charges_inr=Decimal("0"),
            posted_at=T0,
            idempotency_key="sell-short",
        )

    # Detect broken hash link cleanly:
    e0 = j.entries[0]
    tampered = e0.model_copy(update={"prev_sha256": "f" * 64})
    audit_tampered = verify_journal_entries((tampered,))
    assert audit_tampered.verified is False
    assert any("entry_sha256" in f or "broken_chain" in f for f in audit_tampered.failure_reasons)


def test_paper_journal_hashes_description_rejects_floats_and_mid_chain_leverage() -> None:
    """Covers description hash binding, strict Decimal args, and per-entry cash/short checks."""
    j = PaperPortfolioJournal()
    d1 = j.deposit_capital(amount_inr=Decimal("10000"), posted_at=T0, idempotency_key="dep")

    with pytest.raises(PaperJournalError, match="price_inr"):
        j.record_paper_buy(
            symbol="TCS",
            quantity=1,
            price_inr=100.0,  # type: ignore[arg-type]
            charges_inr=Decimal("0"),
            posted_at=T0,
            idempotency_key="bad-float",
        )

    tampered_desc = d1.model_copy(update={"description": "tampered description"})
    res_desc = verify_journal_entries((tampered_desc,))
    assert res_desc.verified is False
    assert any("entry_sha256" in f for f in res_desc.failure_reasons)

    # Synthetic chained entry where seq 1 spends cash negative even though seq 2 restores it.
    genesis = "0" * 64
    lines1 = (
        JournalLine(account="equity_holdings", symbol="TCS", debit_inr=Decimal("5000")),
        JournalLine(account="cash", credit_inr=Decimal("5000")),
    )
    h1 = _compute_entry_sha256(
        seq=1,
        entry_id="j1",
        idempotency_key="k1",
        payload_sha256="1" * 64,
        prev_sha256=genesis,
        posted_at=T0,
        description="short cash step",
        lines=lines1,
    )
    e1 = PaperJournalEntry(
        seq=1,
        entry_id="j1",
        idempotency_key="k1",
        payload_sha256="1" * 64,
        prev_sha256=genesis,
        entry_sha256=h1,
        posted_at=T0,
        description="short cash step",
        lines=lines1,
    )
    lines2 = (
        JournalLine(account="cash", debit_inr=Decimal("5000")),
        JournalLine(account="contributed_capital", credit_inr=Decimal("5000")),
    )
    h2 = _compute_entry_sha256(
        seq=2,
        entry_id="j2",
        idempotency_key="k2",
        payload_sha256="2" * 64,
        prev_sha256=h1,
        posted_at=T0 + timedelta(minutes=1),
        description="late deposit",
        lines=lines2,
    )
    e2 = PaperJournalEntry(
        seq=2,
        entry_id="j2",
        idempotency_key="k2",
        payload_sha256="2" * 64,
        prev_sha256=h1,
        entry_sha256=h2,
        posted_at=T0 + timedelta(minutes=1),
        description="late deposit",
        lines=lines2,
    )
    audit = verify_journal_entries((e1, e2))
    assert audit.verified is False
    assert any("NoLeverage:negative_cash_at_seq_1" in f for f in audit.failure_reasons)
