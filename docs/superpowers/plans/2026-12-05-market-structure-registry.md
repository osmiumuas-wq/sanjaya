# T0.9 Market-structure registry plan (partial)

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
component is unverified. Thirteen tests were written first.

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
- [ ] Read a primary source for every row, set its URL, observation date and status,
      fill a timetable only from that source, and tick TASKS.md T0.9.

Verification: `uv run --no-sync pytest`; `uv run --no-sync ruff check .`;
`uv run --no-sync ruff format --check .`; `uv run --no-sync pyright`;
`git diff --check`.

## Progress

Windows Python 3.12.14, 5 December 2026. Base commit `3ddf822` (T0.8).

- 13 new tests; full suite 159 passing in about seven seconds. Ruff clean, formatting
  169 files, Pyright 0 errors.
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

## Rulings and limits

- T0.9 stays unticked. Nine breaks, nine costs and five regimes exist, but no row has
  a primary source or an observation date; every row is `unresolved` or `scheduled`.
  The registry's value today is that the gap is explicit and cannot be priced.
- The cost effective date (5 December 2026) is the date of the belief, not a verified
  change date. The plan's figures are approximations and the notes say which ones are
  uncertain, including the SEBI fee.
- No timetable is filled. The block windows are the only times the plan states; the
  other regimes record the change and leave `windows` empty.
- No cost arithmetic, no capital-gains tax and no broker tariff. A calculator must
  consume only `priceable_on` selections.
- Session regimes and breaks may share an identifier; identifiers are unique within
  each list, not across lists.
- The daily trading calendar (which dates trade) remains `sanjaya.secmaster.calendar`.
