# ADR-072 Issuer economics and independent validation

## Status

Accepted for planning on 5 December 2026 under the owner's request to continue research and improve the plan. Version 10.0 adds Chapter 33 and capabilities 86–93.

## Context

Three research workstreams examined issuer accounting, inference from limited histories and independent testing. The current design validates individual facts and SANJAYA's paper ledger. Further contracts are needed for issuer statement bridges, consolidation attribution, per-share denominators, reference classes, competing outcomes and independent grading.

Chapter 33 cites primary accounting standards, documentation and research. Sources supply method evidence, with current issuer-specific applicability checked before implementation. The scikit-survival guide is a methodological reference subject to a separate licence decision before code reuse.

## Decision

Add eight capabilities in existing modules, with input contracts, counterexamples and a dependency queue. Include a small executable synthetic SQL fixture for three numerical failure cases. Require independent labels before empirical admission and intended-use validation before simulated frequencies can support probability claims.

The scope is a plan revision and executable design evidence. The new capabilities require implementation and empirical validation under the existing A0/A1, permission and promotion rules.

## Consequences

The plan gains explicit issuer-economic checks and stronger protection against shared model-and-grader errors. Accounting applicability, missing outcomes and sparse cohorts can produce unresolved results. This exposes evidence gaps and increases early test work. Performance and superiority claims require measured results.
