# ADR-028 A pre-committed panic protocol for dry powder

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

The moment when dry powder is most useful is the moment when deploying it feels worst. Brakes that force selling at the bottom would convert a drawdown into a permanent loss.

## Decision

Dry powder is deployed by a protocol written before the drawdown, and brakes may lower autonomy but never force a sale.

## Consequences

The protocol must be written while calm, signed, and specific about triggers and amounts; a protocol invented during a fall is not one. The reserve can be exhausted by the protocol, and the owner's liquidity needs are protected separately by the life ledger (ADR-067) rather than by keeping the reserve idle.
