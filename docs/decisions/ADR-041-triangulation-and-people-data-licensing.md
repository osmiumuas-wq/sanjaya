# ADR-041 Triangulation and people data come only from licensed or official feeds

## Status

Accepted in MASTER_PLAN.md Appendix B (Chapter 23). Supersedes nothing; extends ADR-009.

## Context

Director networks, related-party links and customer relationships are the most tempting data to gather by scraping portals. Those portals set terms, and a gathered network cannot be defended or reproduced later.

## Decision

Triangulation and people data come only from licensed or official feeds, never from scraping portals.

## Consequences

Some links are simply unavailable until a licence is bought, and coverage gaps are recorded rather than filled. Every relationship edge carries its source and licence (ADR-049), which the policy checker can enforce, and the cost of a licence must be justified by its place in the research rather than by volume.
