# ADR-017 Dated session calendar and cost tables, with execution aware of the auctions

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Market structure changed several times in 2026: sessions, closing auctions, charges and settlement rules. A cost model or calendar compiled into the code silently produces wrong backtests after the next change.

## Decision

The session calendar and the cost tables are dated code, each row carrying its effective date and source, and the execution service is aware of the auctions.

## Consequences

Every dated row needs a primary source and a review date, which becomes T0.9. Backtests must select the version in force on the simulated date, and a missing effective date is a defect rather than a default.
