# sanjaya-doctor v0

T0.12 adds the first health check and a static data-quality dashboard. It is deliberately
small: it proves what the repository can check today and marks every missing system as
`unavailable`. It never turns absent evidence into a pass.

## Run it

```powershell
uv run --no-sync python -m sanjaya.doctor
uv run --no-sync python -m sanjaya.doctor --bars data/bars.json --calendar tests/fixtures/calendar_synthetic.json
uv run --no-sync python -m sanjaya.doctor --reconciliation data/reconciliation.json
uv run --no-sync python -m sanjaya.doctor --json --as-of 2026-12-04
uv run --no-sync python -m sanjaya.doctor --html build/doctor.html
```

`--bars` is an explicit local JSON batch. No source is discovered, downloaded or written.
`--reconciliation` is a report written by `sanjaya-reconcile`; the doctor validates its
cutoff and reads its coverage status and findings, but does not rerun the comparison.
Any reconciliation error fails the check even when coverage passes; warning-only findings
degrade it. `--html` writes a
self-contained page; it does not start a server. The Streamlit pages belong to T0.13.

## Checks

| Check | What v0 proves |
| --- | --- |
| `configuration` | The declared settings parse safely; only a count of masked secret fields is printed. |
| `market-structure` | `config/market_structure.json` loads with its breaks, costs and regimes. |
| `price-data` | A supplied bar batch passes schema, ISIN, price, OHLC, duplicate, future-date, freshness and optional calendar-gap checks. |
| `reconciliation` | With `--reconciliation`: the report must target the same cutoff; below-threshold or empty fails, extra-secondary warnings degrade. Without it: unavailable. |
| `hash-chain` | Unavailable: there is no ledger hash chain yet. |
| `risk-limits` | Unavailable: the Risk Kernel is not implemented. |
| `standing-orders` | Unavailable: the standing-order book is not implemented. |

The price and reconciliation checks become available only when their evidence is supplied;
the ledger, hash-chain, Risk Kernel and standing-order checks stay unavailable. A doctor that
printed `pass` for evidence it cannot see would be worse than no doctor.

## Bar batch

The file is either a JSON list or an object with a `bars` list:

```json
{
  "bars": [
    {
      "isin": "INE002A01018",
      "on": "2026-12-04",
      "open": "100.00",
      "high": "105.00",
      "low": "99.00",
      "close": "104.00",
      "volume": 1000,
      "source": "fixture"
    }
  ]
}
```

`accepted` counts schema-valid rows, not rows free of findings. A row with an invalid ISIN
or a bad OHLC range is accepted by the record and then refused by a quality check; this
keeps the finding reportable instead of turning the whole batch into one parse error.

## Findings

| Code | Severity | Rule |
| --- | --- | --- |
| `invalid-bar` | error | The row does not match the schema. |
| `invalid-isin` | error | The ISO 6166 checksum fails. |
| `non-finite-price` | error | A price is NaN or infinite. |
| `non-positive-price` | error | Open, high, low or close is zero or negative. |
| `ohlc-order` | error | High is below low. |
| `ohlc-range` | error | High is below open/close, or low is above open/close. |
| `negative-volume` | error | Volume is below zero. |
| `duplicate-bar` | error | More than one row shares an ISIN and date. |
| `future-bar` | error | The bar date is after the as-of cutoff. |
| `stale-bar` | warning | The latest bar is older than `--max-age-days`. |
| `missing-session` | warning | With `--calendar`, a trading day between two observed bars has no bar. |

A missing session is a warning, not an error: a suspension, a halt or a stock-specific
event is not a data defect. The check reports the gap for a human or a later reconciliation.

Freshness counts calendar days, not exchange sessions. A Saturday cutoff after a Friday
close therefore looks one day old; the default three-day limit leaves room for a weekend.

## Status and exit codes

| Report status | Meaning | Exit |
| --- | --- | --- |
| `healthy` | Every check passed. No unavailable check exists. | 0 |
| `degraded` | At least one warning and no failure. | 1 |
| `incomplete` | No warning or failure, but at least one check is unavailable. | 1 |
| `failed` | At least one check failed. | 2 |

With today’s repository the default report is `incomplete`, because T0.10 has no licensed
price source, no second-source report has been produced, and the ledger, hash chain, Risk
Kernel and standing-order book do not exist. That is the honest result, not a configuration
bug.

## Dashboard

The HTML page is a single file with inline CSS and no JavaScript. Every check id, status,
detail and finding is HTML-escaped. It contains no settings values, paths to secrets or
source payloads. It is not authenticated and must not be exposed as a network service.

## Limits

- The bar batch is a local file, not a Time Machine snapshot. Nothing pins the parser,
  taxonomy, universe or content digest of the batch yet.
- Freshness is measured from the newest bar per security. A security absent from the batch
  entirely cannot be found without a universe, which T0.10 will supply.
- `--reconciliation` consumes a report; it does not fetch either source, choose a vendor or
  rerun the comparison inside the doctor. The report’s denominator contract and limits are in
  [the reconciliation note](reconciliation.md). There is no corporate-action adjustment check
  and no ledger/broker reconciliation yet.
- The check does not prove that a price is correct, only that it is structurally coherent.
- There is no scheduler, alert delivery or retention policy. The doctor is a command, not
  a service.
- The world is still A0 shadow/A1 paper only. Nothing here can place, modify or cancel an
  order.
