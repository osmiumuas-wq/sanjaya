# ADR-024 Standing GTT buy-below orders for the first tranche

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Patience has to be executed somewhere, and waiting for a human to notice a price falls over. Sales, by contrast, must follow Article 11's five permitted reasons rather than a price trigger.

## Decision

Place standing good-till-triggered buy-below orders for the first tranche of each wish-list company. There are no price-triggered sells for compounders.

## Consequences

A resting buy can fill while the system is closed, so its size and price must be set inside the limits before it is placed and reconciled afterwards (ADR-058). Falling prices will sometimes buy into a deteriorating thesis, which is why the wish list itself needs review, and no equivalent automation exists for exits.
