# ADR-060 The constitution is compiled into an analysable policy

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

A constitution written in prose and checked by hand produces a gap between what the owner approved and what the kernel enforces, and that gap widens with every amendment.

## Decision

Compile the constitution into an analysable policy, prove its key properties, and replay every amendment against the ledger before the owner signs it.

## Consequences

A policy compiler and a replay harness become maintained components, and an amendment can be refused by the replay rather than by argument. The compiled artefact is a build output under supply-chain integrity (ADR-048), and a property that cannot be proved must be listed as a known gap rather than assumed.
