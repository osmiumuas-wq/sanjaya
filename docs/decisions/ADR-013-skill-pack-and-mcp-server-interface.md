# ADR-013 A Claude skill pack and MCP server as the human interface

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

The owner needs to ask questions, request research and inspect the ledger in ordinary language. Convenience must not create a path from generated text to an order, which is the failure mode of assistant interfaces wired to trading APIs.

## Decision

Expose a Claude skill pack and MCP server as the human interface, exposing research and review tools but no order tool for any language model.

## Consequences

Conversation reaches analysis, never execution. Tool surfaces need the same review as code (ADR-014), and every new tool must show that it cannot place, modify or cancel an order — the rule in AGENTS.md that survives every later change.
