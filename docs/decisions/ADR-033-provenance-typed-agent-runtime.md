# ADR-033 A provenance-typed agent runtime

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Filtering model inputs for suspicious text is a probabilistic defence against an adversarial problem. Untrusted text will reach an agent, so the runtime must make it incapable of changing what the agent is allowed to do.

## Decision

Adopt a provenance-typed runtime in the style of CaMeL: untrusted text can inform a result but cannot change control flow or call a privileged tool.

## Consequences

Agent capabilities become narrower and some tasks need a plan authored by trusted code before any untrusted data is read. The runtime is an unusual engineering cost, and any tool that needs a value derived from untrusted text must show how that value is confined.
