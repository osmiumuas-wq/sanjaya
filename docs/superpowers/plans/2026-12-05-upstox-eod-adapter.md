# Upstox V3 offline EOD adapter — implementation plan

> Execute inline with test-driven-development, verification-before-completion and a final read-only review. Follow the shared checkout, HANDOFF.md and `antigravity:` commit conventions.

**Goal:** Prepare an offline, read-only Upstox V3 daily cash-equity EOD request planner, JSON decoder and immutable receipt dispatch without accounts, tokens, HTTP transport or live data.

**Architecture:** Extract shared strict JSON decoding (`loads_strict_json`) into `src/sanjaya/ingest/exchange/eod.py`, add `"upstox"` to `Provider`, implement `src/sanjaya/ingest/exchange/upstox.py` (`instrument_key`, `plan`, `decode`), and wire `"upstox"` into `src/sanjaya/ingest/exchange/receipts.py`. Preserve `PARSER_REVISION = "vendor-eod-v1"` because existing TrueData and Global Datafeeds receipt interpretations do not change.

**Verified primary specification (`upstox.com`, checked 5 December 2026):**
- Endpoint: `GET /v3/historical-candle/:instrument_key/:unit/:interval/:to_date/:from_date` (`/developer/api-documentation/v3/get-historical-candle-data/`). Daily history uses `unit=days`, `interval=1`, `to_date` before `from_date` in `YYYY-MM-DD` format; daily data is advertised from January 2000 with a one-decade per-request limit (`EodQuery` already caps windows at 366 days within 2000–2099).
- Cash-equity `instrument_key`: `NSE_EQ|<ISIN>` / `BSE_EQ|<ISIN>`, URL-encoded (`%7C`) in path (`/developer/api-documentation/instruments/` and `/developer/api-documentation/appendix/field-pattern`).
- Response envelope: `{"status": "success", "data": {"candles": [[timestamp, open, high, low, close, volume, open_interest], ...]}}`, where documented timestamps carry an explicit offset (`"2025-01-01T00:00:00+05:30"`).
- Error envelope: `{"status": "error", "errors": [...]}` and HTTP error status codes (`/developer/api-documentation/error-codes`).
- Adjustment basis: official V3 candle docs do not state raw vs split/dividend adjustment, so `EodBatch.adjustment` remains `"unknown"` until verified on an entitled sample.
- Rights and access: Analytics Token is read-only (no order endpoints, 1-year validity, no static IP required for historical data) and Upstox API Usage Policy explicitly allows private research, long-term storage, backtesting/ML and private paper trading without redistribution.

**Why FYERS and Angel One stay unimplemented in this step:**
- FYERS equity symbols require `{Ex}:{Ex_Symbol}-{Series}` where BSE series vary (`-A`, `-T`, etc.), `EodQuery` lacks a series field, FYERS Standard covers only five rolling years, and `fyers.in/terms-of-use` returned 404.
- Angel One SmartAPI FAQ/Historical docs were unavailable or failed HTML extraction during direct verification.

## Steps

- [x] RED: add failing Upstox request-plan, strict JSON decode, timestamp/offset, numeric-type, error-envelope, cross-vendor reconciliation and receipt archive/restore tests in `tests/unit/test_vendor_eod.py` and `tests/unit/test_eod_receipts.py`.
- [x] Verify RED failure on `pytest` before creating `upstox.py`.
- [x] GREEN: update `eod.py` (shared strict JSON loader, `Provider` literal), add `upstox.py`, refactor `globaldatafeeds.py` to reuse `loads_strict_json`, and dispatch `"upstox"` in `receipts.py`.
- [x] Verify focused and full `pytest`, Ruff check/format, Pyright, and `scripts/check_dependencies.py`.
- [x] Update `docs/vendor-eod-adapters.md` (and execute documented Upstox example) and `HANDOFF.md`, perform read-only defect review, and commit with `antigravity:`.

## Execution evidence

- Initial RED: `tests/unit/test_vendor_eod.py` failed collection with `ImportError: cannot import name 'upstox'`; `tests/unit/test_eod_receipts.py` failed with `ReceiptError: unsupported provider or timestamp convention`.
- GREEN and edge-case pass: focused suite `81` passed (`58` in `test_vendor_eod.py`, `23` in `test_eod_receipts.py`), full suite `326` passed on Windows/Python 3.12.14.
- Fresh read-only reviewer subagent reported `No findings.` and highlighted residual test coverage gaps (`Z`-suffix timestamps, fallback conventions under `receipts`, unquoted JSON `NaN` in GDFL unused fields, lowercase `'t'` separator), which were added before final verification.
- Documented Upstox example executed end-to-end against a temporary `ObjectStore`. No account, token, network call, runtime dependency or lock change.
