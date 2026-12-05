# T0.6 Decision-records implementation plan

Implements TASKS.md T0.6 and MASTER_PLAN.md Appendix B, with the numbered records
added by ADR-069 to ADR-074. Documentation only: no plan amendment, no code path
and no dependency change.

Goal: a complete, navigable decision log in `docs/decisions/` where every decision the
plan actually took has a record with its status, context, decision and consequences, and
where a missing, misnamed or unindexed record fails the test suite.

Approach: treat Appendix B as the register. Write one file per row, in the four-part
shape the README already specifies, restating the decision and its stated reason and
marking exactly the supersessions the plan itself records. Build the index from the
files rather than by hand, so a title and its status cannot drift apart. Add a test that
compares the plan's 74 rows with the files and the index, and that checks the four
sections are present and ordered.

Alternatives considered: a single long document would be harder to cite from the code
and impossible to link per decision; copying the table verbatim would add no context
and would leave every record looking like an index entry; generating the records from
the table automatically would produce prose nobody had considered against the
constitution. Hand-written records with a generated index keep the reasoning human and
the bookkeeping mechanical.

## Steps

- [x] Extract the plan's decision register (Appendix B, 74 rows) and confirm the T0.6 scope, the numbering and the supersession notes.
- [x] Write ADR-001 to ADR-068 as four-part records, each restating its decision, the problem it answers and what follows from it, including the cost.
- [x] Generate the README index from the record headings and status blocks so links, titles and supersessions cannot disagree.
- [x] Add a fail-closed test tying MASTER_PLAN.md Appendix B, the files and the index together, and checking each record's four sections.
- [x] Run the checks, update HANDOFF and TASKS, and commit.

Verification: `uv run --no-sync pytest`; `uv run --no-sync ruff check .`;
`uv run --no-sync ruff format --check .`; `uv run --no-sync pyright`;
`uv run --no-sync python scripts/check_dependencies.py`.

## Progress

Base e9c2f1c. The register has 74 rows: ADR-001 to ADR-067 in order, then ADR-074,
ADR-073, ADR-072, ADR-071, ADR-070, ADR-069 and ADR-068, the last six being the
amendment records and the closure rule. Appendix B's own note says each short entry
becomes a full record in Phase 0, which is this task.

- 68 records written, one per row of the register from ADR-001 to ADR-068, in the shape
  `docs/decisions/README.md` already specifies. Each names the plan as its source in the
  Status section; none claims an implementation, a benchmark or a legal finding that the
  plan does not contain.
- Four records are marked superseded, and only where Appendix B says so: ADR-006 by
  ADR-021, ADR-011 by ADR-020, ADR-012 by ADR-021, and ADR-016 by ADR-025 and ADR-026.
  Each keeps its original decision in the text, as the plan requires of a superseded
  record, and states what still stands. ADR-068 is marked accepted with the ADR-069
  exception noted, because the closure rule itself was not withdrawn.
- The index test failed first, against a README with no links at all: the file set was
  the 74 records and the expected set was empty. It passes now that the index is built
  from the record headings.

- Windows Python 3.12.14: Ruff, formatting (152 files), Pyright (0 errors), 111 tests
  and the dependency-evidence verifier pass.
- No source module, dependency, service, image or volume was touched; `third_party/` is
  unchanged, so no catalogue digest moved.

- Final: Ruling: these records state decisions and their reasoning. They are not a legal
  or compliance opinion: ADR-045's restricted list, ADR-049's licence-to-flow mapping,
  ADR-059's duress protocol and ADR-058's depository reconciliation all need professional
  review before they are relied on.
- Final: Ruling: ADR-001 to ADR-068 restate the plan's own choices. Where a record adds a
  consequence (for example that Qlib is blocked or that the five-year index test cannot
  be run before a five-year record exists), the addition is an observation about the plan
  as written, not a change to it.
