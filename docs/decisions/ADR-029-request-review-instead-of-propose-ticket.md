# ADR-029 request_review replaces propose_ticket

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

An assistant interface that can propose a ticket has created a path from generated text to an order, however many approvals sit behind it. The temptation to add one more field, then one more approval, is how such a path grows.

## Decision

A language model may call `request_review` to ask the engine to examine a company. It may not propose an order, and the earlier `propose_ticket` tool is removed.

## Consequences

All orders originate in the deterministic engine, which makes the provenance of an order a single question. Some convenience is lost: an analyst with a good idea must express it as a review request and let the engine decide, and every new tool must be checked against the rule that no language model reaches an order.
