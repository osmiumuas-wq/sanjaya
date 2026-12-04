# HANDOFF: where the work stands

Working now: nobody
Last updated: 4 December 2026, by chatgpt (P2 frontier expansion finished)

## Current task

P1 and P2 owner-requested plan upgrades completed. T0.2 Development environment is next.

## Done

- Shared workflow set up: `AGENTS.md` (rules), `HANDOFF.md` (this file), `TASKS.md` (task list), `RESUME_PROMPT.md` (prompts to paste), `.gitignore`.
- The plan: `MASTER_PLAN.md`, version 8.0 with Chapters 30–31 and accepted ADR-069/ADR-070. Summaries: `SANJAYA_BRIEFING_SHORT.md` and `SANJAYA_BRIEFING.md`.
- Git repository on branch `main`; the commit identity is set for this repository only (the owner's astracad identity).
- T0.1 Repository skeleton: `pyproject.toml` (uv; Python 3.12 pinned in `.python-version`; ruff, pyright and pytest settings); 28 packages under `src/sanjaya/` from plan 19.2 and 19.11, plus 5 ingest connectors, each with a docstring saying what it is for; top-level folders with READMEs; test families under `tests/`; a decision-record template in `docs/decisions/`; `.env.example` with no secrets and no setting for broker login secrets; `.gitattributes` (LF line endings for every agent); `README.md`.

- P1 researched upstream documentation and primary studies across filings, evaluation, storage and replay. Added eight amendment sections with acceptance fixtures, revised TASKS.md, synced briefing notices and added the amendment to MASTER_PLAN.html. Builder review corrected uncertain timestamps and unrecoverable source-loss behaviour.

- P2 added sixteen frontier capabilities (58–73), primary-source references, typed artifacts, acceptance cases and staged delivery. Builder review corrected dependency timing, stale-generation guards, paired cohorts and empty alternative sets. Synced the HTML edition, briefings, task queue and plan references.

## In progress

Nothing.

## Next step

Run `uv sync` to establish Python 3.12, then implement T0.2 using PostgreSQL 17 with pgvector, Valkey, Dagster and local content-addressed raw storage. Read Chapters 30–31 and ADR-069/ADR-070 first. Downloads were authorised by the owner's request to install what is needed. Test restart persistence and atomic object publication.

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
