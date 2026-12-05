----------------------- MODULE OrderStateMachineModel ------------------------
\* The model TLC checks. The specification is generic; this module fixes one small
\* trading session: two decisions compete for the same position cap, a third competes
\* for cash, and both companies can carry a standing order. Values are rupees,
\* scaled down until the state space is exhaustively checkable in seconds.
EXTENDS Naturals, FiniteSets

VARIABLES cash, position, session, killed, status, delivered, standing, frozen

SymbolsSet == {"S1", "S2"}
DecisionsSet == {"d1", "d2", "d3"}

symbolFn == [d \in DecisionsSet |-> IF d = "d3" THEN "S2" ELSE "S1"]
valueFn == [d \in DecisionsSet |-> 20]

INSTANCE OrderStateMachine WITH
    cash <- cash,
    position <- position,
    session <- session,
    killed <- killed,
    status <- status,
    delivered <- delivered,
    standing <- standing,
    frozen <- frozen,
    Symbols <- SymbolsSet,
    Decisions <- DecisionsSet,
    symbol <- symbolFn,
    value <- valueFn,
    Capital <- 40,
    CapValue <- 30,
    MaxStanding <- 5,
    StandingValue <- 5

=============================================================================
