# ADR-019 The Buffett Constitution in code

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

A philosophy held in a prompt or a persona drifts with every model upgrade and every paraphrase. The owner's mandate needs to be the same object that the engine enforces, or the written philosophy and the running system will diverge.

## Decision

The constitution is a signed mandate plus twelve articles, enforced as kernel checks and engine rules, changeable only through the amendment process in plan 4.5.

## Consequences

Constitutional amendments become expensive, evidence-bound and visible. Some judgement that resists encoding stays with human review, and the gap between what is written and what is checkable must be stated rather than glossed. ADR-060 later compiles the constitution into an analysable policy and replays amendments against the ledger.
