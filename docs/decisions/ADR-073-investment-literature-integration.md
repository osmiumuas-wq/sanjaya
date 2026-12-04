# ADR-073 Investment literature integration

## Status

Accepted for planning on 5 December 2026 under the owner's explicit request to research Buffett and other investors' books and integrate relevant ideas. Version 11.0 adds Chapter 34 and a literature register. The capability count remains 93.

## Context

Chapter 25 names useful books, and existing capabilities already express many familiar investing ideas. A longer list alone would not explain source quality, conflicting assumptions, implementation or validation. This review maps 33 books and five primary Berkshire writings, with exact access depth recorded. Two entries are discovery-only. Most books were available through publisher/author descriptions, contents or excerpts; no complete-book or exhaustive-library reading is claimed.

## Decision

Add `docs/research/investment-literature.md` and contracts L01–L18 in Chapter 34. Distinguish author/editor attribution, source-supported claims and SANJAYA's engineering synthesis. Require versioned literature claims, rights checks, assumptions, source locators, counterexamples and experiment linkage. Admit detailed numerical methods only with directly inspected lawful method evidence or a separately documented derivation, plus independent calculations and the existing evaluation gates.

Deepen owner earnings, reinvestment, valuation bases, per-share accounting, competitive analysis, thesis revision, source independence, scenario separation, expectations, judgement, cohorts, leakage, baselines, benchmark costs and autonomous outcome verification. Resolve method disagreements by explicit assumptions and tests. Discovery-only books remain reading leads. Full-text storage and model use require appropriate rights; no book corpus is imported by this revision.

## Consequences

Builders receive traceable acceptance cases and staged tasks without creating duplicate capabilities. More methods can correctly abstain when evidence is missing. Literature prestige and fixture success supply no empirical performance claim. Existing point-in-time, licensing, no-order-tool, manual-authentication, A0/A1 and signed promotion requirements remain binding. This change implements the literature integration in the plan; the contracts and production capabilities still require implementation and validation.
