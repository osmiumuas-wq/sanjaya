# SANJAYA

An autonomous, Buffett-style investing system for Indian equities (NSE and BSE), built for its owner's own account. It is not investment advice, and it is not affiliated with Warren Buffett or Berkshire Hathaway.

- **The plan:** `MASTER_PLAN.md` (version 12.0, amended by ADR-069 through ADR-074); short summary in `SANJAYA_BRIEFING_SHORT.md`.
- **How the AIs work on it:** `AGENTS.md` (rules), `HANDOFF.md` (where work stopped), `TASKS.md` (the task list), `RESUME_PROMPT.md` (prompts to paste).

Literature sources and reading depth: [investment literature register](docs/research/investment-literature.md). Chapter 34 maps them to testable build contracts.

Evaluation assumptions and upstream candidates: [method register](docs/research/evaluation-methods.md). Chapter 35 defines the contracts; [Proving Ground instructions](proving/README.md) run eleven synthetic counterexamples.

## Development stack

T0.2 supplies PostgreSQL 17/pgvector, Valkey, Dagster and verified local raw storage. See [setup and persistence checks](docs/development.md). Start with `uv sync --frozen`; local service credentials stay in ignored `.env`.

The point-in-time security master, exchange calendar and corporate-action adjustments (engine E1) are in `src/sanjaya/secmaster/`; the contract, the refusals and the limits are in [the security master note](docs/secmaster.md).

The bitemporal source core is in `src/sanjaya/time_machine.py`; public and observed history, the 30.3 fixture and the limits are in [the Time Machine note](docs/time-machine.md).

The health check and static data-quality dashboard are in `src/sanjaya/doctor.py`; the checks, exit codes and limits are in [the doctor note](docs/doctor.md).

The source-independent two-source EOD reconciliation core is in `src/sanjaya/reconciliation.py`; the denominator, CLI and limits are in [the reconciliation note](docs/reconciliation.md).

The issuer accounting bridges, owner-earnings interval and L05 checks are in `src/sanjaya/engines/accounting.py`; the equations, statuses and limits are in [the accounting note](docs/accounting.md).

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
