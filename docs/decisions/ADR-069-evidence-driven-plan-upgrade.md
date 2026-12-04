# ADR-069 Evidence-driven plan upgrade

## Status

Accepted for planning on 4 December 2026 under the owner's explicit request to research and upgrade the current plan. Implementation acceptance remains subject to the tests in Chapter 30. This decision supersedes ADR-068's restriction on research-led amendments for this requested review and amends the specified sections of version 7.0.

## Context

The repository has completed T0.1. Version 7 describes 57 frontier inventions, but several contracts need greater precision before implementation. Public availability differs from local knowledge, corrected filings can disagree across formats, a reused holdout leaks information across research families, and multi-year forecasts mature more slowly than the quarterly review cycle. The infrastructure choices also need maintenance and licence checks.

Three read-only research workstreams examined filings, evaluation and replay. Primary documentation, repositories and research were consulted on 4 December 2026. Exa tools were unavailable, so the review used web access. Chapter 30 records the sources and proposed engineering consequences. Repository pages are moving references, and exact package versions and image digests must be selected during T0.5. This review has established design requirements, with implementation and benchmark results still outstanding.

## Decision

Publish version 7.1 with Chapter 30 as the controlling amendment for time semantics, filing extraction, experiments, paper replay, recovery, upstream selection and evidence reporting. Earlier chapters continue to supply the broader design. Where Chapter 30 changes an earlier requirement, Chapter 30 governs.

Use local content-addressed files in Phase 0 and Valkey for streams. Require explicit observed-state replay, sealed experiment cohorts, target maturity and coverage accounting, a balanced paper ledger, fault injection and measured recovery. Connect every requirement to a task and a test. Adopt additional infrastructure only after a measured need and a reviewed dependency record.

The owner's permission covers research and this plan revision. Autonomy promotions still require the signatures and evidence specified by the constitution. The implementation is confined to A0 and A1 until that promotion process is completed.

## Consequences

T0.2 can begin with a smaller storage footprint. Additional correctness fixtures increase early implementation effort. Long-horizon model claims may remain pending for years. The task list identifies these dependencies explicitly and the roadmap dates become estimates conditional on evidence.

World leadership remains an ambition to evaluate through reproducible comparisons. Each scorecard must publish its scope, evidence window, coverage, uncertainty and failures. The maintained summaries point to this amendment, and the HTML edition includes Chapter 30.
