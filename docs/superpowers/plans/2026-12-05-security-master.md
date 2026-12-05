# T0.8 Security master plan

Implements TASKS.md T0.8 and MASTER_PLAN.md 21.1 (week 2), engine E1 (plan 10).
No runtime dependency added, no storage, no service; the exchange calendar and the
corporate-action maths are library code with synthetic fixtures only.

Goal: point-in-time identity for an ISIN (dated symbols, names, series and
listing/suspension/delisting), an exchange calendar that only knows sessions the
exchange declared, and corporate actions applied backward without look-ahead; a
contradictory record is refused rather than repaired.

Approach: four small modules under `src/sanjaya/secmaster/`. `models.py` holds frozen
pydantic records and the ISO 6166 Luhn check. `master.py` validates a whole set of
records before it answers any query, and answers symbol, name, listing, resolution and
state questions for a date. `calendar.py` holds declared holidays and special sessions.
`actions.py` computes split, bonus, dividend and rights factors, refuses to adjust a
merger or demerger, and scales a series backward up to an `as_of` date. Three test
modules and two JSON fixtures were written first; the tests name the behaviour they
require rather than the functions they call.

Alternatives considered: store the records in PostgreSQL now — the Time Machine (T0.11)
owns storage, validity and revision, and a database would outrun the tests; take a
vendor adjustment library — no candidate dependency is admitted, and a twenty-line
factor is auditable; accept contradictions with a warning — a stale symbol silently
maps a decision to the wrong company, so the master refuses; use Hypothesis — its
MPL-2.0 licence is outside the allow-list and needs an owner disposition, so a seeded
`random.Random(20261205)` loop stands in; end a symbol at delisting instead of keeping
lifecycle events — identity must outlive trading, and suspension is not a rename.

## Steps

- [x] Read plan 21.1, 10 (E1) and the T0.6 records that touch identity and point-in-time
      data; fix the record shapes and the point-in-time rule.
- [x] Write the tests and synthetic fixtures first: identity and resolution, calendar,
      corporate actions and adjustment.
- [x] Run them RED for the right reasons, then implement `models.py`, `master.py`,
      `calendar.py`, `actions.py` and the package exports.
- [x] Correct the fixture the master refused (overlapping symbols) instead of loosening
      the validation; correct the test ISINs so a bad check digit is not mistaken for an
      unknown security.
- [x] Run every gate, write `docs/secmaster.md`, update HANDOFF and TASKS, and commit.

Verification: `uv run --no-sync pytest`; `uv run --no-sync ruff check .`;
`uv run --no-sync ruff format --check .`; `uv run --no-sync pyright`;
`git diff --check`.

## Progress

Windows Python 3.12.14, 5 December 2026. Base commit `8cb78ab` (T0.7).

- 31 new tests: 10 identity and resolution, 8 calendar, 13 corporate actions, including
  one seeded 100-case property loop. Full suite: 146 passing in about nine seconds.
- Ruff clean, formatting 166 files, Pyright 0 errors, `git diff --check` clean.
- RED evidence: the first run failed at collection on a missing colon in a test, then
  the master refused `SYNENG`/`SYNENRG` because the fixture gave the company two
  symbols at once. The fixture was wrong, not the rule; it was corrected to end
  `SYNENG` the day before `SYNENRG` starts, and the suite went green.
- The first attempt declared `kind` as a `str` field on the base record and as a
  `Literal` on each subclass; Pyright rejects that as an invariant override on a
  mutable field. `kind` became a read-only property named by the class, which keeps one
  source of truth and the same output.
- Unknown-ISIN tests initially used invented ISINs whose check digits did not validate,
  so pydantic refused the record before the code under test saw it. The tests now
  compute a valid check digit for a body that the master does not contain.

## Rulings and limits

- Valid time only. These records say when a fact applied in the market, not when the
  system learned it. Knowledge time, bitemporal storage and revision fixtures belong to
  the Time Machine (T0.11); `as_of` here is the market date.
- No real holiday list, symbol list or price. The fixtures are synthetic and named so.
  Real data waits for O1; presenting a fixture as market data would break the hard
  rules.
- A merger or demerger cannot be adjusted here. Its cost-of-acquisition split belongs
  to the tax ledger, and approximating it would corrupt the series; `UnsupportedAction`
  is the deliberate stop.
- A dividend or rights factor needs the cum close of the observation before the
  ex-date, which the caller supplies. The module never reads a price file and never
  invents the ex-date move. This is a documented approximation, not a total-return
  series.
- Suspension does not end a symbol period: the symbol stays, `is_listed` says false,
  and a resumed security becomes listed again. A delisted security's symbols must end
  before the delisting date, or the master refuses the record.
- No reconciliation with a second source, no storage and no query API over a database.
  Those are T0.11–T0.14; the T0.14 exit gate still owns the 99.5% figure.
- Hypothesis stays out until the owner rules on MPL-2.0 (T0.5 inventory).
