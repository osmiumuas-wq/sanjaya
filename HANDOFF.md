# HANDOFF: where the work stands

Working now: nobody
Last updated: 4 December 2026, 19:44, by claude (T0.1 finished)

## Current task

T0.2 Development environment (not started).

## Done

- Shared workflow set up: `AGENTS.md` (rules), `HANDOFF.md` (this file), `TASKS.md` (task list), `RESUME_PROMPT.md` (prompts to paste), `.gitignore`.
- The plan: `MASTER_PLAN.md`, version 7.0. Summaries: `SANJAYA_BRIEFING_SHORT.md` and `SANJAYA_BRIEFING.md`.
- Git repository on branch `main`; the commit identity is set for this repository only (the owner's astracad identity).
- T0.1 Repository skeleton: `pyproject.toml` (uv; Python 3.12 pinned in `.python-version`; ruff, pyright and pytest settings); 28 packages under `src/sanjaya/` from plan 19.2 and 19.11, plus 5 ingest connectors, each with a docstring saying what it is for; top-level folders with READMEs; test families under `tests/`; a decision-record template in `docs/decisions/`; `.env.example` with no secrets and no setting for broker login secrets; `.gitattributes` (LF line endings for every agent); `README.md`.

## In progress

Nothing.

## Next step

Run `uv sync` to create `.venv` with Python 3.12 and the dev tools (this downloads Python 3.12 and packages from PyPI, so it needs the owner's OK), then start T0.2: `docker-compose.yml` with Postgres 17 and pgvector, Redis, MinIO and Dagster (plan 19.1, 19.6).

## Waiting on the owner

- O1: choose the licensed price-history source.
- O2: choose the brokers, and set up DDPI and a static IP.
- O3: draft the mandate.
- OK for downloads: `uv sync` (Python 3.12 and dev tools from PyPI), and Docker images for T0.2.

## Problems

- Python 3.12 is not installed yet (this machine has 3.13 and 3.14). The checks so far ran on Python 3.14 with the globally installed ruff 0.17.4, pyright 1.1.414 and pytest 9.1.1; `uv sync` will put 3.12 in `.venv`.

## How to run the tests

- After `uv sync`: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run pytest`.
- Before it: `ruff check .`, `ruff format --check .`, `pyright`, `python -m pytest`.
- Last result: ruff and pyright clean; 51 tests passed.
