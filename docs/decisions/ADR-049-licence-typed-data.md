# ADR-049 Licence-typed data

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Buying a feed does not grant every use: a licence may forbid redistribution, derived datasets or model training. A licence recorded in a document nobody reads is not a control.

## Decision

Every dataset carries its licence as a type, and the policy checker refuses any flow that the licence does not allow.

## Consequences

Datasets gain a licence field that must be filled before use, and some joins and exports will be refused. The checker fails closed, and the mapping from licence text to permitted flows is a legal judgement that a human reviewer must own rather than a parser.
