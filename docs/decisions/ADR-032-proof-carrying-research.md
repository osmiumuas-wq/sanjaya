# ADR-032 Proof-carrying research

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

A language model can produce a plausible figure with a citation that does not support it, and nothing in a prose report reveals the difference. A number that reaches a decision must carry the means to check it.

## Decision

No number reaches a decision without a proof that an independent verifier re-executes.

## Consequences

Research outputs must be machine-checkable, which is more work than writing a paragraph and constrains which claims can be made at all. The verifier must genuinely be independent of the producer, and a proof that cannot be re-executed means the number is unavailable rather than merely uncertain.
