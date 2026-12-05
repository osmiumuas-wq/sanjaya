# ADR-003 Dagster for orchestration

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Pipelines are date-partitioned, must be backfilled over long histories, and must be able to show which snapshot produced a given value. A cron script plus a database table would need lineage, retries and partitions rebuilt by hand.

## Decision

Use Dagster for orchestration.

## Consequences

Assets and partitions define the pipeline, and backfills are explicit and recorded. The stack already runs a Dagster webserver and daemon with named volumes, so replacing the orchestrator would invalidate the image, the configuration and the recorded run history.
