# ADR-034 The two-key kernel

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

The kernel holds the limits that stand between the owner and a catastrophic order, and a single implementation of those limits has a single class of bug. Testing one implementation against its own assumptions rarely finds a misreading of the specification.

## Decision

The kernel has a formal specification, model checking, two independent implementations that must agree, and run-time checks against the specification. All four are required.

## Consequences

Kernel changes become slow and expensive, which is intended. The TLA+ specification of the order state machine is T0.7, and the two implementations must be written from the specification rather than from each other. A disagreement blocks release rather than selecting the faster answer.
