# F59 Evidence Origins Implementation Plan

**Goal** Count material claim evidence by traced origins and evidenced independence groups while preserving every cited document.

**Spec** MASTER_PLAN.md §§31.2, 31.7. Use the source-to-derivative direction of W3C PROV-O's underlying provenance model. Store qualified edges for reproductions, syndication, quotations and shared datasets. [W3C PROV-O](https://www.w3.org/TR/prov-o/)

1. Write synthetic tests for copies, independent official records, aliases, shared datasets, unresolved and late lineage, mixed support/opposition and malformed graphs.
2. Implement an offline graph in `research/evidence_origins.py`. Resolve only information available at the observation cut-off. Credit one evidenced group from a document only when it resolves cleanly to a single origin. Preserve multifactor or unverified lineage as a review flag.
3. Verify the focused and full suites, record the boundary to real provenance ingestion and the Claims Court and commit before moving to the accounting queue.

A derivation records ancestry. Credit also requires a dated review of the complete parent set and an explicit mark that each edge preserves the claim. Opposing forecasts sharing a dataset cannot cancel a direct observation unless that contrary stance can be traced through a claim-preserving path. The report includes linked roots for audit even when the document receives no credit.

The synthetic baseline counts documents. The reference cases require one group for ten or eleven copies of a release, two groups for the independent records and zero credits for a mixed derivative without direct citations. An exact duplicate trace or citation identifier is rejected as malformed input. Alternate editions can retain their own identifiers and share a canonical origin. A later alias can add or dispute a group without changing an earlier report.

The offline comparison has no network calls or new dependencies. Real coverage, cost ceilings, independent lineage labelling and rollback criteria belong to the registered pre-admission comparison in §31.7. Until then the Claims Court can continue to use its existing evidence flow.
