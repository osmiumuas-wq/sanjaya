-------------------------- MODULE OrderStateMachine --------------------------
\* First formal specification of SANJAYA's order state machine (MASTER_PLAN.md
\* 26.5, invention 19; ADR-034). It is a safety specification: it checks that no
\* order is filled without a delivered notice and an elapsed veto window, that no
\* position exceeds its cap, that cash never goes negative, and that the kill
\* switch leaves nothing able to execute. Liveness, real-time windows, partial
\* fills and the second implementation are later work.
\*
\* Checked by TLC with OrderStateMachine.cfg. The invariants are not decorative:
\* scripts/check_formal.py removes the guards that enforce a property and requires
\* TLC to report a violation, so each property is known to depend on that code.
EXTENDS Integers, FiniteSets

CONSTANTS
    Symbols,          \* the companies that can be bought
    Decisions,        \* the decisions the engine may take in this session
    symbol,           \* Decisions -> Symbols
    value,            \* Decisions -> Nat, the rupee value of the tranche
    Capital,          \* rupees available
    CapValue,         \* the most one position may be worth
    MaxStanding,      \* the most a standing order may be worth
    StandingValue     \* the value of each standing order

ASSUME ValueDomain == \A d \in Decisions : value[d] \in Nat \ {0}
ASSUME StandingDomain == StandingValue \in Nat \ {0}
\* Every standing order in this model has the same size, so the 5% rule is a
\* precondition on the configuration rather than a state property. The second model,
\* with a per-company tranche, has to check it as an invariant.
ASSUME StandingCap == StandingValue <= MaxStanding

VARIABLES
    cash,             \* rupees not invested
    position,         \* Symbols -> Int; negative would be a short position
    session,          \* a valid broker session exists today
    killed,           \* the kill switch has been engaged
    status,           \* Decisions -> Statuses
    delivered,        \* Decisions -> BOOLEAN; a notice reached a channel
    standing,         \* Symbols -> BOOLEAN; a GTT order rests at the broker
    frozen            \* Symbols -> BOOLEAN; a standing fill awaits review

vars == <<cash, position, session, killed, status, delivered, standing, frozen>>

Statuses == {"new", "announced", "cleared", "filled", "vetoed", "cancelled"}

TypeOK ==
    /\ cash \in Int
    /\ position \in [Symbols -> Int]
    /\ session \in BOOLEAN
    /\ killed \in BOOLEAN
    /\ status \in [Decisions -> Statuses]
    /\ delivered \in [Decisions -> BOOLEAN]
    /\ standing \in [Symbols -> BOOLEAN]
    /\ frozen \in [Symbols -> BOOLEAN]

Init ==
    /\ cash = Capital
    /\ position = [s \in Symbols |-> 0]
    /\ session = FALSE
    /\ killed = FALSE
    /\ status = [d \in Decisions |-> "new"]
    /\ delivered = [d \in Decisions |-> FALSE]
    /\ standing = [s \in Symbols |-> FALSE]
    /\ frozen = [s \in Symbols |-> FALSE]

\* The owner's daily login (plan 16.8). No order is sent without it.
Login ==
    /\ ~session
    /\ session' = TRUE
    /\ UNCHANGED <<cash, position, killed, status, delivered, standing, frozen>>

Logout ==
    /\ session
    /\ session' = FALSE
    /\ UNCHANGED <<cash, position, killed, status, delivered, standing, frozen>>

\* The engine announces a decision. Only the engine originates orders; no agent
\* or language model has a decision to announce (AGENTS.md, ADR-013, ADR-029).
Announce(d) ==
    /\ status[d] = "new"
    /\ ~killed
    /\ status' = [status EXCEPT ![d] = "announced"]
    /\ UNCHANGED <<cash, position, session, killed, delivered, standing, frozen>>

\* A notice reaches at least one channel (dashboard, Telegram, e-mail).
Deliver(d) ==
    /\ status[d] = "announced"
    /\ ~delivered[d]
    /\ delivered' = [delivered EXCEPT ![d] = TRUE]
    /\ UNCHANGED <<cash, position, session, killed, status, standing, frozen>>

\* The veto window starts only once a notice is delivered, and elapses here.
\* Duration and market hours are configuration, not state, in this abstraction.
Elapse(d) ==
    /\ status[d] = "announced"
    /\ delivered[d]
    /\ status' = [status EXCEPT ![d] = "cleared"]
    /\ UNCHANGED <<cash, position, session, killed, delivered, standing, frozen>>

\* A veto is final for that decision.
Veto(d) ==
    /\ status[d] \in {"announced", "cleared"}
    /\ status' = [status EXCEPT ![d] = "vetoed"]
    /\ UNCHANGED <<cash, position, session, killed, delivered, standing, frozen>>

\* The pre-trade checks the Risk Kernel and the execution service share: a delivered
\* notice, a valid session, no kill switch, enough cash, and room under the position
\* cap at the moment of sending, not merely when the decision was taken. Both
\* execution paths go through it, so neither can skip a guard.
CanExecute(d) ==
    /\ delivered[d]
    /\ session
    /\ ~killed
    /\ cash >= value[d]
    /\ position[symbol[d]] + value[d] <= CapValue

\* The window has elapsed and the execution service sends.
Execute(d) ==
    /\ status[d] = "cleared"
    /\ CanExecute(d)
    /\ cash' = cash - value[d]
    /\ position' = [position EXCEPT ![symbol[d]] = @ + value[d]]
    /\ status' = [status EXCEPT ![d] = "filled"]
    /\ UNCHANGED <<session, killed, delivered, standing, frozen>>

\* The owner presses "execute now" on a delivered notice: it skips the wait, not a
\* check. Without this path the model would not notice a fast path that bypasses the
\* kernel, so it exists in the specification rather than only in the code.
ExecuteNow(d) ==
    /\ status[d] = "announced"
    /\ CanExecute(d)
    /\ cash' = cash - value[d]
    /\ position' = [position EXCEPT ![symbol[d]] = @ + value[d]]
    /\ status' = [status EXCEPT ![d] = "filled"]
    /\ UNCHANGED <<session, killed, delivered, standing, frozen>>

\* A standing GTT order rests at the broker at the buy-below price (plan 16.9). It is
\* placed in a session like any other order; it can fill without one.
PlaceStanding(s) ==
    /\ session
    /\ ~killed
    /\ ~standing[s]
    /\ ~frozen[s]
    /\ StandingValue <= MaxStanding
    /\ position[s] + StandingValue <= CapValue
    /\ standing' = [standing EXCEPT ![s] = TRUE]
    /\ UNCHANGED <<cash, position, session, killed, status, delivered, frozen>>

\* The broker fills a standing order. It can happen without a session, which is
\* the point of the book, and it freezes further purchases in that company. It does
\* not test the kill switch itself: Kill removes the book, and NoExecutableAfterKill
\* holds the design to that rather than letting the fill path hide the bug.
FillStanding(s) ==
    /\ standing[s]
    /\ cash >= StandingValue
    /\ position[s] + StandingValue <= CapValue
    /\ cash' = cash - StandingValue
    /\ position' = [position EXCEPT ![s] = @ + StandingValue]
    /\ standing' = [standing EXCEPT ![s] = FALSE]
    /\ frozen' = [frozen EXCEPT ![s] = TRUE]
    /\ UNCHANGED <<session, killed, status, delivered>>

\* A review unfreezes a company after a standing fill.
Review(s) ==
    /\ frozen[s]
    /\ frozen' = [frozen EXCEPT ![s] = FALSE]
    /\ UNCHANGED <<cash, position, session, killed, status, delivered, standing>>

\* The kill switch: no pending decision survives it and the standing book is
\* cancelled, so nothing can execute afterwards (plan 26.6, invariant).
Kill ==
    /\ ~killed
    /\ killed' = TRUE
    /\ standing' = [s \in Symbols |-> FALSE]
    /\ status' =
         [d \in Decisions |->
            IF status[d] \in {"announced", "cleared"} THEN "cancelled" ELSE status[d]]
    /\ UNCHANGED <<cash, position, session, delivered, frozen>>

Next ==
    \/ Login
    \/ Logout
    \/ \E d \in Decisions : Announce(d) \/ Deliver(d) \/ Elapse(d) \/ Veto(d) \/ Execute(d) \/ ExecuteNow(d)
    \/ \E s \in Symbols : PlaceStanding(s) \/ FillStanding(s) \/ Review(s)
    \/ Kill

Spec == Init /\ [][Next]_vars

(* ----------------------------------------------------------------------- *)
(* Safety properties                                                       *)
(* ----------------------------------------------------------------------- *)

\* No order is filled unless a notice reached at least one channel.
NoOrderWithoutNotice ==
    \A d \in Decisions : status[d] = "filled" => delivered[d]

\* No position is worth more than its cap.
NoPositionAboveCap ==
    \A s \in Symbols : position[s] <= CapValue

\* No short positions: the constitution excludes them (ADR-021).
NoShortPosition ==
    \A s \in Symbols : position[s] >= 0

\* No leverage: cash never goes negative.
NoLeverage ==
    cash >= 0

\* After the kill switch, nothing is left that could execute.
NoExecutableAfterKill ==
    killed =>
        /\ \A s \in Symbols : ~standing[s]
        /\ \A d \in Decisions : status[d] \notin {"announced", "cleared"}

=============================================================================
