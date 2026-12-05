# ADR-065 Performance reporting follows the GIPS methods

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

A family portfolio's return can be reported in ways that flatter it: ignoring cash-flow timing, ignoring costs, ignoring tax or choosing the favourable window.

## Decision

Report time-weighted returns for SANJAYA and money-weighted returns for the owner, after costs and taxes, in nominal and real terms, reproducible from the ledger.

## Consequences

Every cash flow needs a date and a source, and the ledger must carry enough to recompute each figure. This is compliance with a method, not GIPS verification, and any published comparison must state its window, its scope and what it excludes (ADR-018).
