# Reconciliation core — implementation notes

Date: 5 December 2026. Task: T0.14, source-independent part.

## Goal

Make the foundation exit gate measurable before a licensed primary source and an independent
secondary source exist. The engine must have an explicit denominator, fail closed, and make
every excluded row visible. It must not pretend that a synthetic comparison is the gate.

## RED

`uv run --no-sync pytest tests/unit/test_reconciliation.py -q` first failed at collection:
`ModuleNotFoundError: No module named 'sanjaya.reconciliation'`. The tests were written
before the module.

## Decisions

1. The primary source defines the denominator. Letting the union of both sources define it
   would let a sparse primary look better by adding secondary-only rows, and would punish a
   complete primary for a vendor bug in the secondary.
2. Missing and mismatched bars both reduce coverage. Reporting only mismatches would count a
   missing bar as agreement.
3. Extra secondary rows are outside the denominator but are reported as warnings. They signal
   a universe/listing mismatch that a coverage ratio alone would hide.
4. Default comparison includes all OHLC fields and exact volume. Limiting v0 to close would
   allow a wrong high, low or volume to pass the gate.
5. Relative price tolerance is explicit and recorded. A fixed rupee tolerance would behave
   differently for a Rs 10 stock and a Rs 10,000 stock.
6. Invalid, future and duplicate rows are excluded with issues. A duplicate key cannot be
   resolved by picking one row silently; a future bar cannot enter a historical denominator.
7. Empty denominator is `empty`, not `passed`. The gate fails closed.

## Findings during implementation

- The first draft shadowed Pydantic `Field` with a `Literal` alias; the local test run caught
  the collection error before any report was produced.
- A nested quote in a generated f-string produced a syntax error; the message is now built
  before formatting. This was an implementation defect, not a semantic change.
- The 99.5% boundary needed an exact test (199/200), not only a below-threshold test; a
  rounded ratio could otherwise pass or fail at the boundary by accident.
- The first real CLI run found that PowerShell redirection wrote UTF-16, which the original
  UTF-8-only reader rejected. The reader now uses `json.loads` on bytes, and tests cover a
  UTF-8 BOM and UTF-16; the fix is interoperability, not a relaxed data check.

## Verification

- 21 tests: `uv run --no-sync pytest tests/unit/test_reconciliation.py -q`
- 6 doctor integration tests: `uv run --no-sync pytest tests/unit/test_doctor.py -q`
- `ruff check`, `ruff format --check` and `pyright` on both changed Python files.
- Full repository gates are run before the commit.

## Limits and next step

The real measurement still needs O1: a licensed primary history, an independent second
source, an agreed universe and date range, and the restore drill. The core deliberately has
no source adapter, database or corporate-action adjustment. The next step is to connect the
chosen source export to this denominator contract, not to lower the threshold.
