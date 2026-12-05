# ADR-048 Supply-chain integrity for every dependency and release

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

The build chain is part of the attack surface: a compromised dependency, a rebuilt artefact or an unsigned release reaches the same code that decides orders. Trust in a package name is not evidence about its contents.

## Decision

Require hash-pinned dependencies, SLSA provenance, signed releases with software bills of materials, reproducible builds of the kernel and execution service, and Scorecard gates.

## Consequences

T0.5's exact-release admission is the first application of this rule, and it already blocks one candidate. Releases become slower and need a remote with attestation before they can be called signed (O5), and reproducibility must be demonstrated by rebuilding, not asserted in a document.
