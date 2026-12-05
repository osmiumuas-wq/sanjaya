# EOD identity binding and Time Machine acceptance — implementation plan

> Execute inline with test-driven-development, verification-before-completion and a final read-only review. Follow the shared checkout, HANDOFF.md and `antigravity:` commit conventions.

**Goal:** Connect `secmaster` (T0.8), `ingest/exchange/receipts.py` (T0.10), `time_machine.py` (T0.11), `quality.py` (T0.12) and `reconciliation.py` (T0.14) with historical symbol/listing binding, atomic Time Machine snapshot acceptance, and verifiable offline snapshot-index replay.

**Architecture:** New pure/object-store module `src/sanjaya/ingest/exchange/acceptance.py` with no network, credentials or new dependencies:
- `plan_queries`: sweeps `SecurityMaster` change points across `[start, end]`, splits on symbol/series changes, unlisted/suspended spans and `<= 366`-day EOD window limits, emitting deterministic `EodQuery` chunks plus explicit `unlisted_spans`.
- `verify_batch_identity`: verifies continuous single-symbol listing across `query.start..query.end`, per-bar `SecurityMaster` state and optional `TradingCalendar` trading-day validity.
- `accept_eod_receipt`: restores an `ObjectStore` receipt via `receipts.restore`, verifies historical identity, pre-validates `TimeMachine` atomicity (dates, sequence, `revision_of`), stores canonical bar-fact JSON objects in `ObjectStore`, and commits a pinned `Snapshot` (defaulting to `quality="ambiguous", known_at=None` so fetched history never fabricates past `public` dissemination).
- `bars_from_as_of`, `export_time_machine`, `replay_time_machine`: convert `AsOfResult` back to `Bar` tuples for `check_bars` / `reconcile`, and persist/replay an immutable canonical snapshot index verified against `ObjectStore`.

## Steps

- [x] RED: write `tests/unit/test_eod_acceptance.py` covering `plan_queries`, `verify_batch_identity`, `accept_eod_receipt`, `bars_from_as_of`, revisions/quarantine, atomicity on error, and `export_time_machine` / `replay_time_machine` across reopened `ObjectStore`s.
- [x] Verify RED failure on `pytest` before writing `acceptance.py`.
- [x] GREEN: implement `src/sanjaya/ingest/exchange/acceptance.py`.
- [x] Verify focused and full `pytest`, Ruff check/format, Pyright, and `scripts/check_dependencies.py`.
- [x] Fresh read-only review, resolve any findings, update docs/`HANDOFF.md`, and commit with `antigravity:`.

## Execution evidence

- Initial RED: `tests/unit/test_eod_acceptance.py` failed collection with `ModuleNotFoundError: No module named 'sanjaya.ingest.exchange.acceptance'`.
- First GREEN: `6` acceptance tests passed (`332` total), after fixing a leap-year test expectation (`2024-01-01..2024-12-31` is `366` days).
- First independent read-only review surfaced P1/P2/P3 defects: `replay_time_machine` trusting recomputed `snapshot_digests` over partial/forged receipts/dangling `revision_of`/non-strict JSON types, uncommitted `_versions` collision leakage in `accept_eod_receipt`, `known_at < bar.on` look-ahead, non-JSON string crashes in `bars_from_as_of`, `NamePeriod` gaps raising `NotListed`, and `date.max` overflow.
- Second independent read-only review verified all prior defects resolved and caught one remaining P3 (`decimal.InvalidOperation` / `ArithmeticError` on huge-exponent JSON floats in `loads_strict_json`). Added failing regressions first (`RED`), then added `ArithmeticError` handling and exact `batch.bars` scale verification (`GREEN`).
- Final verification on Windows/Python 3.12.14: `335` tests passed (`9` in `test_eod_acceptance.py`, `19` in `test_time_machine.py`), Ruff check/format, Pyright and dependency evidence passed. No runtime dependency, service, account or live dataset changed.
