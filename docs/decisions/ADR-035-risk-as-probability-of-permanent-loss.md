# ADR-035 Risk is the probability of permanent loss of capital

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Volatility measures how prices move, not how money is lost. A holding that falls and recovers was never a loss, while a business that decays slowly can destroy capital with a flat price. The owner's mandate sets a portfolio budget for loss, so the measure must match it.

## Decision

Risk is measured as the probability of permanent loss of capital, inside a portfolio loss budget set in the mandate.

## Consequences

Limits are expressed as loss budgets rather than variance, which is harder to estimate and must be biased towards caution. A capital-market model is still needed to turn scenarios into a probability, and ADR-039 governs any later attempt to widen the budget.
