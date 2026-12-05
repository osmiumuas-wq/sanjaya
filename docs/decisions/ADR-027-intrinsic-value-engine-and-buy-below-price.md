# ADR-027 E12, the Intrinsic Value and Moat Engine, sets the buy-below price

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

A margin of safety that lives in an analyst's judgement cannot be audited, compared across companies or tested against outcomes. The purchase price must follow from a stated value and a stated discount.

## Decision

The Intrinsic Value and Moat Engine computes a conservative value, and the buy-below price is conservative value multiplied by one minus the margin of safety.

## Consequences

Every purchase is traceable to a valuation with visible inputs and a date, and a changed assumption changes the buy-below price rather than an opinion. The engine inherits every valuation judgement (ADR-046, ADR-053) and must be evaluated like any other model (ADR-061); an unresolved or unreproducible valuation means no purchase, not a discretionary override.
