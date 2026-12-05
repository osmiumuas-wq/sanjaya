# HANDOFF: where the work stands

Working now: nobody
Last updated: 5 December 2026, by chatgpt (T0.4 settings and secret-log protection finished)

## Current task

P1–P6 plan upgrades and T0.1–T0.4 implementation completed. T0.3 hosted execution awaits a GitHub remote (O5). T0.5 Dependency admission is next.

## Done

- Shared workflow set up: `AGENTS.md` (rules), `HANDOFF.md` (this file), `TASKS.md` (task list), `RESUME_PROMPT.md` (prompts to paste), `.gitignore`.
- The plan: `MASTER_PLAN.md`, version 12.0 with Chapters 30–35 and accepted ADR-069 through ADR-074. Summaries: `SANJAYA_BRIEFING_SHORT.md` and `SANJAYA_BRIEFING.md`.
- Git repository on branch `main`; the commit identity is set for this repository only (the owner's astracad identity).
- T0.1 Repository skeleton: `pyproject.toml` (uv; Python 3.12 pinned in `.python-version`; ruff, pyright and pytest settings); 28 packages under `src/sanjaya/` from plan 19.2 and 19.11, plus 5 ingest connectors, each with a docstring saying what it is for; top-level folders with READMEs; test families under `tests/`; a decision-record template in `docs/decisions/`; `.env.example` with no secrets and no setting for broker login secrets; `.gitattributes` (LF line endings for every agent); `README.md`.

- P1 researched upstream documentation and primary studies across filings, evaluation, storage and replay. Added eight amendment sections with acceptance fixtures, revised TASKS.md, synced briefing notices and added the amendment to MASTER_PLAN.html. Builder review corrected uncertain timestamps and unrecoverable source-loss behaviour.

- P2 added sixteen frontier capabilities (58–73), primary-source references, typed artifacts, acceptance cases and staged delivery. Builder review corrected dependency timing, stale-generation guards, paired cohorts and empty alternative sets. Synced the HTML edition, briefings, task queue and plan references.

- P3 added autonomous operational capabilities 74–85, obligation transitions, effect-intent and restore reconciliation, service authority, resource budgets and a registered 30-day observation campaign. Reviewed Dagster, LangGraph, Temporal, Restate, PostgreSQL, OPA, Cedar, Prometheus and SRE methods. Builder review fixed retry/terminal transitions, ambiguous dispatch, restore epochs and completion floors. Synced tasks, briefings and HTML.

- P4 added capabilities 86–93 covering issuer accounting, consolidation, per-share values, reference classes, competing outcomes, independent labels and simulation validation. Added proving/issuer-accounting-fixture.sql and executed three synthetic counterexamples. Builder review corrected finite-cohort bounds, secret seed commitments and dependence-preserving negative controls. Synced tasks, briefings and HTML.

- P5 researched 33 books and five primary Berkshire writings. Added docs/research/investment-literature.md with author/editor attribution, source links and reading depth, Chapter 34 contracts L01–L18, ADR-073 and integration tasks. Synced MASTER_PLAN.html, curriculum links, both briefings and version references. The capability count stays 93. The contracts strengthen existing owner-economics, valuation, judgement, evaluation and autonomous-operation designs.

- P6 researched five methodological papers and four upstream project references. Added docs/research/evaluation-methods.md, Chapter 35 Q01–Q06, ADR-074 and integration tasks. Added proving/evaluation-counterexamples.sql with eleven synthetic arithmetic/policy checks and a reproducible command in proving/README.md. Synced plan HTML, summaries, version references and scoring/seasonal guidance. The 93-capability inventory stays unchanged.

- T0.2: established uv/Python 3.12 with uv.lock, added atomic SHA-256 raw storage and corruption checks, configured PostgreSQL 17/pgvector, Valkey and Dagster webserver/daemon with named volumes and health checks. Added a synthetic Dagster job, PostgreSQL manifest tables and scripts/check_stack.py. All four services are running healthy. Dagster is at http://localhost:3000; PostgreSQL binds only to loopback. No Valkey host port. A generated local database credential lives only in ignored .env.
- T0.2 fresh read-only review found Windows sharing-violation cleanup and new-root durability defects. Both were reproduced with failing tests and fixed. ObjectStore now requires an existing durable private root. Full suite: 67 passing on Windows/Python 3.12.14; object-store suite: 15 passing in Linux/Python 3.12.16. Lint, format, Pyright and Compose validation pass. Ordinary restart, full container replacement and final-image verification retained probe t02_20261205_a, raw checksum/manifest, Valkey marker and Dagster successful run history.

- T0.3: added .github/workflows/ci.yml for pushes, pull requests and manual runs on Ubuntu 24.04 and Windows Server 2025. SHA-pinned actions, checksum-verified uv 0.12.17, read-only token and locked dependency installation. Pyright now includes scripts. Fixed the Windows sharing-error test fixture to type-check on Linux.
- T0.3 validation: actionlint passed; locked sync, Ruff, formatting, Pyright and all 67 tests passed on Windows and a clean Linux source copy (both Python 3.12.14). A deliberate dependency-drift fixture was rejected without rewriting its lock. Fresh read-only review reported no findings. Linux validation required libatomic1 in its disposable slim container for Pyright's downloaded Node runtime; application images and running services were untouched.

- T0.4: core/settings.py explicitly loads a selected dotenv file and recognised environment overrides into frozen settings with SecretStr credentials. No implicit discovery, interpolation or environment mutation. Malformed/duplicate/unknown file keys, invalid ports and broker login-secret settings are rejected with value-free exceptions.
- T0.4: core/logging.py protects application-owned JSON output, including registered credential strings/standard encodings, numeric identifiers, URL user-info, nested sensitive keys, exception chains and stack text. Formatting/sink failures never fall back to dumping raw arguments. scripts/check_stack.py now uses these boundaries and the configured PostgreSQL port.
- T0.4 review found a numeric-field credential leak, reproduced with failing integer/float tests and fixed. Final checks passed on Windows and a clean Linux container: Ruff, formatting (80 files), Pyright and 95 tests on each (Python 3.12.14). No package versions changed; already locked Pydantic/python-dotenv became direct dependencies. Built the updated development image, recreated only the two Dagster containers and verified all four services healthy. Existing t02_20261205_a persistence probe passes on the updated image; volumes retained.

## In progress

Nothing half-written. Production integrations and the later foundation tasks remain unimplemented. The local development stack is running and contains synthetic probe data only.

## Next step

Begin T0.5: read plan 3.2, 19.11 and 30.2 plus third_party/README.md, inventory the current uv.lock and prepare exact-release admission records for pykiteconnect, docling, Arelle and Qlib. Record licences/transitive dependencies, external calls, tests and rollback before integrating code. Respect separate-service restrictions and do not load real credentials. The local stack runs the T0.4 image; preserve existing volumes.

## Waiting on the owner

- O1: choose the licensed price-history source.
- O2: choose the brokers, and set up DDPI and a static IP.
- O3: draft the mandate.
- O5: identify/configure the intended GitHub repository and push the committed workflow, then verify both hosted CI jobs. No remote exists yet; hosted execution and branch protection remain unverified.

## Problems

- T0.4 is an application-owned output boundary, not a process-wide secret sandbox. Independent Dagster/third-party handlers, direct prints, unknown free-text secrets, deliberate transformations and traceback-local capture are not covered. Future adapters require output tests before receiving credentials. Failed log sinks drop events; operational sink monitoring, keychain/vault adapters and wider infrastructure controls remain future work. Actual .env secret quality was not audited. Review details and rulings are in docs/superpowers/plans/2026-12-05-secrets-handling.md.

- Python 3.12 is now established: host 3.12.14, pinned container 3.12.16. Earlier P1–P6 verification used Python 3.14 as recorded below. Use uv and the lockfile for current checks.
- Windows physical power-loss durability and full RPO/RTO are not proven by T0.2. Full transitive licence admission remains T0.5, including LGPL-family database adapters installed unmodified for development. Do not treat local installation as approval to distribute a bundled application.
- Deferred minor from review: the .env prerequisite paragraph in docs/development.md follows the initial command block; setup is documented, but ordering can be improved.

## How to run the tests

Current: `uv sync --locked`, `uv run --no-sync ruff check .`, `uv run --no-sync ruff format --check .`, `uv run --no-sync pyright`, `uv run --no-sync pytest`. Runtime: `docker compose config --quiet`, `docker compose up -d --wait --wait-timeout 180`, then `docker compose exec -T dagster-webserver python scripts/check_stack.py verify t02_20261205_a`. Full seed/restart procedure and service controls are in docs/development.md. Do not print expanded Compose configuration or .env.

Historical research-phase evidence follows:

- After `uv sync`: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run pytest`.
- Before it: `ruff check .`, `ruff format --check .`, `pyright`, `python -m pytest`.
- This session verified `ruff check .`, `ruff format --check .`, `pyright` and `python -m pytest`: clean, 51 tests passed on Python 3.14.7. Document structure, local links, HTML amendment presence and `git diff --check` also passed.
- Chapter 30 acceptance fixtures are planned requirements and still need implementation. Exact dependency pins and a full primary-source market/regulatory audit remain T0.5 and T0.9 work.

P2 verification also checked all sixteen capability IDs, their task entries, local document links and HTML amendment synchronisation. Existing tests passed on Python 3.14.7. The frontier capabilities are planned and await implementation and benchmark evidence.

P3 verification checked twelve capability IDs, task entries, local links, HTML synchronisation and the corrected control contracts. Ruff and Pyright passed, and 51 existing tests passed on Python 3.14.7. New autonomy requirements await implementation and operational evidence. The 30-day campaign is an initial engineering target, cumulative with longer existing gates.

P4 verification on 5 December 2026 passed Ruff, formatting, Pyright and 51 existing tests on Python 3.14.7. Eight capability IDs and task entries, local links and HTML corrections were checked. The three SQL examples matched independent constants and rejected all three intentionally faulty calculations. Full capabilities and empirical performance remain unimplemented/unverified.

To rerun the SQL design evidence from the repository root, use Python's sqlite3 module to execute proving/issuer-accounting-fixture.sql and check each row: reference_value equals expected within 1e-9, and faulty_value differs by more than 1e-9. The fixture contains synthetic data only.

P5 verification on 5 December 2026 passed Ruff, formatting (64 files), Pyright and all 51 existing tests on Python 3.14.7. Structural checks verified 38 source records (33 books plus five primary writings), all 18 contract/task mappings, six Chapter 34 sections, 31 local links and six illustrative arithmetic cases. HTML amendment/navigation/history and git diff --check passed. These checks validate documentation consistency and the unchanged skeleton, not the planned literature capabilities.

P5 reading boundary: evidence ranges from selected primary passages to publisher/author overviews; B09 and B16 are discovery-only. No complete-book reading, exhaustive investor-library review or book corpus ingestion is claimed. Full method texts or separately documented derivations, independent reference implementations and empirical trials remain required. Three research agents supplied read-only findings; the requested second review pass hit their usage limit and did not complete. The parent performed the final local consistency review, corrected capability references and checked Berkshire PDF pagination. Further independent method review belongs to implementation admission.

P6 verification on 5 December 2026 passed Ruff, formatting, Pyright and all 51 existing tests on Python 3.14.7. The documented SQLite command passed all eleven reference cases and rejected all eleven intentionally faulty results. Checks verified six contract/task links, nine method/project records, seven Chapter 35 sections, 44 local document links, HTML synchronisation and git diff --check. Two read-only reviewers identified and the parent corrected practical-effect confidence bounds, full-vector Holm checks, durable readout charges, empty/unbounded/point-set semantics and lower-tail scoring.

P6 scope: examples verify design arithmetic and reporting rules, not production statistical procedures or predictive performance. Exact-release dependency admission, method assumptions for dependent/delayed outcomes, power analysis and empirical trials remain open. No dependency was installed. The research register records that scoringutils declares MIT while importing GPL-licensed scoringRules; code integration is pending a separate exact-release licence decision.
