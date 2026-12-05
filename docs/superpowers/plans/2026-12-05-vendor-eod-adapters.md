# Vendor EOD adapter preparation — implementation plan

> Use the executing-plans and test-driven-development workflows inline. The owner's shared-checkout and commit workflow takes precedence over worktree/helper-script conventions.

**Goal:** Prepare TrueData and Global Datafeeds read-only EOD protocol adapters without accounts, credentials or live data access.

**Architecture:** Pure request descriptions and payload decoders, with an explicit cash-equity mapping, requested date window and receipt provenance. No HTTP transport, authentication, browser capture, storage or scheduler. A decoder cannot turn a received row into evidence of historical public availability or a complete archive.

**Tech stack:** Python 3.12 standard library and the existing Pydantic Bar model; unchanged dependencies.

**Spec:** MASTER_PLAN.md 9.1–9.2, 30.3; AGENTS.md; owner's request to implement both vendors and subsequent confirmation that no accounts or permissions exist. Design choices delegated by “do whatever u want”. T0.10 remains open until licensed history is loaded.

## Design and approaches

Reverse API Engineer was inspected at upstream commit `5868caea31f0f50442a716a6a1a993f049a525a6`. Its skill says to skip capture when an official API covers the task. Both providers publish historical APIs. The selected approach is independent implementation of their documented protocols. Capturing logged-in private traffic adds no capability while accounts are absent. Installing full vendor SDKs adds dependencies and unrelated capabilities; neither SDK nor RAE is admitted or copied.

One bounded task prepares both codecs against synthetic data. A request description contains GET path/query parameters only, no credentials. TrueData uses `/getbars`, `interval=eod`, CSV and explicit calendar-day boundaries. Its price-adjustment basis remains unknown. Global Datafeeds uses `/GetHistory/`, `DAY`, `period=1`, Unix-second bounds, JSON and explicit `AdjustSplits=false`. The live endpoint is assigned with the subscription and is not guessed.

GDFL's prose says response epoch seconds, whereas its JSON examples contain milliseconds. Require an explicit response unit; do not guess by magnitude. Require the caller to supply a timestamp timezone for naive TrueData timestamps. Both decisions remain unverified against an entitled response.

## Task 1: Offline request plans and decoders

Files: `src/sanjaya/ingest/exchange/eod.py`, `truedata.py`, `globaldatafeeds.py`; `tests/unit/test_vendor_eod.py`; `docs/vendor-eod-adapters.md`.

Interfaces:

- `EodQuery`: frozen cash-equity context: ISIN, exchange (NSE/BSE), vendor symbol, identity-reference identifier, inclusive start/end dates. Bounded to 366 days and one historical identity interval; historical mapping must be supplied by a future licensed security-master integration.
- `RequestPlan`: immutable provider, GET path, tuple of non-secret query pairs. It cannot send requests.
- `EodBatch`: immutable provider/context, validated bars, receipt UTC time, raw SHA-256, adjustment description and timestamp convention. No publication timestamp or completeness claim.
- Provider `plan(query)` and `decode(payload: bytes, query, observed_at, timestamp_timezone/unit)` functions.

Steps:

- [x] Write synthetic tests for exact request bounds, special-character encoding, cash-only/date/identity guards; decoder schema errors, invalid OHLCV, non-finite/fractional values, duplicate/out-of-window rows, empty payloads, error payloads, timestamps/UTC receipt and raw hashes. Test cross-vendor normalisation through existing reconciliation.
- [x] Run focused tests first; expect missing-module collection failure.
- [x] Implement pure codecs with all-or-nothing rejection, bounded payload size, Decimal price handling and value-free exceptions. Never log raw payloads or infer old observation time. Expected TrueData CSV columns are a provisional profile to verify with an entitled sample, not a claimed live schema guarantee.
- [x] Run focused tests, then full pytest, Ruff, formatting, Pyright and dependency evidence verification. Expect success with no new dependency.
- [x] Fresh read-only review, correct material findings with failing regression tests, update HANDOFF/TASKS and commit.

## Review focus

- A vendor error body must never be interpreted as an empty success.
- Schema drift, duplicated headers/JSON keys and fractional quantities must not silently change values.
- Seconds/milliseconds and timezone conversion must not move a bar into the wrong session.
- Receipt time is independent of historical session date; current-day partial bars are refused.
- The request has one asserted identity; neither decoder proves the vendor returned that identity or historical completeness. Document this limitation rather than inventing evidence.

## Execution evidence

- Initial RED: focused test collection failed because the adapter modules did not exist.
- Added numeric bound regressions: two failures demonstrated unbounded quantity conversion; both passed after a signed 64-bit cap before conversion. An incorrectly placed test block caused a NameError during test authoring and was corrected before verification.
- Final focused suite: 37 passed. Full suite: 282 passed on Windows/Python 3.12.14; Ruff and Pyright passed; dependency evidence verifier passed, no lock changes. Formatting checked after formatting the documentation example.
- Final review: independent reviewer hit a usage limit before a verdict. Parent performed the final source/test/document review; this is self-review, not independent approval.
- Ruling: bounded offline implementation is complete; live transport is deferred because the owner confirmed no accounts or usage permissions. Cost: entitled sample validation and remaining ingestion work are still required.
- Ruling: timezone/unit and TrueData CSV profile remain explicit provisional contracts. Cost: an entitled sample may require adapting these codecs; no live compatibility is claimed.
- Review exclusions: no automated inference of identity, source independence, completeness or adjustment correctness. Existing plan gates require these in the future licensed pipeline; current batch metadata preserves the necessary context.
- Shared checkout and HANDOFF/commit workflow followed as the owner's instructions require; no worktree or helper-script workspace was created.
