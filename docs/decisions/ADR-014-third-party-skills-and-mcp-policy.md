# ADR-014 Third-party skills and MCP servers only under the policy in 13.6

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Third-party skills and MCP servers run close to money: they can read private context and, once trusted, influence decisions. Their provenance, update path and permissions are usually unexamined.

## Decision

Admit third-party skills and MCP servers only under the supply-chain and sandbox policy in plan 13.6; anything outside it is not used.

## Consequences

Some convenient integrations are refused or must be run as separate, unmodified services. Each admission costs a review and an inventory entry, and an admitted tool that later changes its permissions must be re-admitted rather than upgraded in place.
