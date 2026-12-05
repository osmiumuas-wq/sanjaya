# ADR-061 Every model, prompt and agent is inventoried and graded by materiality

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Models, prompts and agents accumulate faster than anyone reviews them, and a change of prompt can alter behaviour as much as a change of weights. Regulators now expect model risk management on the pattern of supervisory guidance, ISO/IEC 42001 and NIST's AI framework.

## Decision

Inventory and grade every model, prompt and agent by materiality. A material one is validated independently before use, monitored afterwards, and demoted automatically on breach.

## Consequences

The inventory becomes an operational obligation with an owner, and independent validation is a real cost that will slow adoption. Automatic demotion only works if a breach has a definition and a detector, so those must exist before the promise is credible.
