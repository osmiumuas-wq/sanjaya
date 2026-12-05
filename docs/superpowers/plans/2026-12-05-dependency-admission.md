# T0.5 Dependency admission implementation plan

Implements TASKS.md T0.5 and MASTER_PLAN.md 3.2, 13.6, 19.11 and 30.2. Execute inline in the authorised shared checkout with one final read-only review. No plan amendment.

Goal: exact, reproducible candidate pins and honest admission decisions for pykiteconnect, Docling, Arelle and Qlib, plus a licence-metadata inventory of the current application lock. No upstream installation into the application, broker operations, model downloads, market-data downloads or strategy trials.

Approach: retain package pins, fetched artifact digests, upstream commit identities, verbatim licence/notice files and review notes under third_party/. Resolve Python 3.12 Linux candidate closures with uv, without executing source builds. Preserve failed resolution evidence as a blocker; never substitute a partial closure. Keep model weights, taxonomy bundles, datasets and unreviewed plugins unadmitted. Arelle retains its separate-service boundary regardless of the top-level licence finding. Record all runtime fixtures not run and what later task must supply them. Source inspection does not constitute runtime admission.

Alternatives considered: adding all candidates to the main lock would expose unnecessary broker/ML capabilities before fixtures and licences are reviewed; vendoring entire repositories would introduce excluded paths and large unrelated datasets. Exact package review records keep those boundaries explicit without importing upstream code.

## Steps

- [x] Collect exact PyPI release metadata, verify downloaded package/source hashes, preserve licences/notices and inspect network/configuration entry points.
- [x] Attempt isolated Linux/Python 3.12 transitive locks with --no-build and wheel-only resolution; inventory exact declared licence metadata and flag non-permissive/unknown results. Inventory existing uv.lock separately.
- [x] Write per-project purpose, boundary, credentials, external calls, fixtures, blockers, upgrade owner and rollback. Pin auxiliary artifacts only when reviewed; otherwise deny them explicitly.
- [x] Add an offline evidence verifier and negative fixtures for digest tampering, missing notices, stale main lock and unsafe admission states. It must never import or install candidates.
- [x] Run checks, obtain fresh review, update HANDOFF/TASKS and commit. Record review-only/blocked outcomes without claiming runtime integration.

Verification: uv sync --locked; uv run --no-sync ruff check .; uv run --no-sync ruff format --check .; uv run --no-sync pyright; uv run --no-sync pytest. Candidate resolution logs are metadata-only evidence; runtime fixture status is separate.

## Progress

Base 54f88cc. Application environment and running services must remain unchanged. Official PyPI metadata and upstream Git tag refs determine candidates; package versions are distinct from source commit provenance and no bit-for-bit source/wheel equivalence is assumed.

Candidate evidence was found complete on disk but the step could not pass its own gate:
`pytest` could not import `scripts.check_dependencies` and Ruff reported I001 in the same test module.
Both were configuration defects rather than evidence defects. The repository root is now on the pytest
`pythonpath` and restored to Ruff's first-party roots.

- Fresh review found two fail-closed gaps in the verifier; each was reproduced by a failing test before the
  fix. Wheel licence/notice files could be deleted together with their catalogue entry because
  `wheel_evidence_files` was declared but never checked. Runtime-lock admission compared raw lock names, so a
  differently written candidate name (for example `Docling_Slim`) slipped past the forbidden-package guard.
  The release metadata must now also name the pinned package. The pre-existing positive control (a synthetic
  lock naming an ordinary package) still passes, so the new rejections are not fixture artefacts.
- Windows Python 3.12.14: Ruff, formatting (83 files), Pyright, 108 tests and the verifier pass.
- Linux Python 3.12: the verifier and the 13 evidence tests pass against a read-only source mount. The full
  suite was not rerun on Linux in this session; hosted CI still waits on O5.
- No candidate was installed, imported or resolved again, no package version changed, no service, image or
  volume was touched, and Arelle keeps its separate-unmodified-service boundary.

- Final: Ruling: the verifier proves coherence, coverage, lock freshness and continued non-admission of the
  records. It is not a signature, legal opinion or security audit, and REVIEW.md prose is reviewed by people
  rather than parsed. Licence compatibility stays an owner decision.
- Final: Ruling: Qlib remains blocked on `gym` having no usable wheel under the wheel-only policy. No partial
  closure is accepted, and admission of any candidate to runtime remains a later, separately reviewed gate.