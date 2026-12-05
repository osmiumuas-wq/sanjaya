# Market-structure registry (T0.9)

`config/market_structure.json` records every dated change in MASTER_PLAN.md 6.7, the
cost components of plan 6.4 and the intraday session regimes that follow from those
changes. `src/sanjaya/execution/market_structure.py` loads and validates it.

T0.9 is complete. Plan 30.7 requires every operational claim to carry a primary source,
an observation date, an effective date, a review date and a status. On 5 December 2026
all nine breaks and every market charge were read from primary NSE, SEBI and BSE
documents. Brokerage and the depository charge are contractual: they are marked as such
and are never priced as market facts. The baseline and live timetables are empty
placeholders for a standard and a superseded regime; no rate or time is guessed. A future
effective date is not a status: the unexecuted-order change is verified and effective
8 February 2027.

## What it holds

- Nine breaks: T+1 settlement, optional T+0, the block windows, the April 2026 STT and
  retail-algo changes (registered separately even though plan 6.7 lists them in one
  row), the closing auction going live, the revised pre-open and the December 2026
  ten-minute closing auction, plus the February 2027 unexecuted-order change. The block
  framework took effect on 8 December 2025, not the plan's "about 7 December"; the
  primary NSE circular is why the registry differs from the plan.
- Nine cost components: STT, stamp duty, exchange charges, the SEBI fee, GST,
  brokerage and the depository charge. Seven market charges are verified against primary
  tariffs; brokerage and the depository charge are contractual parameters, not one market
  rate. The exchange charge is the exact NSE rate (0.00297%), not the plan's "about
  0.003%".
- Five session regimes: a baseline, the block windows, the closing auction going live,
  the revised pre-open and the ten-minute closing auction. Regimes that change the
  session start on the same date as their break; the loader refuses a session break
  without a regime.

## Guards

- `verified` requires a primary source and an observation date; `secondary` cannot cite
  only the plan. A row that cannot meet the bar stays `unresolved`; the
  effective date, not the status, says whether it is in force.
- `priceable_on` raises `UnverifiedCost` while any selected market component is not
  verified, so an estimate cannot quietly become a cost. Contractual components are
  returned by `contractual_costs_on` and must be supplied from the broker's tariff.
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

- The block, pre-open and ten-minute regimes have timetables. The baseline and live
  regimes have empty windows: the baseline is the ordinary 09:15-15:30 continuous session
  and the live regime was superseded on 7 December 2026. They are date boundaries, not
  executable timetables. The daily trading calendar (which dates trade) is
  `sanjaya.secmaster.calendar` from T0.8.
- No cost arithmetic here: the registry says which components apply on a date, not how
  to total them. A calculator belongs to the backtest/execution path and must consume
  only `priceable_on` selections.
- No capital-gains tax and no broker-specific tariff. Brokerage and the depository
  charge stay parameters; the verified market charges are the statutory and exchange
  levies, not a broker's all-in price.
- The SEBI fee's `effective_from` is the 17 April 2026 update of the NSE page, not a
  statutory commencement; earlier applicability is not asserted. Historical cost
  schedules belong to the Time Machine, not this registry.
- No reconciliation against a second source and no 99.5% measurement; T0.14 owns the
  exit gate.
- The registry is JSON, which is valid YAML 1.2, so the config convention holds while the
  loader needs only the standard library. Adding a YAML parser was rejected: a new
  direct dependency changes `uv.lock`, and the T0.5 admission gate correctly refuses an
  unreviewed lock change.

## Verification evidence (5 December 2026)

| Row | Source | What it established |
| --- | --- | --- |
| T+1 settlement | NSE/CMTR/54992 | all remaining stocks from 27 January 2023 |
| T+0 settlement | SEBI CIR/2024/20 | optional beta from 28 March 2024 |
| Block windows | SEBI CIR/P/2025/134, NSE/CMTR/71394 | 08:45-09:00 and 14:05-14:20, INR 25 crore, live 8 December 2025 |
| STT on derivatives | BSE STT/CTT master circular | 1 April 2026; futures 0.02% to 0.05%, options 0.10% to 0.15% |
| Cash STT | BSE STT/CTT master circular | 0.1% delivery both sides, 0.025% intraday sell |
| Closing auction live | NSE/CMTR/75479 | live 3 August 2026 |
| Ten-minute auction | NSE CAS 2.0 FAQ | 7 December 2026; 15:30-15:40, matching to 15:45, post-close 15:50-16:00 |
| Unexecuted CTS orders | NSE CAS 2.0 FAQ | 8 February 2027 |
| Retail algo | SEBI CIR/2025/132 | all brokers from 1 April 2026 |
| Revised pre-open | SEBI CIR/2765/2026 | 09:00-09:15 from 7 September 2026 |
| Stamp duty | NSE levies page | 0.015% delivery buy, 0.003% non-delivery buy, from 1 July 2020 |
| Exchange charge | NSE/FA/73061 | Rs 297 per crore (0.00297%) from 1 March 2026 |
| SEBI turnover fee | NSE levies page | 0.0001% (Rs 10 per crore) |
| GST | NSE levies page | 18% on brokerage, exchange and the SEBI fee |

The PDFs could not be read through the ordinary fetch path (unsupported content type,
or timeouts on the NSE archive). They were downloaded with `Invoke-WebRequest` and
their text extracted with a temporary `pypdf` install outside the project; no project
dependency or lock file changed.

## Tests

```
uv run --no-sync pytest tests/unit/test_market_structure.py
```

Twenty tests: plan coverage, status honesty, source and review metadata, version
selection, overlap refusal, unverified-market-price refusal, the market/contractual
split, regime changes on the day, window ordering, duplicate identifiers, the all-break
verified set, the block, pre-open and ten-minute timetables.
