# T0.9 Market-structure registry plan

Implements TASKS.md T0.9 and MASTER_PLAN.md 6.4, 6.7 and 30.7. No runtime dependency
added, no service and no storage; the registry is data plus a loader that refuses an
unverified claim.

Goal: every dated change in plan 6.7, every cost component in plan 6.4 and the intraday
session regimes that follow from those changes are recorded with an effective date, a
source, a review date and a status, so the system can say what it knows and refuse to
price a trade on what it has not verified.

Approach: `config/market_structure.json` holds the registry;
`src/sanjaya/execution/market_structure.py` validates it as one set and answers three
questions: which breaks were in force on a date, which session regime applies, and
which costs apply to a product and side. A `verified` claim needs a primary source and
an observation date; `priceable_on` raises `UnverifiedCost` while any selected
component is unverified. The first tests were written before the loader; the suite now has twenty.

Alternatives considered: add PyYAML and keep the registry in YAML — `uv add pyyaml`
changed `uv.lock`, and the T0.5 admission gate then refused every review with
`Application lock changed; refresh admission evidence`; the dependency was reverted and
the registry became JSON, which is valid YAML 1.2 and needs only the standard library.
Copy the plan's figures into code — a silent constant is exactly how an approximate
rate becomes a priced trade. Mark the plan's rows `verified` because the plan is dated
5 December 2026 — the plan is a design document, not an observation of an exchange
circular. Fill the session timetables from general knowledge — the point of the
registry is that an empty timetable is a visible gap, not a plausible guess.

## Steps

- [x] Read plan 6.4, 6.7 and 30.7; list the nine dated changes, nine cost components
      and the session regimes they imply.
- [x] Write the tests first: coverage, status honesty, source metadata, version
      selection, overlap refusal, unverified-price refusal, regime boundaries, window
      ordering and duplicate identifiers.
- [x] Write the loader and the registry; run them RED for the right reasons, then
      green.
- [x] Revert the YAML dependency after the admission gate refused the lock change and
      convert the registry to JSON.
- [x] Read a primary source for every remaining row, set its URL, observation date and
      status, fill a timetable only from that source, and tick TASKS.md T0.9.

Verification: `uv run --no-sync pytest`; `uv run --no-sync ruff check .`;
`uv run --no-sync ruff format --check .`; `uv run --no-sync pyright`;
`git diff --check`.

## Progress

Windows Python 3.12.14, 5 December 2026. Base commit `8cea741` (T0.9 registry scaffold); verified rows added on top.

- 20 tests in the module; the registry scaffold landed in `8cea741` and the primary
  verification in the following commit. Ruff clean, formatting 170 files, Pyright 0
  errors.
- RED evidence: the first test run failed on a missing comma in a helper signature
  (collection error, not a behavioural failure); once it ran, the registry refused
  `duplicate id: block-windows` because a session regime and its break shared the name.
  The fix was to scope uniqueness to each list, not to rename the regime: a break and
  the regime it starts are the same fact and should read the same.
- Pyright saw the aliased `schema` field and demanded `schema=` while the tests passed
  `schema_version=`; the tests now build the model through `model_validate`, which
  keeps the public field name and the alias honest.
- Dependency finding: `uv add pyyaml` succeeded, but seven dependency-review tests then
  failed with `Application lock changed; refresh admission evidence`. Refreshing the
  lock hash without a fresh review would defeat the gate, so the dependency was
  reverted and the registry converted to JSON.

## Verification (5 December 2026)

The PDFs were downloaded with `Invoke-WebRequest` and read with a temporary `pypdf`
install outside the project; the normal fetch path rejects PDFs or times out on the NSE
archive. All nine breaks and the block, pre-open and ten-minute regimes were confirmed: T+1 from 27 January 2023
(NSE/CMTR/54992), T+0 from 28 March 2024 (SEBI CIR/2024/20), block windows from
8 December 2025 (SEBI CIR/P/2025/134 and NSE/CMTR/71394), higher derivative STT from
1 April 2026 (BSE STT/CTT master circular), closing auction live from 3 August 2026
(NSE/CMTR/75479), and the ten-minute auction from 7 December 2026 with derivatives to
15:45 (NSE CAS 2.0 FAQ). The unexecuted CTS order change is sourced and effective 8 February 2027. The retail algo framework applies to all brokers from 1 April 2026
(SEBI CIR/2025/132), and the revised pre-open runs 09:00-09:15 from 7 September 2026
(SEBI CIR/2765/2026). The two cash STT components were also verified at 0.1% delivery
and 0.025% intraday sell. Stamp duty, the SEBI fee and GST come from the NSE levies page;
the exchange charge from NSE/FA/73061 at Rs 297 per crore (0.00297%) from 1 March 2026.
Brokerage and the depository charge are marked `contractual` and are not market facts.

Finding: plan 6.7 says the block framework took effect "about 7 December 2025"; the NSE
circular makes it live on 8 December 2025, so the break and its regime use 8 December.
Finding: the CAS 2.0 FAQ puts the ten-minute auction at 15:30-15:40, matching to 15:45,
post-close 15:50-16:00, and equity derivatives to 15:45.

## Rulings and limits

- T0.9 is complete and ticked. All nine breaks and all seven market charges are verified.
  Brokerage and the depository charge are contractual parameters, not one market rate.
- The block framework's verified date is 8 December 2025, one day later than plan 6.7.
  The registry follows the circular.
- The baseline and live session regimes have empty timetables. The live regime was
  superseded on 7 December 2026, and its original intraday times were not read; the
  baseline is the ordinary continuous session. They are date boundaries, not executable
  calendars. The block, pre-open and ten-minute timetables are sourced.
- The SEBI fee's `effective_from` is the 17 April 2026 update of the NSE page, not a
  statutory commencement; earlier applicability is not asserted. Historical cost
  schedules belong to the Time Machine.
- No cost arithmetic, no capital-gains tax and no broker tariff. A calculator must
  consume `priceable_on` market selections and supply `contractual_costs_on` terms.
- Session regimes and breaks may share an identifier; identifiers are unique within
  each list, not across lists.
- The daily trading calendar (which dates trade) remains `sanjaya.secmaster.calendar`.
