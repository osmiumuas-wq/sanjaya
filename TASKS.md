# TASKS: one shared list for every agent

Work top to bottom. Tick a box only when the task's tests pass and it is committed. Plan references are to `MASTER_PLAN.md`. If time is short, follow the minimum viable SANJAYA (plan 21.3).

## Owner tasks (only you can do these)

- [ ] O1 Choose the licensed price-history source (plan 9.2, 9.8).
- [ ] O2 Choose the brokers; set up DDPI and a static IP (plan 16.6, 16.7).
- [ ] O3 Draft your mandate (plan 4.1).
- [x] O4 Set your Git name and email: done for this repository only, using the same identity as the astracad project.

## Phase 0: Foundation (weeks 1 to 3; plan 21 and 21.1)

Exit gate: at least 99.5% reconciliation with a second source, and point-in-time tests pass.

- [x] T0.1 Repository skeleton: `pyproject.toml` (uv, Python 3.12), `src/sanjaya/` packages, `tests/`, `config/`, `docs/decisions/`, ruff, pyright and pytest settings, `.env.example` (plan 19.2, 19.11).
- [ ] T0.2 Development environment: WSL2 and Docker; `docker-compose.yml` with Postgres 17 and pgvector, Redis, MinIO and Dagster (plan 19.1, 19.6).
- [ ] T0.3 Continuous integration: GitHub Actions running ruff, pyright and pytest (plan 19.1, 19.7).
- [ ] T0.4 Secrets handling: settings loader, `.env` ignored by git, no secrets in logs (plan 19.9).
- [ ] T0.5 Pin the first upstream projects under `third_party/` with review notes: pykiteconnect, docling, Arelle, Qlib (plan 3.2, 19.11).
- [ ] T0.6 Decision records ADR-001 to ADR-068 as files in `docs/decisions/` (plan Appendix B).
- [ ] T0.7 First TLA+ specification of the order state machine (plan 26.5, invention 19).
- [ ] T0.8 Security master, trading calendar and corporate actions (engine E1; plan 21.1, week 2).
- [ ] T0.9 Session calendar and cost tables covering every change in plan 6.7, each with its source link (plan 6.4, 6.7).
- [ ] T0.10 Load end-of-day price history from the source chosen in O1 (plan 9.2).
- [ ] T0.11 Time Machine `as_of` API (plan 8.3).
- [ ] T0.12 Data-quality dashboard and `sanjaya-doctor` v0 (plan 13.2).
- [ ] T0.13 First golden day recorded; first Streamlit pages (plan 21.1, week 3).
- [ ] T0.14 Exit-gate check: reconciliation with a second source of at least 99.5%; point-in-time tests pass.

## Phase 1 start (week 4; plan 21.1)

- [ ] T1.1 Filings pipeline v0.
- [ ] T1.2 XBRL results parser v0 for the Nifty 500.
- [ ] T1.3 The first annual reports parsed.
- [ ] T1.4 The first point-in-time fundamentals and the Coffee Can screen.
- [ ] T1.5 Plugin skeleton with `sanjaya-stock360` v0.

Later phases: add the next phase's tasks from plan Chapter 21 when this list is nearly done.
