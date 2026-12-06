"""Historical security-master binding and Time Machine acceptance for EOD receipts."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Literal

from pydantic import ValidationError

from sanjaya.core.object_store import ObjectStore
from sanjaya.ingest.exchange.eod import (
    IST,
    EodBatch,
    EodQuery,
    loads_strict_json,
)
from sanjaya.ingest.exchange.receipts import PARSER_REVISION, restore
from sanjaya.quality import Bar
from sanjaya.secmaster import Exchange, NotListed, SecurityMaster, SecurityState, TradingCalendar
from sanjaya.time_machine import (
    AsOfResult,
    HistoryError,
    Quality,
    Snapshot,
    SnapshotManifest,
    SourceVersion,
    TimeMachine,
)

BAR_FACT_FORMAT = "sanjaya-eod-bar-fact-v1"
INDEX_FORMAT = "sanjaya-eod-acceptance-index-v1"
MAX_INDEX_BYTES = 10_000_000
_MAX_WINDOW_DAYS = 366
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_BAR_FACT_KEYS = frozenset(
    {
        "format",
        "provider",
        "exchange",
        "isin",
        "on",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "adjustment",
        "receipt_digest",
        "raw_sha256",
        "identity_reference",
        "timestamp_convention",
    }
)


class AcceptanceError(ValueError):
    """Historical identity, window continuity, snapshot or index verification failed."""


@dataclass(frozen=True)
class BindingPlan:
    """Bounded vendor queries plus date spans where the security was unlisted/suspended."""

    queries: tuple[EodQuery, ...]
    unlisted_spans: tuple[tuple[date, date], ...]


def _next_day(day: date) -> date | None:
    if day == date.max:
        return None
    return day + timedelta(days=1)


def _validate_window(start: date, end: date) -> None:
    if start > end or not 2000 <= start.year <= end.year <= 2099:
        raise AcceptanceError("unsupported historical window")


def _validate_nonempty_text(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise AcceptanceError(f"{label} must be non-empty text without control characters")
    return cleaned


def _validate_digest(digest: str, label: str) -> None:
    if _DIGEST_RE.fullmatch(digest) is None:
        raise AcceptanceError(f"{label} must be a lowercase SHA-256 digest")


def _state_runs(
    master: SecurityMaster,
    *,
    isin: str,
    exchange: Exchange,
    start: date,
    end: date,
) -> list[tuple[date, date, SecurityState | None]]:
    security = master.get(isin)
    after_end = _next_day(end)
    boundaries: set[date] = {start}
    if after_end is not None:
        boundaries.add(after_end)
    for event in security.events:
        if event.exchange == exchange and start < event.effective_on <= end:
            boundaries.add(event.effective_on)
    for period in security.symbols:
        if period.exchange != exchange:
            continue
        if start < period.valid_from <= end:
            boundaries.add(period.valid_from)
        if period.valid_to is not None:
            day_after = _next_day(period.valid_to)
            if day_after is not None and start < day_after <= end:
                boundaries.add(day_after)
    for name in security.names:
        if start < name.valid_from <= end:
            boundaries.add(name.valid_from)
        if name.valid_to is not None:
            day_after = _next_day(name.valid_to)
            if day_after is not None and start < day_after <= end:
                boundaries.add(day_after)
    points = sorted(boundaries)
    runs: list[tuple[date, date, SecurityState | None]] = []
    for index, left in enumerate(points):
        if after_end is not None and left >= after_end:
            break
        if left > end:
            break
        right = min(end, points[index + 1] - timedelta(days=1)) if index + 1 < len(points) else end
        try:
            state = master.state(isin, exchange, left)
        except NotListed as error:
            raise AcceptanceError(f"incomplete security name history: {error}") from None
        if runs:
            prev_start, _, prev_state = runs[-1]
            same_none = prev_state is None and state is None
            same_listing = (
                prev_state is not None
                and state is not None
                and (prev_state.symbol, prev_state.series) == (state.symbol, state.series)
            )
            if same_none or same_listing:
                runs[-1] = (prev_start, right, state)
                continue
        runs.append((left, right, state))
    return runs


def plan_queries(
    master: SecurityMaster,
    *,
    isin: str,
    exchange: Exchange,
    start: date,
    end: date,
    master_reference: str,
) -> BindingPlan:
    """Split `[start, end]` on symbol/series changes, unlisted spans and 366-day windows."""
    _validate_window(start, end)
    reference = _validate_nonempty_text(master_reference, "master_reference")
    runs = _state_runs(master, isin=isin, exchange=exchange, start=start, end=end)
    queries: list[EodQuery] = []
    unlisted: list[tuple[date, date]] = []
    for run_start, run_end, state in runs:
        if state is None:
            unlisted.append((run_start, run_end))
            continue
        chunk_start = run_start
        while chunk_start <= run_end:
            chunk_end = min(run_end, chunk_start + timedelta(days=_MAX_WINDOW_DAYS - 1))
            identity_ref = (
                f"{reference}:{exchange}:{state.symbol}:{state.series}:"
                f"{chunk_start.isoformat()}:{chunk_end.isoformat()}"
            )
            if len(identity_ref) > 200:
                raise AcceptanceError("identity reference exceeds EodQuery limit")
            queries.append(
                EodQuery(
                    isin=isin,
                    exchange=exchange,
                    symbol=state.symbol,
                    identity_reference=identity_ref,
                    start=chunk_start,
                    end=chunk_end,
                )
            )
            chunk_start = chunk_end + timedelta(days=1)
    return BindingPlan(queries=tuple(queries), unlisted_spans=tuple(unlisted))


def verify_batch_identity(
    batch: EodBatch,
    master: SecurityMaster,
    *,
    calendar: TradingCalendar | None = None,
) -> None:
    """Verify continuous single-symbol listing across the query window and bar dates."""
    if batch.provider == "angelone":
        raise AcceptanceError("Angel One snapshot acceptance requires dated symbol-token binding")
    if batch.observed_at.tzinfo is None or batch.observed_at.utcoffset() is None:
        raise AcceptanceError("batch observation timestamp must be timezone-aware")
    if not batch.bars:
        raise AcceptanceError("batch contains no bars")
    if batch.query.end >= batch.observed_at.astimezone(IST).date():
        raise AcceptanceError("batch observation time must follow the query end date in IST")
    try:
        runs = _state_runs(
            master,
            isin=batch.query.isin,
            exchange=batch.query.exchange,
            start=batch.query.start,
            end=batch.query.end,
        )
    except LookupError as error:
        raise AcceptanceError(str(error)) from None
    if len(runs) != 1 or runs[0][2] is None:
        if any(state is None for _, _, state in runs):
            raise AcceptanceError(
                f"{batch.query.isin} is not listed on {batch.query.exchange} across the full window"
            )
        raise AcceptanceError("symbol or series changes inside the query window")
    window_state = runs[0][2]
    if window_state.symbol != batch.query.symbol:
        raise AcceptanceError(
            f"query symbol {batch.query.symbol} disagrees with master symbol {window_state.symbol}"
        )
    if batch.provider == "fyers":
        expected = f"{batch.query.exchange}:{window_state.symbol}-{window_state.series}"
        if batch.query.vendor_identifier != expected:
            raise AcceptanceError("FYERS identifier disagrees with the historical listing series")
    for bar in batch.bars:
        if bar.isin != batch.query.isin or bar.source != batch.provider:
            raise AcceptanceError("bar identity disagrees with batch metadata")
        if not batch.query.start <= bar.on <= batch.query.end:
            raise AcceptanceError("bar date falls outside the query window")
        try:
            state = master.state(bar.isin, batch.query.exchange, bar.on)
        except LookupError as error:
            raise AcceptanceError(str(error)) from None
        if state is None:
            raise AcceptanceError(f"{bar.isin} is not listed on {bar.on.isoformat()}")
        if state.symbol != batch.query.symbol:
            raise AcceptanceError("bar date symbol disagrees with query symbol")
        if calendar is not None and not calendar.is_trading_day(bar.on):
            raise AcceptanceError(f"bar date is not a trading day: {bar.on.isoformat()}")


def _canonical_json(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _bar_fact_payload(batch: EodBatch, receipt_digest: str, bar: Bar) -> dict[str, object]:
    return {
        "format": BAR_FACT_FORMAT,
        "provider": batch.provider,
        "exchange": batch.query.exchange,
        "isin": bar.isin,
        "on": bar.on.isoformat(),
        "open": str(bar.open),
        "high": str(bar.high),
        "low": str(bar.low),
        "close": str(bar.close),
        "volume": bar.volume,
        "adjustment": batch.adjustment,
        "receipt_digest": receipt_digest,
        "raw_sha256": batch.raw_sha256,
        "identity_reference": batch.query.identity_reference,
        "timestamp_convention": batch.timestamp_convention,
    }


def _bar_fact_id(batch: EodBatch, bar: Bar) -> str:
    return (
        f"eod:{batch.provider}:{batch.query.exchange}:"
        f"{bar.isin}:{bar.on.isoformat()}:{batch.adjustment}"
    )


def _bar_source_id(batch: EodBatch, bar: Bar, receipt_digest: str) -> str:
    return f"{_bar_fact_id(batch, bar)}@{receipt_digest}"


def _bar_provenance(batch: EodBatch, receipt_digest: str) -> str:
    return (
        f"provider={batch.provider};receipt={receipt_digest};"
        f"raw={batch.raw_sha256};identity={batch.query.identity_reference}"
    )


def _find_accepted_version(machine: TimeMachine, source_id: str) -> SourceVersion:
    acceptance = machine.acceptance(source_id)
    target = machine.snapshots[acceptance.sequence - 1]
    for item in target.accepted:
        if item.source_id == source_id:
            return item
    raise AcceptanceError(f"accepted version missing from snapshot: {source_id}")


def accept_eod_receipt(
    store: ObjectStore,
    machine: TimeMachine,
    receipt_digest: str,
    *,
    master: SecurityMaster,
    committed_at: datetime,
    master_reference: str,
    calendar: TradingCalendar | None = None,
    calendar_reference: str = "unverified",
    cost_schedule_reference: str = "unverified",
    configuration_reference: str = "eod-acceptance-v1",
    known_at: datetime | None = None,
    quality: Quality = "ambiguous",
    revision_of: Mapping[date, str] | None = None,
) -> Snapshot:
    """Restore and identity-check a receipt, store bar facts, and commit a Time Machine snapshot."""
    _validate_digest(receipt_digest, "receipt_digest")
    if committed_at.tzinfo is None or committed_at.utcoffset() is None:
        raise AcceptanceError("committed_at must be timezone-aware")
    reference = _validate_nonempty_text(master_reference, "master_reference")
    cal_ref = _validate_nonempty_text(calendar_reference, "calendar_reference")
    cost_ref = _validate_nonempty_text(cost_schedule_reference, "cost_schedule_reference")
    cfg_ref = _validate_nonempty_text(configuration_reference, "configuration_reference")

    batch = restore(store, receipt_digest)
    verify_batch_identity(batch, master, calendar=calendar)

    committed_utc = committed_at.astimezone(UTC)
    if committed_utc < batch.observed_at.astimezone(UTC):
        raise AcceptanceError("committed_at cannot precede receipt observation")
    if machine.snapshots and committed_utc < machine.snapshots[-1].committed_at.astimezone(UTC):
        raise AcceptanceError("committed_at cannot precede the latest committed snapshot")
    if known_at is not None:
        if known_at.tzinfo is None or known_at.utcoffset() is None:
            raise AcceptanceError("known_at must be timezone-aware")
        known_ist_date = known_at.astimezone(IST).date()
        for bar in batch.bars:
            if known_ist_date < bar.on:
                raise AcceptanceError("dissemination time cannot precede bar trading date")
    revisions = dict(revision_of or {})
    bar_dates = {bar.on for bar in batch.bars}
    if set(revisions) - bar_dates:
        raise AcceptanceError("revision_of names dates not present in batch")

    staged: list[tuple[SourceVersion, bytes]] = []
    for bar in batch.bars:
        fact_id = _bar_fact_id(batch, bar)
        source_id = _bar_source_id(batch, bar, receipt_digest)
        if machine.registered(source_id) is not None:
            raise AcceptanceError(f"source already registered or accepted: {source_id}")

        parent_id = revisions.get(bar.on)
        if parent_id is not None:
            try:
                parent = _find_accepted_version(machine, parent_id)
            except HistoryError as error:
                raise AcceptanceError(f"unknown revision parent: {parent_id}") from error
            if parent.fact_id != fact_id:
                raise AcceptanceError("revision parent names a different fact")

        fact_text = _canonical_json(_bar_fact_payload(batch, receipt_digest, bar))
        fact_bytes = fact_text.encode("utf-8")
        try:
            version = SourceVersion(
                source_id=source_id,
                fact_id=fact_id,
                value=fact_text,
                valid_from=bar.on,
                valid_to=bar.on,
                known_at=known_at,
                received_at=batch.observed_at,
                quality=quality,
                revision_of=parent_id,
                provenance=_bar_provenance(batch, receipt_digest),
                content_digest=sha256(fact_bytes).hexdigest(),
            )
        except ValidationError as error:
            raise AcceptanceError("invalid Time Machine source version metadata") from error
        staged.append((version, fact_bytes))

    versions = tuple(item[0] for item in staged)
    transformations = tuple(sorted({f"receipt:{receipt_digest}", f"raw:{batch.raw_sha256}"}))
    try:
        manifest = SnapshotManifest(
            parser=f"{batch.provider}:{PARSER_REVISION}",
            taxonomy=f"eod-cash-equity:{batch.adjustment}",
            schema_version="sanjaya-eod-receipt-v1",
            configuration=cfg_ref,
            universe=reference,
            calendar=cal_ref,
            cost_schedule=cost_ref,
            transformations=transformations,
            source_objects=tuple(sorted(version.content_digest for version in versions)),
        )
        snapshot = Snapshot(
            sequence=len(machine.snapshots) + 1,
            committed_at=committed_at,
            manifest=manifest,
            accepted=versions,
        )
    except ValidationError as error:
        raise AcceptanceError("invalid snapshot manifest or acceptance") from error

    for version, fact_bytes in staged:
        ref = store.put([fact_bytes])
        if ref.digest != version.content_digest:
            raise AcceptanceError("stored bar-fact digest mismatch")
    for version in versions:
        machine.register(version)
    machine.commit(snapshot)
    return snapshot


def _require_str(mapping: Mapping[str, object], key: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str):
        raise AcceptanceError(f"EOD bar fact field {key} must be a string")
    return value


def _parse_bar_fact_dict(payload: dict[str, object]) -> tuple[Bar, str, str, str, str]:
    if set(payload) != _BAR_FACT_KEYS:
        raise AcceptanceError("unexpected keys in EOD bar fact")
    volume = payload["volume"]
    if isinstance(volume, bool) or not isinstance(volume, int):
        raise AcceptanceError("invalid volume in EOD bar fact")
    provider = _require_str(payload, "provider")
    exchange = _require_str(payload, "exchange")
    adjustment = _require_str(payload, "adjustment")
    receipt_digest = _require_str(payload, "receipt_digest")
    _require_str(payload, "raw_sha256")
    _require_str(payload, "identity_reference")
    _require_str(payload, "timestamp_convention")
    try:
        bar = Bar(
            isin=_require_str(payload, "isin"),
            on=date.fromisoformat(_require_str(payload, "on")),
            open=Decimal(_require_str(payload, "open")),
            high=Decimal(_require_str(payload, "high")),
            low=Decimal(_require_str(payload, "low")),
            close=Decimal(_require_str(payload, "close")),
            volume=volume,
            source=provider,
        )
    except (ValidationError, ValueError, InvalidOperation) as error:
        raise AcceptanceError("invalid EOD bar fact values") from error
    return bar, provider, exchange, adjustment, receipt_digest


def bars_from_as_of(
    result: AsOfResult,
    *,
    provider: str | None = None,
    exchange: Exchange | None = None,
    adjustment: Literal["unknown", "unadjusted_requested"] | None = None,
) -> tuple[Bar, ...]:
    """Extract normalised ``Bar`` instances from a Time Machine query result."""
    bars: list[Bar] = []
    for fact in result.facts:
        if not isinstance(fact.value, str):
            continue
        try:
            payload = loads_strict_json(fact.value.encode("utf-8"))
        except (ValueError, ArithmeticError, UnicodeError, RecursionError):
            continue
        if not isinstance(payload, dict) or payload.get("format") != BAR_FACT_FORMAT:
            continue
        bar, fact_provider, fact_exchange, fact_adjustment, _ = _parse_bar_fact_dict(payload)
        if provider is not None and fact_provider != provider:
            continue
        if exchange is not None and fact_exchange != exchange:
            continue
        if adjustment is not None and fact_adjustment != adjustment:
            continue
        bars.append(bar)
    return tuple(sorted(bars, key=lambda item: (item.isin, item.on, item.source)))


def export_time_machine(machine: TimeMachine) -> bytes:
    """Serialize committed snapshots and their digests for offline replay verification."""
    payload = {
        "format": INDEX_FORMAT,
        "snapshots": [snapshot.model_dump(mode="json") for snapshot in machine.snapshots],
        "snapshot_digests": [snapshot.digest() for snapshot in machine.snapshots],
    }
    return _canonical_json(payload).encode("utf-8")


def _validate_strict_snapshot_types(raw: object) -> None:
    if not isinstance(raw, dict):
        raise AcceptanceError("snapshot entry must be a JSON object")
    sequence = raw.get("sequence")
    if isinstance(sequence, bool) or not isinstance(sequence, int):
        raise AcceptanceError("snapshot sequence must be an integer")
    if not isinstance(raw.get("committed_at"), str):
        raise AcceptanceError("snapshot committed_at must be a string")
    if not isinstance(raw.get("manifest"), dict):
        raise AcceptanceError("snapshot manifest must be a JSON object")
    accepted = raw.get("accepted")
    if not isinstance(accepted, list):
        raise AcceptanceError("snapshot accepted must be a JSON array")
    for item in accepted:
        if not isinstance(item, dict):
            raise AcceptanceError("accepted version entry must be a JSON object")
        for key in ("source_id", "fact_id", "valid_from", "received_at", "provenance"):
            if not isinstance(item.get(key), str):
                raise AcceptanceError(f"accepted version {key} must be a string")
        if item.get("valid_to") is not None and not isinstance(item.get("valid_to"), str):
            raise AcceptanceError("accepted version valid_to must be a string or null")
        if item.get("known_at") is not None and not isinstance(item.get("known_at"), str):
            raise AcceptanceError("accepted version known_at must be a string or null")
        if not isinstance(item.get("value"), str):
            raise AcceptanceError("accepted version value must be a string")


def replay_time_machine(store: ObjectStore, index_payload: bytes) -> TimeMachine:
    """Rebuild a TimeMachine after verifying snapshot digests and every stored object."""
    if not isinstance(index_payload, bytes) or not 0 < len(index_payload) <= MAX_INDEX_BYTES:
        raise AcceptanceError("invalid acceptance index size")
    try:
        data = loads_strict_json(index_payload)
    except (ValueError, ArithmeticError, UnicodeError, RecursionError) as error:
        raise AcceptanceError("malformed acceptance index JSON") from error
    if not isinstance(data, dict) or set(data) != {"format", "snapshots", "snapshot_digests"}:
        raise AcceptanceError("unsupported acceptance index envelope")
    if data["format"] != INDEX_FORMAT:
        raise AcceptanceError("unsupported acceptance index format")
    raw_snapshots = data["snapshots"]
    raw_digests = data["snapshot_digests"]
    if not isinstance(raw_snapshots, list) or not isinstance(raw_digests, list):
        raise AcceptanceError("invalid snapshot index lists")
    if len(raw_snapshots) != len(raw_digests):
        raise AcceptanceError("snapshot count does not match digest count")

    rebuilt = TimeMachine()
    restored_batches: dict[str, EodBatch] = {}
    accepted_versions: dict[str, SourceVersion] = {}
    for raw_snapshot, expected_digest in zip(raw_snapshots, raw_digests, strict=True):
        if not isinstance(expected_digest, str):
            raise AcceptanceError("invalid snapshot digest entry")
        _validate_strict_snapshot_types(raw_snapshot)
        try:
            snapshot = Snapshot.model_validate(raw_snapshot)
        except ValidationError as error:
            raise AcceptanceError("invalid snapshot record in index") from error
        if snapshot.digest() != expected_digest:
            raise AcceptanceError("snapshot digest mismatch in acceptance index")
        if not snapshot.accepted:
            raise AcceptanceError("acceptance snapshot cannot be empty")

        snapshot_receipts: set[str] = set()
        for version in snapshot.accepted:
            stored_bytes = store.get(version.content_digest)
            if not isinstance(version.value, str):
                raise AcceptanceError("accepted version value must be canonical JSON text")
            try:
                stored_text = stored_bytes.decode("utf-8")
                fact_obj = loads_strict_json(stored_bytes)
            except (ValueError, ArithmeticError, UnicodeError, RecursionError) as error:
                raise AcceptanceError("stored bar-fact object is invalid") from error
            if stored_text != version.value or not isinstance(fact_obj, dict):
                raise AcceptanceError("stored bar-fact differs from index value")
            if fact_obj.get("format") != BAR_FACT_FORMAT:
                raise AcceptanceError("stored object is not an EOD bar fact")
            if _canonical_json(fact_obj) != stored_text:
                raise AcceptanceError("stored bar-fact is not canonical JSON")

            bar, _, _, _, receipt_digest = _parse_bar_fact_dict(fact_obj)
            _validate_digest(receipt_digest, "receipt_digest")
            snapshot_receipts.add(receipt_digest)
            batch = restored_batches.get(receipt_digest)
            if batch is None:
                batch = restore(store, receipt_digest)
                restored_batches[receipt_digest] = batch

            exact_bar = next(
                (item for item in batch.bars if item.on == bar.on and item.isin == bar.isin),
                None,
            )
            if exact_bar is None or fact_obj != _bar_fact_payload(batch, receipt_digest, exact_bar):
                raise AcceptanceError("bar-fact does not match restored receipt")
            if version.fact_id != _bar_fact_id(batch, bar):
                raise AcceptanceError("version fact_id disagrees with restored bar")
            if version.source_id != _bar_source_id(batch, bar, receipt_digest):
                raise AcceptanceError("version source_id disagrees with restored bar")
            if version.valid_from != bar.on or version.valid_to != bar.on:
                raise AcceptanceError("version valid period disagrees with bar date")
            if version.received_at.astimezone(UTC) != batch.observed_at.astimezone(UTC):
                raise AcceptanceError("version receipt time disagrees with receipt")
            if version.provenance != _bar_provenance(batch, receipt_digest):
                raise AcceptanceError("version provenance disagrees with receipt")
            if version.quality != "ambiguous" and (
                version.known_at is None or version.known_at.astimezone(IST).date() < bar.on
            ):
                raise AcceptanceError("version dissemination time precedes bar date")
            if version.revision_of is not None:
                parent = accepted_versions.get(version.revision_of)
                if parent is None or parent.fact_id != version.fact_id:
                    raise AcceptanceError("version revision_of does not match an accepted parent")

            try:
                rebuilt.register(version)
            except HistoryError as error:
                raise AcceptanceError(str(error)) from error

        if len(snapshot_receipts) != 1:
            raise AcceptanceError("snapshot must pin exactly one receipt")
        only_receipt = next(iter(snapshot_receipts))
        batch = restored_batches[only_receipt]
        if batch.provider == "angelone":
            raise AcceptanceError("Angel One snapshot replay requires dated symbol-token binding")
        if {v.fact_id for v in snapshot.accepted} != {_bar_fact_id(batch, b) for b in batch.bars}:
            raise AcceptanceError("snapshot does not accept the complete restored receipt")
        expected_transforms = tuple(sorted({f"receipt:{only_receipt}", f"raw:{batch.raw_sha256}"}))
        if (
            snapshot.manifest.parser != f"{batch.provider}:{PARSER_REVISION}"
            or snapshot.manifest.taxonomy != f"eod-cash-equity:{batch.adjustment}"
            or snapshot.manifest.schema_version != "sanjaya-eod-receipt-v1"
            or snapshot.manifest.transformations != expected_transforms
        ):
            raise AcceptanceError("snapshot manifest disagrees with restored receipt")

        try:
            rebuilt.commit(snapshot)
        except HistoryError as error:
            raise AcceptanceError(str(error)) from error
        for version in snapshot.accepted:
            accepted_versions[version.source_id] = version
    return rebuilt
