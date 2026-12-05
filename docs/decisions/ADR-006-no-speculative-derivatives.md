# ADR-006 No speculative derivatives

## Status

Superseded by ADR-021, which excludes hedging as well; the prohibition stands and the hedging allowance does not. Kept in the log so the history of the decision is preserved.

## Context

The plan cites SEBI's loss data on retail derivatives trading, the higher securities transaction tax from April 2026 and the tail risk carried by leveraged positions. An opt-in hedging allowance from Phase 6 was considered as a compromise.

## Decision

No speculative derivatives are permitted. The original text also allowed hedges from Phase 6 on an opt-in basis; that allowance no longer stands.

## Consequences

Only the prohibition remains in force. Positions are unhedged by design, so losses are the full loss on the holding, and a future proposal to hedge must arrive as an amendment under ADR-021 rather than as a reuse of this record.
