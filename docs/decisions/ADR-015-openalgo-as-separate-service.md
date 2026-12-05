# ADR-015 OpenAlgo only as an optional, separate, unmodified adapter

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

OpenAlgo would broaden broker coverage, but it is licensed AGPL-3.0. Linking or vendoring it into SANJAYA would extend that licence to the rest of the system.

## Decision

OpenAlgo runs, if at all, as an optional separate and unmodified service, communicating over its own interface.

## Consequences

The AGPL obligation stays with that process. The adapter adds a network boundary, another thing to monitor, and a version to pin, and SANJAYA must degrade cleanly when it is absent — no core function may depend on it.
