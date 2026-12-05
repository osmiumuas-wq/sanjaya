# Offline EOD receipts — implementation plan

> Execute inline with test-driven-development, verification-before-completion and one final read-only review. The owner's shared checkout and HANDOFF/commit conventions apply.

**Goal:** Persist validated vendor responses and reproducible receipt metadata in the existing content-addressed object store.

**Spec:** MASTER_PLAN.md 9.2, 19.6, 30.2–30.3; existing offline adapters and their documented limitations. The owner authorised continued implementation, with no provider accounts or permissions available.

**Architecture:** Decode first, publish raw bytes, then publish a canonical receipt referencing those bytes and containing the normalised batch. The receipt digest is the handle returned to the caller. Reopening verifies both objects and re-decodes the raw response against the recorded query/conventions; different output or unsupported schema/parser revision fails closed. No network, database, mutable latest pointer, inferred public time or Time Machine snapshot commitment.

**Approaches:** Reuse the existing ObjectStore's no-overwrite publication and checksum reads. A new database ledger is a larger integration with crash/transaction requirements; a mutable JSON file would undermine immutable evidence. This small step keeps no alternate storage mechanism.

**Tech stack:** Python 3.12, existing Pydantic and ObjectStore; no dependency changes.

## Task 1

Files: new `src/sanjaya/ingest/exchange/receipts.py`, `tests/unit/test_eod_receipts.py`; extend `docs/vendor-eod-adapters.md`, HANDOFF.md and TASKS.md.

Interfaces:

- `archive(store, payload, *, provider, query, observed_at, timestamp_convention) -> ObjectRef`: only the two supported providers; dispatch exact timestamp convention to existing decoder. Returns receipt reference only after raw and receipt publication succeeds.
- `restore(store, receipt_digest) -> EodBatch`: reads receipt and referenced raw object, validates schema/version and byte length, re-decodes raw, compares full normalised batch including query, observation time and adjustment description. Returns validated batch or a value-free `ReceiptError`; filesystem corruption/absence stays explicit via ObjectStore exceptions.
- Private frozen receipt schema: fixed format/version, parser revision, raw size and batch. Canonical sorted JSON without duplicate keys; immutable references, not a signature or proof of entitlement.

Steps:

- [x] RED: tests for both providers across a new store instance; idempotent exact retry; distinct receipt for later observation with raw deduplication; rejected data leaves no objects; failed receipt publication leaves only raw orphan; corruption/missing objects and internally inconsistent or unsupported receipts fail closed.
- [x] GREEN: implement sequential publish and strict replay validation with the existing codecs; no API for claiming an arbitrary pre-built batch matches raw bytes.
- [x] Verify focused and full pytest, Ruff, formatting, Pyright and dependency evidence. Execute a documentation example if added.
- [x] Review, update handoff and commit.

## Review focus

- Raw bytes must be published before any receipt can refer to them.
- Parse failures cannot publish accepted receipts; partial publication cannot return a success handle.
- Identical raw bytes with different request/observation context must not collapse into one receipt.
- A checksum-valid but inconsistent receipt must fail replay, and unknown decoder versions must not be silently reinterpreted.
- Digests are integrity checks, not authenticity or completeness proofs. Receipt observation is not acceptance into a Time Machine snapshot.

## Execution evidence

- RED: test collection failed on the missing receipts module before implementation.
- GREEN: 17 receipt tests passed; full suite 299 passed on Windows/Python 3.12.14.
- Ruff, formatting (194 files), Pyright and dependency evidence checks passed. Pyright initially caught two string date arguments in a test fixture; these now use typed dates.
- Both documentation examples executed against a temporary private ObjectStore.
- No dependencies, vendor calls, credentials or live datasets added. No database or Time Machine snapshot admission claimed.
- Final read-only review found that missing format/parser_revision fields silently defaulted. Both missing-field regressions failed first, then passed after the fields became required and archive supplied them explicitly. Final focused suite: 19 passed; final full suite: 301 passed, Ruff/format/Pyright clean.
- Review scope rulings: checksum integrity is not authorship/licensing/query authenticity; keep that documented boundary. Raw orphans on failed receipt publication are intentional and require future indexing/cleanup policy. Power-loss and full recovery guarantees remain the ObjectStore's documented limits. Timestamp and adjustment assumptions are unchanged provisional codec contracts. Network, quarantine, indexing and Time Machine admission are separate integration tasks. The trusted private store is not an external upload surface; ObjectStore reads may allocate before receipt size validation. These limits must be revisited before exposing ingestion or uploads externally; no such exposure is added here.
- No deferred minor findings. The reviewer identified no other actionable issue; fixes were verified by red-to-green regressions and the complete suite, without a second review cycle.
