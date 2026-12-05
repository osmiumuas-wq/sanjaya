# ADR-021 Swing, intraday, short-horizon events, derivatives and hedging are excluded

## Status

Accepted in MASTER_PLAN.md Appendix B. Supersedes ADR-012 and the hedging part of ADR-006.

## Context

SEBI's loss data on short-horizon retail trading, Indian transaction costs and Article 9's prohibition on leverage, derivatives and shorts all point the same way. The earlier plan allowed swing and intraday trading behind the strictest gates.

## Decision

Swing trading, intraday trading, short-horizon event trades, derivatives and hedging are excluded from the system. They return only by constitutional amendment.

## Consequences

No code path for any of them may exist, which AGENTS.md enforces as a hard rule. Positions are unhedged, so a fall in a holding is taken in full, and a future proposal for hedges or short-horizon trading must replace this record rather than work around it.
