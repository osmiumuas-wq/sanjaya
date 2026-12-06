# F58 Entity Links Implementation Plan

**Goal** Preserve dated identity and relationship candidates, their evidence and their review status in an offline artifact.

**Architecture** Add typed records to `secmaster/entity_links.py`. Reuse the F68 propagation graph for publication, correction and generation replay. Downstream artifacts cite the identity artifact so corrections invalidate them. Published link sets keep candidates with overlapping dates visible while preventing conflicting confirmed issuer or canonical identity assignments.

**Spec** MASTER_PLAN.md §§31.2, 31.7 and 30.3. This is a synthetic contract step. The registered comparison on a labelled Indian entity set, integration with E1 and the People Graph, and capability admission are separate milestones.

1. Test competing same-name people, conflicting identifiers, recycled symbols, dated ownership and explicit succession. Require direct evidence and a dated review for confirmed links. Record the resolver version and the calibration reference for supplied match probabilities.
2. Test a generation-pinned read and correction with F68, including refusal of future evidence, stale correction bases and invalidation of dependent artifacts. Keep correction and historical merge/split evidence available through link records and the F68 history.
3. Run focused and full checks, record remaining admission criteria and commit the step to the shared checkout.

## Offline interface

Publish an `IdentityLinks` record through `publish_identity` on the F68 graph. Use the returned artifact ID in the derivations that consume the links. Pass a captured `GenerationSnapshot` to `read_identity` and use `candidates` with the market date. Retain the snapshot object when exact replay is needed while the active generation can still receive more registrations. A committed correction advances the generation and leaves the previous one available.

Call `correct_identity` on the graph's single writer. Supply both the current artifact digest and generation. Historical versions and correction reasons preserve resolver revisions. The `successor_of` and `demerged_from` edges record legal relationships. Typed resolver merge/split events and durable multi-writer storage are deferred to integration.

Confirmation needs a dated review citing direct evidence. Conflicting registry identifiers force review, and a probability and calibration reference preserve the resolver's claim for later evaluation. Canonical identity links point directly to the canonical record on the dates they overlap. The scorer reports false confirmed matches and missed matches separately with the applicable labelled denominators. A real comparison still needs a registered trial and an independently labelled Indian entity set.
