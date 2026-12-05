# ADR-008 A deterministic Risk Kernel, separate from all AI

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Language models are probabilistic and can be steered by any text they read. A risk limit that depends on model output cannot be audited, and a prompt injection that reached the position logic would be a direct path to a bad order.

## Decision

Risk is enforced by a deterministic kernel with no model in it, and every order passes through it and the veto window before the execution service.

## Consequences

Some checks are deliberately duplicated in the kernel and the surrounding services. Kernel changes are the most expensive kind of change in the system, and formal means are required for them (ADR-034). No language model, agent or tool may place, modify or cancel an order (ADR-013).
