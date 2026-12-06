# End-of-day price adapters and Upstox sample fetch

Updated 6 December 2026. Upstox has a local sample-fetch command. Angel One, FYERS, TrueData and Global Datafeeds have offline adapters. Live compatibility and historical coverage are awaiting entitled samples.

The adapters under `src/sanjaya/ingest/exchange/` prepare requests for historical NSE/BSE cash equities and decode responses into `Bar` records. The receipt store preserves the raw responses. Time Machine acceptance checks the receipt against a dated security master and can also verify sessions against a trading calendar.

## Why official APIs

The requested [Reverse API Engineer repository](https://github.com/kalil0321/reverse-api-engineer) was inspected at commit `5868caea31f0f50442a716a6a1a993f049a525a6`. Its [skill](https://github.com/kalil0321/reverse-api-engineer/blob/5868caea31f0f50442a716a6a1a993f049a525a6/skills/reverse-api-engineer/SKILL.md) directs users to skip it when an official API covers the task. Both providers have historical APIs. Its MIT licence concerns the tool, not rights to market data. RAE was not installed or run; no browser session or HAR was captured. No upstream code was copied or admitted to runtime.

## Protocol evidence and open questions

| Provider | Inspected evidence | Implementation and remaining uncertainty |
|---|---|---|
| TrueData | [getBarData reference](https://truedataapi.readme.io/reference/getbardata) specifies GET `https://history.truedata.in/getbars`, symbol/from/to/interval/response and bearer authentication. Its OpenAPI response schema is effectively empty. | Plan uses `interval=eod`, `response=csv` and `YYMMDDT00:00:00` through `YYMMDDT23:59:59`. No token exchange is implemented. |
| TrueData SDK | [Official package](https://pypi.org/project/truedata/7.0.3/) was inspected in memory, not installed/imported: wheel SHA-256 `d6e46c6c769b324f3913621108890c6124a545c16423bc3d785919710d0cad03`. Its history wrapper corroborates date formatting and CSV/timestamp parsing. | Decoder's `timestamp,open,high,low,close,volume` profile, optional `oi`/`openinterest`, is **provisional until an entitled response confirms it**. Header case/order may vary. Do not treat the separate Sheets JSON interface as this REST response. Compressed SDK envelopes are unsupported. Adjustment basis is `unknown`; do not label the series raw. |
| Global Datafeeds | [GetHistory reference](https://globaldatafeeds.in/global-datafeeds-apis/global-datafeeds-apis/rest-api-documentation/function-gethistory/) defines path, parameters, Unix-second request bounds, and split adjustment enabled by default. | Plan fixes `periodicity=DAY`, `period=1`, `max=0` and `AdjustSplits=false`. No host is guessed: the subscription supplies endpoint/port. Requesting unadjusted data is recorded as `unadjusted_requested`, not verification that the provider complied. |
| Global Datafeeds response | [JSON examples](https://globaldatafeeds.in/resources/API_Example_pdf/GFDL_REST_GetHistory_JSON_FORMAT.pdf), page 3, show `OHLC` rows with uppercase fields and epoch **milliseconds**; the textual reference describes **seconds**. | Decoder requires an explicit `timestamp_unit`; no magnitude heuristic. Live endpoint behaviour must settle the discrepancy. `TRADEDQTY` is preserved as an integer; share/lot units need contractual/sample confirmation. |
| Upstox V3 | [Historical Candle Data V3](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/), [Instruments](https://upstox.com/developer/api-documentation/instruments/), [Field Pattern](https://upstox.com/developer/api-documentation/appendix/field-pattern) and [Error Codes](https://upstox.com/developer/api-documentation/error-codes) define `GET /v3/historical-candle/:instrument_key/days/1/:to_date/:from_date` (`NSE_EQ\|<ISIN>` or `BSE_EQ\|<ISIN>`, daily history from January 2000, max 1 decade per request). | Plan URL-encodes `instrument_key` and places `to_date` before `from_date` with no auth headers. Decoder requires `status == "success"` and 7-element JSON-number candle arrays `[timestamp, open, high, low, close, volume, open_interest]`; `offset` mode rejects naive/date-only stamps. Adjustment basis is not stated on the V3 candle page, so it stays `unknown` pending an entitled sample. |
| Angel One SmartAPI | The documented `getCandleData` endpoint reads history with a JSON POST. Daily candles have an offset timestamp followed by OHLC and volume. [Historical API](https://smartapi.angelone.in/docs/ResponseStructure) | Set `vendor_identifier` to the numeric symbol token mapped to that cash equity for the requested window. The plan uses `ONE_DAY`. The decoder and receipt use timestamp convention `offset`. |
| FYERS | The History API provides daily candles with epoch seconds, OHLC and volume. Equity identifiers specify both an exchange and a series. [Historical API](https://fyers.in/api-docs/v3/api/market-data/historical-data) · [Symbol formats](https://fyers.in/api-docs/v3/api/appendix/symbology-format/) | Set `vendor_identifier` to the historically mapped symbol including series. The initial allowlist covers NSE EQ/BE and BSE A/T. The plan requests `1D`; use timestamp convention `seconds` for receipts. Snapshot acceptance checks the series against the dated security master. |

See the [source comparison](research/price-history-sources.md) for provider depth and usage restrictions. Angel One and FYERS sample import requires account access and confirmation of the applicable retention and private-use terms. Keep adjustment basis `unknown` for both until verified with an entitled sample. Angel One receipts preserve the numeric instrument token for inspection. Snapshot admission and replay require a future integration with an independently verified dated token mapping.

## Fetch an Upstox sample

Generate an Analytics Token manually in Upstox Developer Apps and set `UPSTOX_ANALYTICS_TOKEN` in the ignored local `.env`. Use an existing private store directory and a cash-equity identity from your dated security master. Substitute the verified values for the PowerShell variables below. [Analytics Token setup](https://upstox.com/developer/api-documentation/analytics-token/)

```powershell
uv run --no-sync python -m sanjaya.ingest.exchange.upstox_fetch `
    --env-file .env --store $receiptStore --exchange NSE `
    --isin $verifiedIsin --symbol $verifiedSymbol --identity-reference $masterReference `
    --start $startDate --end $endDate
```

The command sends one HTTPS GET to the Upstox V3 daily-history endpoint and prints the receipt digest after validation and storage. Use inclusive `YYYY-MM-DD` dates spanning at most 366 completed calendar days. Pass the digest to `receipts.restore` to inspect the batch or to `accept_eod_receipt` with the matching historical master to admit it to a snapshot. Rate limit responses require a later retry. Only the fetch time is recorded as the observation time.

## Use the offline interfaces

```python
from datetime import UTC, date, datetime
from sanjaya.ingest.exchange.eod import EodQuery
from sanjaya.ingest.exchange import globaldatafeeds, truedata, upstox

query = EodQuery(
    isin="INE002A01018",
    exchange="NSE",
    symbol="FIXTURE&M",
    identity_reference="synthetic-mapping-v1",
    start=date(2026, 12, 1),
    end=date(2026, 12, 4),
)
# Synthetic identifiers/context, not an instrument recommendation or verified mapping.
request = truedata.plan(query)
assert request.method == "GET"
assert request.path == "/getbars"
# request.query_string safely encodes special characters; contains no authentication.

csv_fixture = b"timestamp,open,high,low,close,volume\n2026-12-04T15:30:00,100,105,99,104,1000\n"
batch = truedata.decode(
    csv_fixture,
    query,
    observed_at=datetime(2026, 12, 5, 3, tzinfo=UTC),
    timestamp_timezone="Asia/Kolkata",
)
# GDFL equivalent: globaldatafeeds.plan(query), then decode(...,
# timestamp_unit="milliseconds") after confirming the response convention.
upstox_request = upstox.plan(query)
assert (
    upstox_request.path
    == "/v3/historical-candle/NSE_EQ%7CINE002A01018/days/1/2026-12-04/2026-12-01"
)
upstox_json = (
    b'{"status":"success","data":{"candles":[["2026-12-04T00:00:00+05:30",100,105,99,104,1000,0]]}}'
)
upstox_batch = upstox.decode(
    upstox_json,
    query,
    observed_at=datetime(2026, 12, 5, 3, tzinfo=UTC),
)
```

`EodBatch` retains provider, query and identity reference, UTC receipt time, raw SHA-256, adjustment description and timestamp convention beside its bars. Receipt time must be timezone-aware and later than the requested session dates in India. It records local observation. The receipt layer below preserves the raw response and metadata for optional Time Machine acceptance.

## Immutable offline receipts

`ingest/exchange/receipts.py` connects the codecs to the existing `ObjectStore`. The caller must supply an existing private store root. `archive` decodes before writing, publishes raw bytes first, then a canonical JSON receipt containing the query, normalised batch, raw size, schema and parser revision. It returns the receipt's content-addressed reference. Keep this digest for replay, snapshot acceptance or database registration.

```python
from pathlib import Path
from sanjaya.core.object_store import ObjectStore
from sanjaya.ingest.exchange.receipts import archive, restore

# Reuse the synthetic query/csv_fixture from the preceding example.
# The private root must already exist; use a temporary directory in tests.
store = ObjectStore(Path("data/private-eod-store"))
receipt = archive(
    store,
    csv_fixture,
    provider="truedata",
    query=query,
    observed_at=datetime(2026, 12, 5, 3, tzinfo=UTC),
    timestamp_convention="Asia/Kolkata",
)
restored = restore(store, receipt.digest)
assert restored == batch
```

`restore` checks receipt and raw-object checksums, schema/parser revision, raw length, and exact reproduction of the normalised batch. Missing/corrupt objects remain explicit errors. An unsupported parser revision is refused: changes to interpretation require a revision bump and an explicit migration/replay implementation. The revision label is not a signed build attestation.

Exact retries produce the same receipt; the same raw bytes observed at a later time produce a distinct receipt while sharing the raw object. Receipt publication failure can leave an orphan raw object, but no success handle; retry is safe. No orphan deletion is performed. These are existing ObjectStore process-crash guarantees, not a measured power-loss or disaster-recovery claim.

Receipts are integrity records, not proof of source identity, licensing, historical completeness or public dissemination. A party able to replace a receipt handle can author a different self-consistent receipt. Receipt persistence is not acceptance into a Time Machine snapshot; no snapshot sequence or commit time is fabricated. Failed parses currently publish nothing and have no durable quarantine/failure record.

## Rejection and comparison rules

- Only asserted NSE/BSE cash-equity contexts and valid ISINs; one date window of at most 366 calendar days, within 2000–2099. The identity reference must name a future verified historical mapping covering the whole window; the current core validates its presence, not its truth. Symbol strings alone cannot prove instrument type.
- Naive TrueData timestamps require an explicit zone; offset-aware timestamps retain their offset before conversion to the Indian session date. Upstox `offset` mode rejects naive or date-only strings and preserves explicit offsets before converting to IST; `"Asia/Kolkata"` and `"UTC"` modes are explicit fallbacks only.
- All-or-nothing rejection of empty, malformed, duplicate-date, out-of-range or unusable OHLCV batches. No silent row dropping, fractional volume rounding or non-finite prices. Volumes (and Upstox open interest) above the signed 64-bit maximum are refused before integer conversion, and Upstox refuses string-encoded prices/volumes or boolean values. Payloads are capped at 2 MB. Rejection messages omit payload values.
- Unknown CSV schema, duplicate headers/JSON keys, non-standard JSON constants (`NaN`, `Infinity`) and unsupported GDFL/Upstox envelopes fail. Historical coverage, data truncation and absent sessions are not inferred from successfully parsing a response. `max=0` expresses an API request, not a completeness guarantee.
- Preserve the whole batch when storing or comparing. The existing `Bar` type lacks venue, adjustment and receipt fields. Before passing `batch.bars` to reconciliation, the caller must establish the same venue, historical identity, range, units and adjustment basis. Unknown TrueData and Upstox adjustment prevents an automatic real raw-price reconciliation claim.
- Some payloads omit the instrument. Offline imports rely on the caller to provide the correct request context. The Upstox fetch command archives the response with the query it issued.

## Historical identity binding and Time Machine acceptance

`ingest/exchange/acceptance.py` connects the offline EOD codecs and receipts to `SecurityMaster` (T0.8), `TradingCalendar` (T0.8), `TimeMachine` (T0.11), `check_bars` (T0.12) and `reconcile` (T0.14):

- `plan_queries`: sweeps `SecurityMaster` lifecycle, symbol/series and name periods across `[start, end]`, splitting at symbol/series changes, listing/suspension gaps and `<= 366`-day windows (`unlisted_spans` stay explicit).
- `verify_batch_identity`: verifies continuous single-symbol listing across the query window, per-bar `SecurityMaster` state and optional `TradingCalendar` trading-day validity.
- `accept_eod_receipt`: restores a receipt via `receipts.restore`, checks identity, pre-validates `TimeMachine` constraints (including `machine.registered(source_id)` and `known_at >= bar.on`), stores canonical `sanjaya-eod-bar-fact-v1` objects in `ObjectStore` and commits a pinned `Snapshot` (`quality="ambiguous", known_at=None` by default so fetched historical data never invents past `public` dissemination).
- `bars_from_as_of`, `export_time_machine` and `replay_time_machine`: extract `Bar` tuples from `AsOfResult` for quality/reconciliation checks, and serialize/rebuild committed snapshots after verifying every stored bar-fact object, restored receipt, completeness pin and manifest pin against `ObjectStore`.

## Before live integration

Obtain provider agreements permitting the exact private A0/A1 use, accounts and historical coverage evidence. Confirm GDFL's assigned HTTPS endpoint and response timestamp unit; confirm TrueData's uncompressed CSV schema, timestamp zone and adjustment convention with a licensed sample; confirm Upstox historical coverage (especially inactive/delisted securities) and split/dividend adjustment semantics with an entitled sample. Credentials belong only in ignored `.env` or OS keychain; GDFL's documented query-string access key and Upstox's bearer Analytics Token must never appear in logs or stored URLs.

Start with a small entitled Upstox window. Compare an overlapping sample from an independently sourced feed once that feed's rights, identity mapping and adjustment basis are verified. The security master and fresh PostgreSQL schema support BSE groups A and T. Existing databases need a versioned constraint migration before registering the new providers or BSE groups. T0.10 and T0.14 still require licensed ingestion, independent comparison and the existing point-in-time and restore checks.

Run `uv run --no-sync pytest tests/unit/test_vendor_eod.py tests/unit/test_eod_receipts.py tests/unit/test_eod_acceptance.py` for synthetic protocol, receipt and acceptance tests; run the full repository checks before accepting changes.
