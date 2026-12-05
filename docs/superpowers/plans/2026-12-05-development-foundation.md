# T0.2 Development Foundation Implementation Plan

> For agentic workers: use the executing-plans workflow, one shared-checkout editor. This implements T0.2; it does not amend the master plan.

**Goal:** A reproducible Python 3.12 environment, a local persistent service stack and verified atomic content-addressed raw storage.

**Architecture:** The object store lives in `sanjaya.core`, publishes complete SHA-256-addressed files with atomic no-overwrite hard links and verifies reads. Compose runs PostgreSQL 17/pgvector, Valkey and Dagster with named persistent volumes, health checks and loopback-only ports. PostgreSQL stores the raw-object manifest after publication; an unreferenced object is safe, a manifest pointing at missing/corrupt content is not.

**Tech stack:** uv/Python 3.12, standard-library filesystem code, Docker Compose on WSL2, PostgreSQL 17, Valkey, Dagster. Exact packages are locked by uv; image digests are recorded after pull. Development only, A0/A1.

**Spec:** `TASKS.md` T0.2; `MASTER_PLAN.md` 19.1, 19.6, 30.2 and 30.6; ADR-069.

## Steps

- [x] Establish `uv sync` and verify baseline on Python 3.12; commit lockfile with working storage step.
- [x] Write `tests/unit/test_object_store.py`: fixed digest/readback, chunking, duplicate/concurrent publication, interrupted input, link failure, invalid identifiers, missing/corrupt data and existing corruption. Observe RED; implement `src/sanjaya/core/object_store.py`; run lint, types and tests.
- [x] Add `docker-compose.yml`, `Dockerfile`, `.dockerignore`, `config/dagster.yaml`, `config/workspace.yaml`, PostgreSQL initial schema and a synthetic Dagster smoke job. Supply only local database credentials from ignored `.env`, without printing values.
- [x] Validate Compose, bring up health-checked services, publish synthetic content and a manifest, materialise a Dagster job, persist a Valkey marker, restart and verify all markers/objects/history remain.
- [x] Document exact commands, licences/source references, limitations and dependency admission boundaries. Obtain fresh read-only review, fix important findings, update handoff and commit. Mark T0.2 done only after runtime checks pass.

## Review focus

Check Windows versus Linux publication durability, concurrent same-digest writers, stale temporary files, no-overwrite corruption handling, secret exposure in build/log/config output, loopback bindings, persistent mounts, Dagster run history and shared paths. Process-crash atomic visibility is separate from physical power-loss durability; Windows directory fsync is unavailable through this implementation. Do not claim full disaster recovery or licence admission for the entire dependency tree.

## Progress

- Baseline 280dc90. `uv sync` created Python 3.12.14 `.venv` and uv.lock. Docker startup currently unresolved; continue independent storage work.

- Object store and smoke job: missing-module RED then implementation GREEN. 65 tests initially passed; two review regressions were then observed RED and fixed, bringing the suite to 67 passing on Python 3.12.14.
- Runtime: four healthy services, seed t02_20261205_a succeeded; ordinary restart and container replacement both retained the manifest, raw bytes, Valkey marker and successful Dagster history. Final image revalidation passed.
- Final: fixed Windows sharing-violation cleanup and pre-existing-root durability contract; test_windows_reader_can_delay_staging_cleanup and test_store_requires_existing_root RED to GREEN; full suite 67/67.
- Final: minor (deferred): move the .env setup paragraph above the command block in docs/development.md. The required setup is documented; ordering polish remains.
- Ruling: physical Windows power-loss and complete RPO/RTO testing remain future gates; T0.2 claims process-interruption visibility and local persistence only. Cost if mistaken: an untested durability assumption could lose raw evidence during a power failure.
- Ruling: full transitive dependency admission remains T0.5; retain local installed notices and do not treat development installation as redistribution approval. Cost if mistaken: an unreviewed bundle could violate a dependency licence.

- Complete: 67 Windows tests, 15 Linux object-store tests, Ruff, formatting, Pyright and Compose configuration pass. Final image and all four services healthy; probe survives restart and replacement. T0.2 complete; T0.3 next.
