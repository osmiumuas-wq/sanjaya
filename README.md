# SANJAYA

An autonomous, Buffett-style investing system for Indian equities (NSE and BSE), built for its owner's own account. It is not investment advice, and it is not affiliated with Warren Buffett or Berkshire Hathaway.

- **The plan:** `MASTER_PLAN.md` (version 9.0, amended through ADR-069, ADR-070 and ADR-071); short summary in `SANJAYA_BRIEFING_SHORT.md`.
- **How the AIs work on it:** `AGENTS.md` (rules), `HANDOFF.md` (where work stopped), `TASKS.md` (the task list), `RESUME_PROMPT.md` (prompts to paste).

## Checks

With uv (Python 3.12, from `.python-version`):

```
uv sync
uv run ruff check .
uv run pyright
uv run pytest
```

Before `uv sync` has been run, the globally installed tools work too: `ruff check .`, `pyright` and `python -m pytest`.

## Layout

`src/sanjaya/` holds the packages of MASTER_PLAN.md 19.2 and 19.11, one per component, each saying in its docstring what it is for. Top-level folders (`config/`, `constitution/`, `skills/` and the rest) each have a README naming their purpose and plan section.
