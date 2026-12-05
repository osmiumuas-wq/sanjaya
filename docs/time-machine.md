# Time Machine core (T0.11)

`src/sanjaya/time_machine.py` is the bitemporal source core: it records when a fact
became public and when SANJAYA accepted it, and it refuses to blur the two. It is an
in-memory library, not the database, the parser or the HTTP API.

## Two read modes

- `public`: a fact is visible when its conservative dissemination time is at or before
  the cut-off. Local acceptance is irrelevant, so this mode can show a filing that
  SANJAYA has not ingested yet.
- `observed`: a fact is visible only when it was accepted into a committed snapshot
  whose commit time is at or before the cut-off. The latest such snapshot is returned.

Both modes return `AsOfResult(mode, at, snapshot_id, local_snapshot_id, facts,
quarantined)`. `snapshot_id` is the observed snapshot; `local_snapshot_id` is the
latest committed snapshot at the cut-off in either mode, so a decision can record the
public cut-off and the local state together. A public result never pretends to have a
selected snapshot.

## The fixture

| Event | Public time | Local acceptance |
| --- | --- | --- |
| Original filing (1240) | 10:00 | 10:12, snapshot 1 |
| Corrected filing (1228) | 11:00 | 11:20, snapshot 2 |

- At 10:05 public history has 1240; observed history is empty.
- At 11:05 public history has 1228; observed history still has 1240 from snapshot 1.
- At 11:20 both have 1228.
- Replaying the observed 11:05 query after snapshot 2 is committed returns the same
  snapshot 1 result; acceptance appends, it does not rewrite the past.

The tests also cover equal-time revisions, independent equal-time conflict (both facts
are quarantined), out-of-order arrival and backfill, ambiguous dissemination times,
conservative bounds, a three-step supersession chain, and a visible revision whose
middle version was never accepted.

## Records

- `SourceVersion` carries `fact_id`, value, valid period, `known_at`, `received_at`,
  quality, revision relationship, provenance and content digest. Timestamps must be
  timezone-aware; receipt cannot precede dissemination.
- `SnapshotManifest` pins parser, taxonomy, schema, configuration, universe, calendar,
  cost schedule, transformations and source-object digests.
- `Snapshot` carries a sequence, commit time, manifest and accepted versions. The
  accepted digests must equal the manifest pins; content received or known after the
  commit is refused.
- `TimeMachine` registers versions, commits snapshots in sequence and answers `as_of`.
  A source version is accepted at most once; `acceptance(source_id)` returns the
  commit that accepted it, and `registered(source_id)` inspects pending or accepted
  registrations. EOD receipt acceptance and `ObjectStore`-verified snapshot replay
  sit above this core in `src/sanjaya/ingest/exchange/acceptance.py`.

## Guards

- An ambiguous dissemination time is ineligible in public history until evidence gives
  a timestamp or a conservative upper bound. Receipt time never substitutes for it.
- A replacement hides every older ancestor that is visible, even when a middle version
  was not accepted in this mode. Invisible versions hide nothing.
- Equal-time versions need an explicit `revision_of`; independent heads are returned as
  `quarantined` facts, not silently chosen.
- Revision cycles and revisions that change `fact_id` are refused.
- Snapshot sequence is contiguous and commit time is non-decreasing.

## Limits

- In-memory only: no PostgreSQL, object store, migration, HTTP endpoint or CLI. The
  content digest is supplied by the caller; this layer does not read or verify the
  bytes, so it does not prove that a digest matches a stored object.
- No parser. A failed parse never becomes a `SourceVersion`, so it is absent from both
  modes; the parser and its failure record belong to the ingestion task.
- Valid time is recorded but not used to choose a version. The `fact_id` identifies the
  fact; event-time and valid-time queries belong to the feature and knowledge-graph
  layers.
- Derived values do not carry a dependency closure here. That requirement from plan
  30.3 needs the feature/calculation layer; this core stores source facts only.
- No decision writer, no query audit persistence and no snapshot retention policy.
- No database, backup or restore measurement; T0.14 owns the RPO/RTO check.

## Tests

```
uv run --no-sync pytest tests/unit/test_time_machine.py
```

Nineteen tests: the 30.3 fixture at three cut-offs, replay, query metadata, public
without acceptance, equal-time revision and conflict, ambiguous and bounded times,
timezone and receipt refusals, manifest digest sensitivity, snapshot pinning and
sequence, duplicate acceptance, supersession chains, backfill, fact mismatch and cycles.