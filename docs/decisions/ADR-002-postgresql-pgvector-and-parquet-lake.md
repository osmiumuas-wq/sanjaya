# ADR-002 PostgreSQL with pgvector, plus a Parquet and DuckDB lake

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

The system holds transactional, relational records (instruments, holdings, ledger entries) beside large analytical tables (point-in-time prices, filings, facts) and embeddings. A dedicated graph database would add an operational component, a second backup path and a second consistency boundary before any traversal need is demonstrated.

## Decision

PostgreSQL with pgvector is the system of record, a Parquet lake read through DuckDB serves bulk analytics, and relationships are modelled as ordinary Postgres tables. No separate graph database is introduced at the start.

## Consequences

There is one backup, restore and point-in-time discipline. Graph traversal will become slow at some depth, and adding a graph store then requires a new decision record rather than an improvised dependency. DuckDB and the lake must read the same immutable objects, or the two will drift.
