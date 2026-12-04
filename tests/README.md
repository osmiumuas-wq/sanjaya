# Tests

Test families from MASTER_PLAN.md 19.2 and 19.7:

- `unit/`: fast tests of single functions and modules.
- `data_quality/`: data contracts and reconciliation with a second source.
- `time_travel/`: point-in-time tests; nothing may see data from after its `as_of` date.
- `backtest_regression/`: golden-day replays whose results must not change silently.
- `execution_simulation/`: the order state machine and the broker adapters, on paper only.
- `llm_evals/`: evaluations of prompts and agents.

Run everything with `uv run pytest`, or `python -m pytest` if the uv environment is not set up yet.
