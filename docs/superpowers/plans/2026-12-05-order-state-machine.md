# T0.7 Order state machine specification plan

Implements TASKS.md T0.7 and MASTER_PLAN.md 26.5 (invention 19), with ADR-034. A
specification and a model check: no runtime code, no dependency, no service.

Goal: a formal model of the path from a decision to an order that TLC checks
exhaustively, whose invariants include the two the plan names (no order without a
delivered notice, no position above its cap), and whose invariants are shown to fail
when the guard that enforces them is removed.

Approach: TLA+ for the model and TLC for the check, in `formal/`, with the
specification generic and one small instantiated model. The script removes the guards
behind one property at a time, requires TLC to report the matching invariant, and refuses a guard that no
longer matches the specification exactly once; that last rule is what stops a renamed
action from turning the control into a no-op. The tools jar is pinned by SHA-256 and
size, fetched but not committed, and CI runs the same command.

Alternatives considered: P would need its compiler and generated C for the same
assurance over a twelve-action state machine, and its checker is less established on
Windows; a hand proof is unreviewable and not machine-checked; property-based tests
would test a Python implementation that does not exist yet, and ADR-034 says both
implementations must be written from the specification, so the specification had to
come first; a larger model (three companies, four decisions) did not finish in two
minutes, and a model nobody runs is worthless, so the model is two companies and
three decisions.

## Steps

- [x] Read plan 26.5, 16.2, 16.5, 16.8 and 16.9, and ADR-034; choose TLA+ and TLC and record the version.
- [x] Write the generic specification with its states, actions and safety invariants, and one instantiated model with its TLC configuration.
- [x] Model-check it, and correct the specification where TLC found it wrong rather than weakening the check.
- [x] Add the mutation control: the guards behind one property removed per mutant, the matching invariant required, and the script failing closed when a guard no longer matches exactly once.
- [x] Pin the tools, run the checker, record the numbers, update HANDOFF and TASKS, and commit.

Verification: `uv run --no-sync python scripts/check_formal.py`;
`uv run --no-sync ruff check .`; `uv run --no-sync ruff format --check .`;
`uv run --no-sync pyright`; `uv run --no-sync pytest`; `git diff --check`.

## Progress

Base 6abfbdc (T0.6).

- TLA+ tools v1.7.4 (TLC 2.19), SHA-256 936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88,
  2,274,532 bytes, run on Eclipse Temurin 21.0.12.1. The jar stays out of git and out
  of `uv.lock`; `formal/tools.lock.json` is the pin, and `scripts/check_formal.py`
  verifies the digest and size before every run.

- The specification has eight state variables and twelve actions: login and logout,
  announce, deliver, elapse the veto window, veto, execute, execute now, place, fill
  and review a standing order, and the kill switch. Six invariants are checked. Both
  execution paths call one `CanExecute` predicate, so the owner's execute-now path
  skips the wait but not a single pre-trade check.

- Baseline: 182,684 distinct states at depth 38, about four seconds, no error. The
  checker explores every reachable state, so the result is exhaustive for this model,
  not a sample.

- Four mutants, each caught by the invariant that should catch it:
  `delivery-not-required` by `NoOrderWithoutNotice`, `execute-ignores-cap` by
  `NoPositionAboveCap`, `execute-ignores-cash` by `NoLeverage`, and
  `kill-keeps-standing-book` by `NoExecutableAfterKill`.

- The first model was wrong in a way worth recording: with capital 30 and tranches of
  20, cash ran out before the cap could be exceeded, so the cap mutant passed. Capital
  is now 40, which makes each guard independently load-bearing. The mutation control
  found this; a clean baseline alone would not have.

- TLC found two specification mistakes in the draft. First, a resting standing order
  can sit above the cap once an unrelated fill lands, so the draft invariant was false;
  the cap is now enforced where it matters, at fill time, and the open design question
  (should the book be trimmed when a fill consumes its room?) is recorded in
  `formal/README.md` rather than answered by invention. Second, the standing-order size
  rule was stated as an invariant when every order in the model has the same size,
  which makes it constant-true; it is now a configuration precondition, and the README
  says a per-company tranche must make it a real invariant.

- Windows Python 3.12.14: Ruff, formatting (157 files), Pyright (0 errors), 115 tests
  and the five checker results pass.

- The CI `formal` job uses the runner's Java and downloads the same pinned release. It
  has not run on a hosted runner because no remote exists (O5); it runs the exact
  command verified locally.

- No source module, dependency, service, image or volume changed; `third_party/` is
  untouched, so no catalogue digest moved.

- Final: Ruling: the specification is a model of the design, not a proof of the
  system. It does not show the Python order path, the broker's behaviour or the Risk
  Kernel's arithmetic correct; ADR-034's two implementations and run-time checks remain
  required and unimplemented.
- Final: Ruling: `NoShortPosition` has no mutant because no action subtracts from a
  position, and the standing-order size rule is a configuration precondition because
  every order has the same size. Both gaps are stated in `formal/README.md` rather than
  hidden behind a green check.
