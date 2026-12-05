# Two-source EOD reconciliation

`src/sanjaya/reconciliation.py` implements the source-independent core of T0.14. It compares
two batches of daily bars and reports coverage against an explicit threshold. It is not the
foundation exit gate: no licensed price source or independent second source exists yet, so
the 99.5% measurement has not been run on real history. The engine can be run the day both
files exist.

## Denominator

The primary batch defines the denominator. A row enters it only when it is a schema-valid
`Bar`, has a valid ISIN, finite positive OHLC prices in a consistent order, a non-negative
volume, a date at or before `--as-of`, and a unique `(ISIN, date)` key. Invalid, future and
duplicate rows are reported and excluded; no silent drop is allowed.

`coverage = (denominator - missing_secondary - mismatched) / denominator`. A missing bar
counts as unreconciled. So does any selected field whose difference exceeds the relative
tolerance. A zero denominator returns `empty`, never `passed`.

Extra secondary rows are counted as `missing_primary` and reported, but they do not enter
the denominator or flatter the ratio. They remain visible because they usually mean a
universe, listing or date mismatch that a human must inspect.

## Comparison

By default all of `open`, `high`, `low`, `close` and `volume` are compared. Prices use a
relative tolerance (default 0.0005, or 0.05%); volume is compared exactly. `--fields` can
narrow the comparison, for example to `close`, but the chosen fields and the tolerance are
recorded in the report. A bar is reconciled only when every selected field is within
tolerance.

| Report field | Meaning |
|---|---|
| `primary_rows`, `secondary_rows` | Rows supplied, before any exclusion |
| `denominator` | Unique, usable primary bars at or before the cutoff |
| `reconciled` | Secondary bar present and every selected field within tolerance |
| `missing_secondary` | Primary bars with no usable secondary counterpart |
| `mismatched` | Bars with at least one field outside tolerance |
| `missing_primary` | Extra secondary bars outside the primary denominator |
| `duplicates`, `invalid`, `future` | Rows excluded, with individual issues |
| `coverage`, `threshold`, `status` | The ratio, the gate and `passed`/`failed`/`empty` |

Issues carry a stable code: `invalid-primary`/`invalid-secondary`,
`future-primary`/`future-secondary`, `duplicate-primary`/`duplicate-secondary`,
`missing-secondary`, `value-mismatch` and `extra-secondary`. The full list is in JSON; the
text renderer shows the first 20.

## Command line

```
uv run --no-sync python -m sanjaya.reconciliation \
  --primary primary.json --secondary secondary.json \
  --as-of 2026-12-04 --tolerance 0.0005 --threshold 0.995 --json
```

Each file may be a JSON list of bars or an object with a `bars` list. The reader accepts the
encodings Python's `json` module detects, including UTF-8 with or without a BOM and the
UTF-16 output produced by PowerShell redirection. Exit codes: `0` only for a clean
`passed` report, `1` for `failed`, `empty` or any error/warning finding, and `2` for unreadable
input or invalid arguments. A warning-only report (for example extra secondary bars) does not
pass the gate silently; the doctor also degrades it.
The JSON report can be passed to `sanjaya-doctor --reconciliation`; the doctor refuses a
report whose cutoff differs from its own, fails on any error finding and degrades on
warning-only reports. Errors take precedence when both severities are present.

The report's `status` describes coverage only: 199/200 matches reaches the 99.5% threshold,
but its remaining mismatch is still an error. Likewise, excluding an invalid, duplicate or
future row can leave 100% coverage of usable rows. Neither case is a clean CLI/doctor pass.

## Limits

- The engine does not fetch, license, store or adjust data. It cannot decide which vendor is
  right, and a high ratio does not prove either source is complete.
- It has no `known_at` field: `--as-of` is a bar-date cutoff, not a point-in-time knowledge
  cutoff. Time Machine receipts remain the authority for observed history.
- It does not reconstruct a survivorship-free universe or compare security masters. A common
  omission in both sources can reconcile perfectly.
- The CLI reads whole files into memory and writes no database row. The real 20-year run needs
  a storage contract, a second licensed source, restore measurement and the reconciliation
  denominator agreed with that source.
- The 99.5% threshold is a gate, not a claim that 0.5% disagreement is harmless. Investigate
  every mismatch class before signing the exit gate.

## Tests

21 unit tests cover the exact boundary (199 of 200), a failing ratio, missing and extra bars,
price and volume mismatches, tolerance, field selection, duplicates, invalid rows, future
rows, empty input, invalid parameters, the report consistency checks, the CLI exit codes and
UTF-8 BOM/UTF-16 input. Six doctor tests cover report consumption, warning degradation,
cutoff refusal and the same encodings.
