# ADR-063 Tasks pass to agents only on benchmark reliability

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Handing a task to an agent because it once succeeded is how an unreliability becomes a dependency. Autonomy should be granted in the same way as capital: on a measured record.

## Decision

A task passes from the owner to agents only on benchmark reliability on the capability ladder, and never across an invariant.

## Consequences

Each candidate task needs a benchmark that represents the real distribution of work, and a regression returns the task to the owner. Anything that touches a constitutional invariant stays human regardless of its score, so some reliable automation is deliberately refused.
