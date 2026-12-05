# ADR-007 Claude Opus 5.5 as the default language-model route

## Status

Accepted in MASTER_PLAN.md Appendix B (Chapters 12.9, 26.7).

## Context

Language-model quality bears directly on research and analysis, yet bulk work makes cost a real constraint. Deciding a route informally tends to accumulate model choices that were never evaluated, and a single provider is a single point of failure.

## Decision

Claude Opus 5.5 is the default route on every path, the Batch API serves bulk work, and a route change requires evaluations and the owner's decision.

## Consequences

Per-call cost is higher than a cheap route would be, and bulk work waits for batch latency. ADR-062 later requires every call to pass through one interface backed by at least two hosted providers and an open-weight model, so 'default' names a route rather than a single vendor.
