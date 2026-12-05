# ADR-010 Streamlit first, Next.js later

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

The operator interface must be usable early, while the analytical core is still changing quickly. Building a polished single-page application before the core is proven spends effort on a screen whose requirements are not yet known.

## Decision

Streamlit is the first interface; Next.js comes later, once the core is proven.

## Consequences

Early screens give up fine-grained interaction and design control. The later move to Next.js is a reviewed change over a stable API, not a rewrite of the core, and any page built in Streamlit must not become the only record of a workflow.
