# Owner Dispositions Register (6 December 2026)

This document records the owner's formal operational, vendor, broker, autonomy, and licence dispositions under `MASTER_PLAN.md` (v12.0), `AGENTS.md`, and `TASKS.md` prerequisites `O1`–`O5` and `T0.5`.

## O1 — Primary EOD Market-Data Route

- **Selected initial primary EOD route:** Upstox Analytics Token route (`UPSTOX_ANALYTICS_TOKEN`).
- **Secret boundary:** `UPSTOX_ANALYTICS_TOKEN` must be generated manually by the owner and stored **strictly** in the local git-ignored `.env` file (`upstox_fetch.py` reads it solely from explicit settings); never paste or commit tokens.
- **Commercial comparators deferred:** NSE Data & Analytics, LSEG, and TrueData commercial API contracts remain deferred for future dual-source (`T0.14`) reconciliation and `A2` live operations.
- **Adjustment boundary:** Upstox daily adjustment status stays marked `"unknown"` until verified against an entitled sample and second independent source.

## O2 — Broker Selection & Session Boundary

- **Selected brokers:** Zerodha Kite (primary cash-equity broker) and Upstox (backup cash-equity broker).
- **Instrument boundary:** Cash-equity delivery (`CNC`) and permitted liquid/index reserve ETFs only; zero leverage, margin, futures, options, short selling, intraday, or swing paths.
- **Authentication rule:** Daily 2FA/TOTP session logins remain strictly manual by the owner. No software component, script, MCP tool, or skill may store broker passwords/TOTP secrets or automate logins (`operating_cycle.v1.json` and `ops/runbooks.v1.json` enforce `automated_broker_login_allowed: false`).
- **Pending live-pilot prerequisites:** DDPI setup and static IP allow-listing remain required prior to any future promotion beyond `A1`.

## O3 — Autonomy Ladder Mandate Tier

- **Selected autonomy tier:** Remain in **`A1` paper-only** mode (`constitution/mandate.template.json` retains `signed: false`, `owner_signature_ref: null`, `max_autonomy_level: "A1"`).
- **Execution boundary:** Shadow (`A0`) and paper (`A1`) execution only; zero real orders. Live promotions (`A2` single-company pilot or `A3` steady state) remain blocked until the owner signs the mandate and passes `A1` exit gates.

## T0.5 — Dependency Licence & Non-Admission Disposition

- **Current lockfile (`uv.lock`) disposition:** Owner approves using the locked development and local runtime dependency set (including unmodified LGPL-family database drivers such as `psycopg` / `psycopg2-binary`, MPL-2.0 `certifi`, and MIT/MPL `tqdm`) **strictly for private, personal, non-distributed research and paper operation**. Any future bundled or external distribution requires a separate clean-room licence review and migration off copyleft components where applicable.
- **External candidates (`third_party/`):** All four reviewed candidates (`pykiteconnect`, `docling`, `arelle`, `qlib`) remain **unadmitted** to `pyproject.toml` and `uv.lock`; `Arelle` remains confined to a separate unmodified service boundary when enabled.

## O5 — Source Control & Hosted Continuous Integration

- **Public repository:** `https://github.com/osmiumuas-wq/sanjaya` (`origin` tracked against `main`).
- **Hosted CI verified:** GitHub Actions run `47674472699` passed all three jobs (`Python 3.12 / ubuntu-24.04`, `Python 3.12 / windows-2025`, and `Order state machine / TLC`).
