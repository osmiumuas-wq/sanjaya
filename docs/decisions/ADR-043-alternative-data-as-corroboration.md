# ADR-043 Alternative data corroborates or questions a thesis; it never trades alone

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Satellite images, complaint counts and similar sources are coarse, lagged and easily over-read. A system that trades on a single alternative signal is trading on noise dressed as insight.

## Decision

Alternative data is admitted only as corroboration or challenge to a thesis and never as the sole trigger for an order.

## Consequences

The thesis card must record where alternative data supported or contradicted a case, and a sole-signal strategy cannot be built. Licensing costs must be justified by their contribution to analysis, and every such dataset still carries its licence type (ADR-049).
