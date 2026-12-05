# Market-structure registry (T0.9, partial)

`config/market_structure.json` records every dated change in MASTER_PLAN.md 6.7, the
cost components of plan 6.4 and the intraday session regimes that follow from those
changes. `src/sanjaya/execution/market_structure.py` loads and validates it.

The registry is deliberately **unresolved**. Plan 30.7 requires every operational claim
to carry a primary source, an observation date, an effective date, a review date and a
status. Nothing here has been read from a primary source yet, so no row may price a
trade, and TASKS.md T0.9 stays unticked until it has.

## What it holds

- Nine breaks: T+1 settlement, optional T+0, the block windows, the April 2026 STT and
  retail-algo changes (registered separately even though plan 6.7 lists them in one
  row), the closing auction going live, the revised pre-open and the December 2026
  ten-minute closing auction, plus the February 2027 unexecuted-order change.
- Nine cost components: STT, stamp duty, exchange charges, the SEBI fee, GST,
  brokerage and the depository charge, from the plan's December 2026 table. They are
  approximations, and the registry says so.
- Five session regimes: a baseline, the block windows, the closing auction going live,
  the revised pre-open and the ten-minute closing auction. Regimes that change the
  session start on the same date as their break; the loader refuses a session break
  without a regime.

## Guards

- `verified` requires a primary source and an observation date; `secondary` cannot cite
  only the plan. A row that cannot meet the bar stays `unresolved` (or `scheduled` when
  it is a future change).
- `priceable_on` raises `UnverifiedCost` while any selected component is not verified,
  so an estimate cannot quietly become a cost.
- Two versions of the same charge for the same product and side may not overlap; two
  session regimes may not start on the same date.
- Identifiers are unique within each list, and breaks are never silently dropped.

## How to verify a row

1. Read the primary source (exchange circular, SEBI regulation, gazette, depository
   tariff). Add its URL and set `tier: primary`.
2. Set `observed_on` to the date it was read, `effective_from` to the date the rule
   applies, and `status: verified`.
3. For a session regime, fill the timetable windows only from that source. An empty
   timetable is an unresolved fact, not an invitation to guess.
4. Re-run the tests; they require every break, cost and regime to keep its metadata.

## Limits

- No timetable is filled in yet, so the intraday session calendar is a change registry,
  not an executable calendar. The daily trading calendar (which dates trade) is
  `sanjaya.secmaster.calendar` from T0.8.
- No cost arithmetic here: the registry says which components apply on a date, not how
  to total them. A calculator belongs to the backtest/execution path and must consume
  only `priceable_on` selections.
- No capital-gains tax and no broker-specific tariff; plan 6.4's figures are
  discount-broker approximations.
- No reconciliation against a second source and no 99.5% measurement; T0.14 owns the
  exit gate.
- The registry is JSON, which is valid YAML 1.2, so the config convention holds while the
  loader needs only the standard library. Adding a YAML parser was rejected: a new
  direct dependency changes `uv.lock`, and the T0.5 admission gate correctly refuses an
  unreviewed lock change.

## Tests

```
uv run --no-sync pytest tests/unit/test_market_structure.py
```

Thirteen tests: plan coverage, status honesty, source and review metadata, version
selection, overlap refusal, unverified-price refusal, regime changes on the day, window
ordering and duplicate identifiers.
