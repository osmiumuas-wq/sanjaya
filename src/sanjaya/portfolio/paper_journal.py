"""Balanced double-entry A1 paper portfolio journal with hash chain and idempotency."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from hashlib import sha256
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
    model_validator,
)

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]

AccountName = Literal[
    "cash",
    "equity_holdings",
    "transaction_charges",
    "contributed_capital",
    "realised_pnl",
]

ZERO = Decimal("0")
_GENESIS_HASH = "0" * 64
_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)


class PaperJournalError(ValueError):
    """Unbalanced entry, negative cash, short sale, idempotency conflict, or hash tamper."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class JournalLine(_Record):
    """Single debit or credit posting leg in an atomic journal entry."""

    account: AccountName
    symbol: Ref | None = None
    debit_inr: NonNegativeDecimal = ZERO
    credit_inr: NonNegativeDecimal = ZERO

    @model_validator(mode="after")
    def _exactly_one_side(self) -> Self:
        has_dr = self.debit_inr > ZERO
        has_cr = self.credit_inr > ZERO
        if has_dr == has_cr:
            raise ValueError("journal line must carry strictly one positive side (debit or credit)")
        return self


def _compute_entry_sha256(
    *,
    seq: int,
    entry_id: str,
    idempotency_key: str,
    payload_sha256: str,
    prev_sha256: str,
    posted_at: datetime,
    description: str,
    lines: Sequence[JournalLine],
) -> str:
    canonical = {
        "seq": seq,
        "entry_id": entry_id,
        "idempotency_key": idempotency_key,
        "payload_sha256": payload_sha256,
        "prev_sha256": prev_sha256,
        "posted_at": posted_at.astimezone(UTC).isoformat(),
        "description": description,
        "lines": [line.model_dump(mode="json") for line in lines],
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256(raw).hexdigest()


class PaperJournalEntry(_Record):
    """Immutable hash-chained double-entry journal entry guaranteeing debits == credits."""

    seq: StrictInt = Field(ge=1)
    entry_id: Ref
    idempotency_key: Ref
    payload_sha256: Digest
    prev_sha256: Digest
    entry_sha256: Digest
    posted_at: Clock
    description: Ref
    lines: tuple[JournalLine, ...] = Field(min_length=2)

    @model_validator(mode="after")
    def _validate_balanced_and_hashed(self) -> Self:
        with localcontext(_CTX):
            total_dr = sum((line.debit_inr for line in self.lines), ZERO)
            total_cr = sum((line.credit_inr for line in self.lines), ZERO)
        if total_dr != total_cr:
            raise ValueError(f"unbalanced journal entry: debits={total_dr} != credits={total_cr}")
        expected_hash = _compute_entry_sha256(
            seq=self.seq,
            entry_id=self.entry_id,
            idempotency_key=self.idempotency_key,
            payload_sha256=self.payload_sha256,
            prev_sha256=self.prev_sha256,
            posted_at=self.posted_at,
            description=self.description,
            lines=self.lines,
        )
        if self.entry_sha256 != expected_hash:
            raise ValueError("entry_sha256 mismatches canonical entry contents")
        return self


@dataclass(frozen=True)
class HoldingPosition:
    """Remaining FIFO share count and carrying cost basis for one cash-equity symbol."""

    symbol: str
    quantity: int
    cost_basis_inr: Decimal


@dataclass(frozen=True)
class TrialBalanceVerification:
    """Result of full hash-chain replay and double-entry trial-balance audit."""

    verified: bool
    entry_count: int
    total_debits_inr: Decimal
    total_credits_inr: Decimal
    account_net_balances: Mapping[AccountName, Decimal]
    tip_sha256: str
    failure_reasons: tuple[str, ...]


def verify_journal_entries(entries: Sequence[PaperJournalEntry]) -> TrialBalanceVerification:
    """Independently replay entry hashes, links, and trial balance across a journal."""
    prev_hash = _GENESIS_HASH
    tot_dr = ZERO
    tot_cr = ZERO
    net_balances: dict[AccountName, Decimal] = {
        "cash": ZERO,
        "equity_holdings": ZERO,
        "transaction_charges": ZERO,
        "contributed_capital": ZERO,
        "realised_pnl": ZERO,
    }
    symbol_equity_balances: dict[str, Decimal] = {}
    failures: list[str] = []

    with localcontext(_CTX):
        for expected_seq, raw_entry in enumerate(entries, start=1):
            try:
                entry = PaperJournalEntry.model_validate(raw_entry)
            except ValueError as exc:
                failures.append(f"invalid_entry_seq_{expected_seq}:{exc}")
                continue
            if entry.seq != expected_seq:
                failures.append(f"sequence_gap:expected_{expected_seq}_got_{entry.seq}")
            if entry.prev_sha256 != prev_hash:
                failures.append(f"broken_chain_at_seq_{expected_seq}")
            prev_hash = entry.entry_sha256
            for line in entry.lines:
                tot_dr += line.debit_inr
                tot_cr += line.credit_inr
                net_balances[line.account] += line.debit_inr - line.credit_inr
                if line.account == "equity_holdings" and line.symbol is not None:
                    symbol_equity_balances[line.symbol] = (
                        symbol_equity_balances.get(line.symbol, ZERO)
                        + line.debit_inr
                        - line.credit_inr
                    )
            if net_balances["cash"] < ZERO:
                failures.append(
                    f"NoLeverage:negative_cash_at_seq_{expected_seq}:{net_balances['cash']}"
                )
            if net_balances["equity_holdings"] < ZERO:
                failures.append(
                    f"NoShortPosition:negative_total_equity_at_seq_{expected_seq}:"
                    f"{net_balances['equity_holdings']}"
                )
            for sym_name, sym_bal in sorted(symbol_equity_balances.items()):
                if sym_bal < ZERO:
                    failures.append(
                        f"NoShortPosition:negative_equity_at_seq_{expected_seq}:"
                        f"{sym_name}:{sym_bal}"
                    )

        if tot_dr != tot_cr:
            failures.append(f"trial_balance_mismatch:{tot_dr}!={tot_cr}")

    return TrialBalanceVerification(
        verified=(len(failures) == 0),
        entry_count=len(entries),
        total_debits_inr=tot_dr,
        total_credits_inr=tot_cr,
        account_net_balances=MappingProxyType(net_balances),
        tip_sha256=prev_hash,
        failure_reasons=tuple(failures),
    )


class PaperPortfolioJournal:
    """Balanced unlevered long-only A1 paper ledger with FIFO lots and idempotency."""

    def __init__(self) -> None:
        self._entries: list[PaperJournalEntry] = []
        self._by_idempotency: dict[str, PaperJournalEntry] = {}
        self._cash_inr = ZERO
        self._lots: dict[str, list[tuple[int, Decimal]]] = {}

    @property
    def entries(self) -> tuple[PaperJournalEntry, ...]:
        return tuple(self._entries)

    @property
    def cash_inr(self) -> Decimal:
        return self._cash_inr

    @property
    def positions(self) -> Mapping[str, HoldingPosition]:
        out: dict[str, HoldingPosition] = {}
        with localcontext(_CTX):
            for sym, lot_list in sorted(self._lots.items()):
                qty = sum(q for q, _p in lot_list)
                if qty > 0:
                    basis = sum((Decimal(q) * p for q, p in lot_list), ZERO)
                    out[sym] = HoldingPosition(symbol=sym, quantity=qty, cost_basis_inr=basis)
        return MappingProxyType(out)

    @staticmethod
    def _payload_digest(payload: dict[str, object]) -> str:
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return sha256(raw).hexdigest()

    def _append_entry(
        self,
        *,
        entry_id: str,
        idempotency_key: str,
        payload_digest: str,
        posted_at: datetime,
        description: str,
        lines: tuple[JournalLine, ...],
    ) -> PaperJournalEntry:
        seq = len(self._entries) + 1
        prev_hash = self._entries[-1].entry_sha256 if self._entries else _GENESIS_HASH
        clean_desc = description.strip()
        entry_hash = _compute_entry_sha256(
            seq=seq,
            entry_id=entry_id.strip(),
            idempotency_key=idempotency_key.strip(),
            payload_sha256=payload_digest,
            prev_sha256=prev_hash,
            posted_at=posted_at,
            description=clean_desc,
            lines=lines,
        )
        entry = PaperJournalEntry(
            seq=seq,
            entry_id=entry_id.strip(),
            idempotency_key=idempotency_key.strip(),
            payload_sha256=payload_digest,
            prev_sha256=prev_hash,
            entry_sha256=entry_hash,
            posted_at=posted_at,
            description=clean_desc,
            lines=lines,
        )
        self._entries.append(entry)
        self._by_idempotency[entry.idempotency_key] = entry
        return entry

    def _check_idempotency(
        self, idempotency_key: str, payload_digest: str
    ) -> PaperJournalEntry | None:
        clean_key = idempotency_key.strip()
        if not clean_key:
            raise PaperJournalError("idempotency_key cannot be empty")
        if clean_key in self._by_idempotency:
            existing = self._by_idempotency[clean_key]
            if existing.payload_sha256 != payload_digest:
                raise PaperJournalError(
                    f"conflicting payload supplied for idempotency_key {clean_key!r}"
                )
            return existing
        return None

    def deposit_capital(
        self,
        *,
        amount_inr: Decimal,
        posted_at: datetime,
        idempotency_key: str,
        note: str = "Owner A1 paper capital funding",
    ) -> PaperJournalEntry:
        if not isinstance(amount_inr, Decimal) or not amount_inr.is_finite() or amount_inr <= ZERO:
            raise PaperJournalError("deposit amount_inr must be strictly positive finite Decimal")
        if posted_at.tzinfo is None or posted_at.utcoffset() is None:
            raise PaperJournalError("posted_at must be timezone-aware")

        digest = self._payload_digest(
            {"kind": "deposit", "amount_inr": str(amount_inr), "note": note.strip()}
        )
        existing = self._check_idempotency(idempotency_key, digest)
        if existing is not None:
            return existing

        lines = (
            JournalLine(account="cash", debit_inr=amount_inr),
            JournalLine(account="contributed_capital", credit_inr=amount_inr),
        )
        entry = self._append_entry(
            entry_id=f"j-dep-{len(self._entries) + 1:05d}",
            idempotency_key=idempotency_key,
            payload_digest=digest,
            posted_at=posted_at,
            description=note,
            lines=lines,
        )
        with localcontext(_CTX):
            self._cash_inr += amount_inr
        return entry

    def record_paper_buy(
        self,
        *,
        symbol: str,
        quantity: int,
        price_inr: Decimal,
        charges_inr: Decimal,
        posted_at: datetime,
        idempotency_key: str,
    ) -> PaperJournalEntry:
        clean_sym = symbol.strip()
        if not clean_sym:
            raise PaperJournalError("symbol cannot be empty")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise PaperJournalError("quantity must be integer >= 1")
        if not isinstance(price_inr, Decimal) or not price_inr.is_finite() or price_inr <= ZERO:
            raise PaperJournalError("price_inr must be strictly positive Decimal")
        if (
            not isinstance(charges_inr, Decimal)
            or not charges_inr.is_finite()
            or charges_inr < ZERO
        ):
            raise PaperJournalError("charges_inr must be non-negative Decimal")
        if posted_at.tzinfo is None or posted_at.utcoffset() is None:
            raise PaperJournalError("posted_at must be timezone-aware")

        digest = self._payload_digest(
            {
                "kind": "buy",
                "symbol": clean_sym,
                "quantity": quantity,
                "price_inr": str(price_inr),
                "charges_inr": str(charges_inr),
            }
        )
        existing = self._check_idempotency(idempotency_key, digest)
        if existing is not None:
            return existing

        with localcontext(_CTX):
            gross = Decimal(quantity) * price_inr
            total_out = gross + charges_inr
            if total_out > self._cash_inr:
                raise PaperJournalError(
                    f"NoLeverage: required cash {total_out} exceeds available {self._cash_inr}"
                )

        lines_list = [
            JournalLine(account="equity_holdings", symbol=clean_sym, debit_inr=gross),
            JournalLine(account="cash", credit_inr=total_out),
        ]
        if charges_inr > ZERO:
            lines_list.insert(
                1,
                JournalLine(account="transaction_charges", symbol=clean_sym, debit_inr=charges_inr),
            )
        entry = self._append_entry(
            entry_id=f"j-buy-{len(self._entries) + 1:05d}",
            idempotency_key=idempotency_key,
            payload_digest=digest,
            posted_at=posted_at,
            description=f"A1 paper buy {quantity} {clean_sym} @ {price_inr}",
            lines=tuple(lines_list),
        )
        with localcontext(_CTX):
            self._cash_inr -= total_out
        self._lots.setdefault(clean_sym, []).append((quantity, price_inr))
        return entry

    def record_paper_sell(
        self,
        *,
        symbol: str,
        quantity: int,
        price_inr: Decimal,
        charges_inr: Decimal,
        posted_at: datetime,
        idempotency_key: str,
    ) -> PaperJournalEntry:
        clean_sym = symbol.strip()
        if not clean_sym:
            raise PaperJournalError("symbol cannot be empty")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise PaperJournalError("quantity must be integer >= 1")
        if not isinstance(price_inr, Decimal) or not price_inr.is_finite() or price_inr <= ZERO:
            raise PaperJournalError("price_inr must be strictly positive Decimal")
        if (
            not isinstance(charges_inr, Decimal)
            or not charges_inr.is_finite()
            or charges_inr < ZERO
        ):
            raise PaperJournalError("charges_inr must be non-negative Decimal")
        if posted_at.tzinfo is None or posted_at.utcoffset() is None:
            raise PaperJournalError("posted_at must be timezone-aware")

        digest = self._payload_digest(
            {
                "kind": "sell",
                "symbol": clean_sym,
                "quantity": quantity,
                "price_inr": str(price_inr),
                "charges_inr": str(charges_inr),
            }
        )
        existing = self._check_idempotency(idempotency_key, digest)
        if existing is not None:
            return existing

        held_qty = sum(q for q, _p in self._lots.get(clean_sym, ()))
        if quantity > held_qty:
            raise PaperJournalError(
                f"NoShortPosition: cannot sell {quantity} {clean_sym}, held {held_qty}"
            )

        with localcontext(_CTX):
            proceeds = Decimal(quantity) * price_inr
            net_cash_in = proceeds - charges_inr
            if self._cash_inr + net_cash_in < ZERO:
                raise PaperJournalError("sell charges exceed available cash")

            # Compute exact FIFO cost basis without mutating _lots until entry validates cleanly.
            rem = quantity
            cost_removed = ZERO
            updated_lots: list[tuple[int, Decimal]] = []
            for lot_qty, lot_price in self._lots[clean_sym]:
                if rem == 0:
                    updated_lots.append((lot_qty, lot_price))
                    continue
                take = min(rem, lot_qty)
                cost_removed += Decimal(take) * lot_price
                rem -= take
                left = lot_qty - take
                if left > 0:
                    updated_lots.append((left, lot_price))

            realised_pnl = proceeds - cost_removed

        lines_list: list[JournalLine] = []
        if net_cash_in > ZERO:
            lines_list.append(JournalLine(account="cash", debit_inr=net_cash_in))
        elif net_cash_in < ZERO:
            lines_list.append(JournalLine(account="cash", credit_inr=-net_cash_in))
        if charges_inr > ZERO:
            lines_list.append(
                JournalLine(account="transaction_charges", symbol=clean_sym, debit_inr=charges_inr)
            )
        lines_list.append(
            JournalLine(account="equity_holdings", symbol=clean_sym, credit_inr=cost_removed)
        )
        if realised_pnl > ZERO:
            lines_list.append(
                JournalLine(account="realised_pnl", symbol=clean_sym, credit_inr=realised_pnl)
            )
        elif realised_pnl < ZERO:
            lines_list.append(
                JournalLine(account="realised_pnl", symbol=clean_sym, debit_inr=-realised_pnl)
            )

        entry = self._append_entry(
            entry_id=f"j-sell-{len(self._entries) + 1:05d}",
            idempotency_key=idempotency_key,
            payload_digest=digest,
            posted_at=posted_at,
            description=f"A1 paper sell {quantity} {clean_sym} @ {price_inr}",
            lines=tuple(lines_list),
        )
        with localcontext(_CTX):
            self._cash_inr += net_cash_in
        self._lots[clean_sym] = updated_lots
        return entry

    def verify_chain_and_trial_balance(self) -> TrialBalanceVerification:
        """Audit full journal integrity, hash links, and zero-residual trial balance."""
        return verify_journal_entries(self._entries)
