# Formal specification of the order state machine

This directory holds the first formal model of the path from a decision to an order,
which `MASTER_PLAN.md` 26.5 (invention 19) requires: the specification lives beside
the code, every change to the state machine re-runs the checker, and a disagreement
between the model and the code halts trading and pages the owner. ADR-034 wants two
independent implementations written from this specification before A2; neither exists
yet.

The model is checked, not executed. No code here can place an order, and nothing here
is used by the runtime.

## Files

| File | What it is |
| --- | --- |
| `OrderStateMachine.tla` | The generic specification: states, transitions and safety invariants. |
| `OrderStateMachineModel.tla` | One small session, instantiating the specification for TLC. |
| `OrderStateMachine.cfg` | The invariants TLC must check. |
| `tools.lock.json` | The pinned TLA+ tools release: URL, size and SHA-256. |

## What is modelled

A decision starts `new`. The engine announces it, a notice reaches at least one
channel, and only then may the veto window elapse (status `cleared`). The owner may
veto at any point up to execution, and a veto is final. Execution requires a cleared
decision, a valid session, no kill switch, enough cash and room under the position's
cap at the moment of sending, not merely when the decision was taken. The owner may
also press execute now on a delivered notice: that skips the wait, not a check, because
both paths call the same pre-trade predicate.

Standing GTT orders are placed in a session, rest at the broker and can fill without
one; a fill freezes further purchases in that company until the owner reviews it. The
kill switch cancels the standing book and every pending decision, so nothing can
execute afterwards.

## What is deliberately not modelled yet

- Real time: the length of the veto window, the daily login deadline and market hours
  are configuration, not state. The model checks ordering, not duration.
- The cap is an absolute rupee value supplied by configuration. The percentage of
  capital that computes it belongs to the Risk Kernel's inputs, not to this model.
- Partial fills, broker rejections, expiring sessions and dropped websockets.
- Tranches (a decision is one fill here), price bands, circuit limits, ASM/GSM and
  trade-for-trade segments, duplicate detection and idempotency keys.
- Settlement and taxes; cash and positions are instantaneous.
- Liveness and fairness: the model asks what can happen, never what eventually does.
- The owner's delay option is not modelled; only veto and execute now are actions.
- The session guard on placing a standing order has no invariant and no mutant: a
  standing order legitimately outlives the session that placed it, so catching a
  regression needs a history of when it was placed. The guard is kept for fidelity; the
  second model should record the placement and check it.
- The second, independent implementation required before A2.

Each omission is a place where the model is weaker than the code must be. They are
listed here so that a clean check is not mistaken for a complete proof.

## Properties

| Invariant | Plain meaning | Enforced by | Mutant that breaks it |
| --- | --- | --- | --- |
| `NoOrderWithoutNotice` | No order fills unless a notice reached a channel. | `Deliver`, `Elapse` and `Execute` all require the delivery. | `delivery-not-required` |
| `NoPositionAboveCap` | No position is worth more than its cap. | The cap is re-checked in `Execute`, so two decisions cannot combine past it. | `execute-ignores-cap` |
| `NoLeverage` | Cash never goes negative. | `Execute` and `FillStanding` require enough cash. | `execute-ignores-cash` |
| `NoShortPosition` | No position goes below zero. | Nothing subtracts from a position; the invariant guards the later model. | none yet |
| `NoExecutableAfterKill` | After the kill switch, nothing can execute. | `Kill` clears the standing book and cancels pending decisions. | `kill-keeps-standing-book` |
| `TypeOK` | The state variables stay in their declared domains. | Every action. | - |

## The check

```text
$ uv run --no-sync python scripts/check_formal.py
PASS the specification checks clean
PASS delivery-not-required is rejected by NoOrderWithoutNotice
PASS execute-ignores-cap is rejected by NoPositionAboveCap
PASS execute-ignores-cash is rejected by NoLeverage
PASS kill-keeps-standing-book is rejected by NoExecutableAfterKill
```

The clean run explores every reachable state of the model (182,684 distinct states,
depth 38) in about four seconds. Each mutant removes the guards behind one property;
TLC must then report the matching invariant, which is how the invariants are known to depend on the
code that enforces them rather than holding by construction. The script refuses a
guard that no longer matches the specification exactly once, so a renamed action
cannot silently switch a mutant off.

`NoShortPosition` has no mutant: no action subtracts from a position, so there is no
plausible removal that would break it. That is honest rather than complete; the second
model, with sells and settlement, will need one.

## One finding

An earlier draft of the invariant list demanded that a resting standing order always
sit inside the position cap together with the current position. TLC produced a
counterexample: place a standing order when the company holds 10, then let an
unrelated decision fill to 30. The resting order now exceeds the cap although every
guard was respected. The specification therefore enforces the cap where it matters,
when the order fills, and does not claim that the book is reserved against the cap.
Whether the book should also be trimmed when a fill consumes its room is a design
question the plan does not settle; it needs an owner decision and a record, not an
invention in a specification.

## The tool

TLC 2.19 from TLA+ tools v1.7.4, pinned in `tools.lock.json` by size and SHA-256 and
verified before every run. The jar is not committed. Fetch it once:

```powershell
New-Item -ItemType Directory -Force formal/tools | Out-Null
Invoke-WebRequest -Uri (Get-Content formal/tools.lock.json | ConvertFrom-Json).url `
  -OutFile formal/tools/tla2tools.jar
```

```bash
mkdir -p formal/tools
curl --fail --location --output formal/tools/tla2tools.jar \
  https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar
```

Java 11 or later is required; this repository was checked with Eclipse Temurin 21.
The TLA+ tools are MIT licensed; the jar is not redistributed here. The CI `formal`
job downloads the same release and runs the same script, so a push that breaks the
model fails when CI runs.

## Rules for changing the model

- Run `scripts/check_formal.py` before every commit that touches the state machine or
  this directory.
- A new invariant needs a mutant that breaks it, or a note in this file saying why no
  plausible bug would.
- Never weaken an invariant to make TLC pass. If the design and the model disagree,
  stop, ask the owner and record the decision in `docs/decisions/`.
- Keep the model small enough to check exhaustively in seconds. A larger model that
  is never run is worse than a small one that is.
