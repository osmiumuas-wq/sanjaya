# Security master, trading calendar and corporate actions

Engine E1, built in T0.8 (plan 21.1, week 2). Four modules under
`src/sanjaya/secmaster/`, no runtime dependency, no database and no network. The
fixtures are synthetic; no real symbol, holiday or price data is present.

## What it answers

- Which ISIN is behind a symbol on an exchange on a date, and which symbol and series
  an ISIN had on that date (`SecurityMaster.resolve`, `symbol_on`, `state`).
- Whether a security was listed, suspended or delisted on that date (`is_listed`).
- What the issuer was called on that date (`name_on`).
- Whether a date is a trading day, which sessions it has, and the next or previous
  trading day (`TradingCalendar`).
- What a past close becomes after splits, bonuses, dividends and rights issues, using
  only actions that had taken effect by `as_of` (`adjust_series`).

## What it refuses

The master validates the whole set before answering anything, and reports every
problem it found, not only the first: a duplicate ISIN, overlapping name periods,
overlapping or shared symbol periods on one exchange, a symbol outside its listing, a
delisting before the listing, a resumption after delisting, or a symbol exchange with
no lifecycle event. A contradictory record would map a decision to the wrong company,
so it stops the load instead of picking a winner.

The calendar refuses a session that opens after it closes, an empty special-session
list and a regular session passed as special. It does not invent a holiday: only
declared holidays and declared special sessions exist, and weekends are closed unless
a special session (for example a Muhurat session) is declared for that day.

The adjustment refuses a merger or demerger (`UnsupportedAction`): their
cost-of-acquisition split belongs to the tax ledger, and a price factor alone would
hide the identity change. A dividend or rights issue without the cum close raises
`ValueError`; the module never reads a price to find one.

## Point-in-time rule

Every lookup takes the market date (`as_of`). An action whose ex-date is after
`as_of` is invisible to `adjust_series`, so a backtest cannot see a split before it
happened. These records carry valid time only: when a fact applied in the market.
Knowledge time, when the system learned it, arrives with the Time Machine (T0.11);
until then a correction overwrites nothing because nothing is stored yet.

## Data contract

`SecurityMaster.from_json` reads one object with a `securities` list. Each security
has a 12-character ISIN whose Luhn check digit is verified, one or more dated names,
one or more dated symbols and a list of lifecycle events:

```json
{
  "securities": [
    {
      "isin": "INE002A01018",
      "names": [{"name": "Synthetic Energy Ltd", "valid_from": "2000-01-01"}],
      "symbols": [
        {
          "symbol": "SYNENG",
          "exchange": "NSE",
          "series": "EQ",
          "valid_from": "2000-01-01"
        }
      ],
      "events": [
        {"kind": "listed", "exchange": "NSE", "effective_on": "2000-01-01"}
      ]
    }
  ]
}
```

Dates are ISO 8601. `valid_to` and `effective_on` are inclusive; omit `valid_to` for
an open period. A period may not overlap another for the same company and exchange,
and a symbol may not be shared by two companies at once. Series codes are `EQ`, `BE`,
`BZ` and `SM`; the exchange is `NSE` or `BSE`.

`TradingCalendar.from_json` reads `holidays` (date to reason) and `special_sessions`
(date to a list of sessions with `kind`, `opens`, `closes`, `reason`):

```json
{
  "holidays": {"2026-01-26": "Republic Day"},
  "special_sessions": {
    "2026-11-08": [
      {"kind": "special", "opens": "18:15", "closes": "19:15", "reason": "Muhurat"}
    ]
  }
}
```

## Where the pieces sit

| Module | Responsibility |
| --- | --- |
| `models.py` | ISIN validation, `SymbolPeriod`, `NamePeriod`, `LifecycleEvent`, `Security` |
| `master.py` | whole-set validation, dated lookups, `SecurityState` |
| `calendar.py` | `TradingSession`, `TradingCalendar`, next/previous trading day |
| `actions.py` | `Split`, `Bonus`, `Dividend`, `Rights`, `Merger`, `Demerger`, `adjust_series`, `validate_actions` |

## Limits

- Valid time only; no knowledge time, revisions or storage until T0.11.
- Synthetic fixtures only; the real holiday list and security universe wait for O1.
- A dividend factor uses the caller's cum close, not an observed ex-date price, so it
  is an approximation of total return, not a vendor-grade adjusted series.
- No merger or demerger adjustment; no cost-basis allocation; no bonus/split across
  an identity change.
- No reconciliation against a second source and no 99.5% measurement; T0.14 owns the
  exit gate.
- `validate_actions` checks the source against the master and the calendar (unknown
  ISIN, non-trading ex-date, pre-listing action, duplicate action, unknown successor);
  it does not check prices, because it has none.
- Hypothesis is not used: MPL-2.0 is outside the allow-list pending an owner
  disposition. Property tests use a fixed seed.

## Tests

```
uv run --no-sync pytest tests/unit/test_security_master.py
uv run --no-sync pytest tests/unit/test_trading_calendar.py
uv run --no-sync pytest tests/unit/test_corporate_actions.py
```

Fixtures: `tests/fixtures/secmaster_synthetic.json` and
`tests/fixtures/calendar_synthetic.json`. Every name, ISIN, symbol and date in them is
invented for the tests.
