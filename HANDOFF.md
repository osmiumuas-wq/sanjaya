# HANDOFF: where the work stands

Working now: nobody
Last updated: 5 December 2026, by chatgpt (P6 evaluation research finished)

## Current task

P1–P6 owner-requested plan upgrades completed. T0.2 Development environment is next.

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

## In progress

Nothing.

## Next step

Run `uv sync` to establish Python 3.12, then implement T0.2 using PostgreSQL 17 with pgvector, Valkey, Dagster and local content-addressed raw storage. Read Chapters 30–35 and ADR-069 through ADR-074 first. Literature checks L01–L18 attach to their existing implementation prerequisites; they are not a separate parallel build. Q01–Q06 similarly attach to existing evaluation prerequisites. The latest owner instruction was to continue research after briefly requesting building; this session completed P6 without starting T0.2. Downloads were authorised by the owner's request to install what is needed. Test restart persistence and atomic object publication.

## Waiting on the owner

- O1: choose the licensed price-history source.
- O2: choose the brokers, and set up DDPI and a static IP.
- O3: draft the mandate.

## Problems

- Python 3.12 is not installed yet (this machine has 3.13 and 3.14). The checks so far ran on Python 3.14 with the globally installed ruff 0.17.4, pyright 1.1.414 and pytest 9.1.1; `uv sync` will put 3.12 in `.venv`.

## How to run the tests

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
