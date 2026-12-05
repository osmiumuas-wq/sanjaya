# ADR-058 The depository's record is the source of truth for holdings

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

A broker's statement is a claim, not proof of ownership; the actual record lives in the depository under the owner's identifier. Failures to reconcile cash, securities and orders are how small discrepancies become unexplained losses.

## Decision

The depository's record is authoritative. Reconcile three ways after every settlement day, never pledge holdings, and keep as little idle cash at the broker as the rules allow.

## Consequences

Reconciliation runs on a schedule tied to settlement, and a mismatch halts new orders until it is explained. The owner must arrange depository access before reconciliation can run against real holdings, and the rule against pledges removes an easy source of margin — which the constitution forbids anyway (ADR-021).
