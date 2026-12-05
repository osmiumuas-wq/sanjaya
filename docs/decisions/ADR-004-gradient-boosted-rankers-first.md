# ADR-004 Gradient-boosted rankers as the primary model family

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Cross-sectional equity prediction is a tabular problem with modest signal-to-noise. Deep models raise training cost, latency, interpretability burden and overfitting risk, and the Proving Ground admits challengers only on measured evidence (ADR-026).

## Decision

Gradient-boosted rankers are the default family. A deep model enters as a contestant and is used only if it beats the incumbent on the registered evaluation.

## Consequences

Cheap retraining and interpretable feature attribution remain available, and a deep model that is never admitted is a legitimate outcome. The ceiling on interactions that boosting cannot represent stays lower than the literature claims, and every challenger still costs a registered trial.
