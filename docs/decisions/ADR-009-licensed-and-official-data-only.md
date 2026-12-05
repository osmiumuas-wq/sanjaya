# ADR-009 Licensed and official data only

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Scraping exchange websites and portals breaches their terms and leaves the provenance of every downstream number open to challenge. Decisions that must be defended need sources that are lawful to use and reproducible.

## Decision

Use licensed or official data only, and never scrape exchange websites or defeat a CAPTCHA.

## Consequences

Some fields are simply unavailable until a licence is bought, and the source choice becomes an owner decision (O1). Coverage gaps are accepted rather than closed by scraping. ADR-041 extends the rule to triangulation and people data, and ADR-049 carries the licence through to how a dataset may be used.
