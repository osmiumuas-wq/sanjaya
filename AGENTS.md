# AGENTS.md: rules for every AI that works on SANJAYA

Two AI assistants build this project: **Claude** (Claude Code) and **ChatGPT** (Codex, or ordinary ChatGPT chat). They take turns on **one** shared task list. The work is never split into "Claude's part" and "ChatGPT's part": whoever is working continues exactly where the last one stopped, and either may be cut off at any moment by a usage limit. The owner decides who works next.

The plan is `MASTER_PLAN.md` (version 9.0, 4 December 2026, amended through ADR-069, ADR-070 and ADR-071). Its short summary is `SANJAYA_BRIEFING_SHORT.md`. The plan is closed: it changes only through decision records in `docs/decisions/`.

## At the start of every session

1. Read `HANDOFF.md`, then `TASKS.md`.
2. Run `git status` and `git log --oneline -10`. Uncommitted changes are the previous agent's unfinished work: read the "In progress" note in `HANDOFF.md` and carry it on. Never discard it or start the task again.
3. If `HANDOFF.md` says another agent is working now, stop and ask the owner before you change anything, so that two agents never edit at once.
4. Set the "Working now" line in `HANDOFF.md` to your name, the date and the time.
5. Continue from "Next step". Do not redo finished work, rename things the other agent built, or change the plan.

## While working

- One task at a time, from `TASKS.md`, in order, unless the owner says otherwise.
- Small steps. Each step ends with code that runs and tests that pass.
- After every finished step, update `HANDOFF.md` and commit (below). Never leave more than about 30 minutes of work uncommitted.
- Follow the plan chapter named in `TASKS.md`. If the plan and the code disagree, stop and ask the owner, then record the decision in `docs/decisions/`.
- If a task needs the owner (an account, a licence, a choice, a signature), mark it in `HANDOFF.md` under "Waiting on the owner" and move to the next task that does not.

## Before you stop

Update `HANDOFF.md` so the other agent can start at once:

- "Working now: nobody".
- What you finished in this session.
- "In progress": the exact state (which file, which function, what is half-written, what fails).
- "Next step": one concrete action the next agent can begin immediately.
- Problems, and questions for the owner.
- The commands that run the tests.

Then commit everything: `git add -A`, then `git commit -m "<agent>: <task id> <what changed>"`, where `<agent>` is `claude` or `chatgpt`. Start the message with `WIP` if the step is unfinished.

An agent that cannot touch the files (ordinary ChatGPT chat) gives the owner the complete contents of every changed file, each under its path, followed by the complete updated `HANDOFF.md`. The owner saves them, or asks Claude to apply, test and commit them.

## Hard rules: never break these

- No language model, agent, skill or MCP tool ever gets a tool that can place, modify or cancel an order. Orders flow only from the decision engine, through the Risk Kernel and the veto window, to the execution service (plan 8.6, 16).
- Never automate the broker login, two-factor authentication or TOTP, and never store the owner's password or authenticator secret.
- Secrets live only in `.env` (ignored by git) or the operating system's keychain. Never print, log or commit them, and never paste them into any chat, including to the other agent.
- No real orders. Shadow (A0) and paper (A1) only, until the owner signs a promotion (plan 8.6).
- No code paths for leverage, margin, futures, options, short selling, intraday or swing trading (plan 1.8).
- Licensed or official data only. No scraping of exchange websites against their terms, and never bypass a CAPTCHA.
- Licences (plan 3.2): MIT, Apache-2.0 and BSD code may be used with its notices kept; OpenAlgo (AGPL-3.0) runs only as a separate, unmodified service; AI-Trader supplies ideas only, never code; OpenBB and Arelle run as separate services until their licences are confirmed.
- Point-in-time data only, and every backtest and model trial is registered (plan 4.4, laws 1 and 4).
- No investment advice and no share recommendations in code, comments, documents or output.

## Conventions

- Python 3.12, managed with `uv`; `ruff`, `pyright` and `pytest`; repository layout as in plan 19.2 and 19.11.
- Commit messages start with `claude:` or `chatgpt:`.
- Decision records: `docs/decisions/ADR-NNN-short-title.md`.
- British spelling in documents.
