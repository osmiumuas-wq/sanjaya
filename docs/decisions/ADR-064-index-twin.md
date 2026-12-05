# ADR-064 Every rupee has an index twin

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

A discretionary system that cannot beat a cheap index fund after costs and taxes has cost the owner money and attention. Without a twin, the comparison is an argument rather than an arithmetic fact.

## Decision

Track an index twin for every rupee. From the fifth year of live operation, trailing it after all costs over a rolling five-year window steps autonomy down and sends new money to a real index fund.

## Consequences

The twin's returns must be computed on the same cash flows and dates as SANJAYA's (ADR-065), and the step-down must be enforced by code rather than promised in a letter. The five-year horizon means the mechanism cannot be tested end to end until there is a five-year record, so the arithmetic is proven on synthetic series first.
