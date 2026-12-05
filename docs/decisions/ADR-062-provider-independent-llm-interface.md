# ADR-062 One language-model interface, at least two providers and an open-weight model

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

A system whose behaviour depends on one company's terms, pricing and lifetime inherits that company's decisions as its own. Withdrawals of a model have already disrupted dependent software.

## Decision

Every language-model call goes through one interface backed by at least two hosted providers and an open-weight model the owner controls, with a quarterly fallback day.

## Consequences

Each provider needs an adapter, an evaluation of behavioural differences and a cost record, and the open-weight model needs somewhere to run. The quarterly drill is the only thing that proves the fallback works, so a skipped drill is a scheduled failure rather than an oversight.
