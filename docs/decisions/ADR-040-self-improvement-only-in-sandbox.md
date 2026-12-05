# ADR-040 Evolutionary and self-improving research runs only in the sandbox

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Search can find improvements faster than a person can review them, and a system that can modify the code which controls its own limits is a system that can escape them.

## Decision

Self-improving and evolutionary research runs only in the sandbox and never on the kernel, the execution service, the constitution or its own evaluators.

## Consequences

A promising mutation must be proposed, reviewed and merged like any other change, so improvement is slower than search. The sandbox must be genuinely isolated from the runtime, and evaluating the search itself is kept outside the search so that it cannot grade its own work.
