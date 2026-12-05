# T0.11 Time Machine core plan

Implements TASKS.md T0.11 and MASTER_PLAN.md 8.3 and 30.3. No database, service,
dependency or storage: the deliverable is the bitemporal selection contract and its
fixtures.

Goal: make it impossible to read a fact before it was public, and impossible to
pretend SANJAYA had accepted a fact before its snapshot existed. Public and observed
history are separate modes with explicit metadata, and a correction appends rather
than rewriting the past.

## Steps

- [x] Read plan 8.3 and 30.3; write the 30.3 fixture as failing tests before the
      implementation.
- [x] Model source versions, immutable snapshot manifests, snapshots and query results
      as frozen Pydantic records.
- [x] Implement public selection by dissemination time and observed selection by the
      latest committed snapshot at the cut-off.
- [x] Refuse naive timestamps, receipt before dissemination, unpinned content,
      non-sequential snapshots, duplicate acceptance, fact-changing revisions and
      revision cycles.
- [x] Quarantine independent equal-time heads instead of choosing one.
- [x] Add the transitive-supersession case, where the visible revision outlives an
      unaccepted middle version.

Verification: `uv run --no-sync pytest tests/unit/test_time_machine.py`; full
`pytest`; `ruff check`; `ruff format --check`; `pyright`; `git diff --check`.

## Progress

Windows Python 3.12.14, 5 December 2026.

- RED: the first run failed at collection because `sanjaya.time_machine` did not
  exist. The next run had 16 passes and two failing test expectations: `model_copy`
  does not revalidate, and the cycle fixture did not actually form a cycle. Both were
  test defects and were corrected before trusting the suite.
- The first implementation marked only direct parents as superseded. That left an
  older ancestor visible when the middle revision had never been accepted, producing a
  false conflict. The new test reproduced it; the fix walks the full registered
  ancestor chain and hides every visible ancestor of a visible revision.
- Nineteen tests pass; Ruff, formatting and Pyright are clean on the new files.

## Rulings

- Public mode ignores local acceptance by design. That is the difference between
  "what the market could have known" and "what this system did know"; the result
  records which one was asked for.
- A snapshot pins source-object digests but does not read the objects. Content
  verification remains the object store's job; the Time Machine records identity, not
  bytes.
- An ambiguous dissemination time is excluded from public history. It may still appear
  in observed history because local acceptance is a separate fact; the query metadata
  and the version quality make that distinction visible.
- The core is in-memory and unindexed. A database-backed query layer, retention and
  replay service come later; building them now would add infrastructure without a
  fixture that proves the semantics.
- Valid time is stored but not used for selection. A future feature may ask "what was
  the Q2 value as of November"; the current API answers "which source version was
  visible", which is the prerequisite.

## Limits

- No derived-value dependency closure, parser, decision log, HTTP API or persistence.
- No second-source reconciliation; T0.14 owns the 99.5% gate.
- No market data or real filings; every fixture is synthetic.