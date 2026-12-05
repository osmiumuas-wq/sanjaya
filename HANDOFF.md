# HANDOFF: where the work stands

Working now: nobody
Last updated: 5 December 2026, by deepseek (T0.8 security master finished)

## Current task

P1–P6 plan upgrades and T0.1–T0.8 implementation completed. T0.3 hosted execution awaits a GitHub remote (O5). T0.9, the session calendar and cost tables, is next. No candidate dependency is admitted to runtime.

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


- T0.5: pinned pykiteconnect (kiteconnect 5.2.2), Docling 2.156.0, Arelle 2.48.0 and Qlib (pyqlib 0.9.7) under `third_party/` with exact wheel and source SHA-256, upstream commits, retained licence files, selected PyPI release metadata, wheel-only Linux/Python 3.12 resolutions and review notes. Qlib's resolution failed on `gym` and stays blocked; no partial closure is presented. A separate 83-package application-lock inventory records declared licence metadata, including the MPL-2.0 and LGPL-family declarations that still need an owner disposition before any distributed release.
- T0.5: scripts/check_dependencies.py verifies the evidence offline — catalogue digests and complete file coverage, application-lock freshness and coverage, per-candidate pins, notices, closures and non-admission — without installing, resolving or importing any candidate. 13 fail-closed tests cover tampered evidence, a stale lock, escaped paths, forged admission, dropped notices, a misleading resolution record and lock-name evasion.
- T0.5 review: the inherited step could not run its own tests — `pytest` could not import `scripts/` and Ruff flagged import order in that test module. Both were configuration defects and are fixed. Fresh review then reproduced two fail-closed gaps with failing tests before fixing them: wheel licence evidence could be deleted together with its catalogue entry, and the runtime-lock guard compared raw package names, so a differently written candidate name evaded it. Release metadata must now also name the pinned package.
- T0.5 verification: Windows Python 3.12.14 — Ruff, formatting (83 files), Pyright, 108 tests and the verifier pass. Linux Python 3.12 against a read-only source mount — the verifier and the 13 evidence tests pass; the full suite was not rerun on Linux in this session. No candidate was installed or imported, no package version changed, no service, image or volume was touched, and Arelle keeps its separate-unmodified-service boundary.

- T0.6: wrote ADR-001 to ADR-068 in `docs/decisions/` from MASTER_PLAN.md Appendix B, each with status, context, decision and consequences. Exactly the supersessions the plan records are marked: ADR-006 and ADR-012 by ADR-021, ADR-011 by ADR-020, ADR-016 by ADR-025 and ADR-026. ADR-069 to ADR-074 are indexed with them, so the log holds 74 records.
- T0.6: `docs/decisions/README.md` indexes every record by number, title and status, generated from the files so titles and supersessions cannot drift from the text. `tests/unit/test_decision_log.py` fails closed when the plan's 74 rows, the files and the index disagree, or when a record loses one of its four sections; the index check failed first against the unlinked README.
- T0.6 verification: Windows Python 3.12.14 — Ruff, formatting (152 files), Pyright (0 errors), 111 tests and the dependency verifier pass. No source module, dependency, service, image or volume changed; `third_party/` is untouched, so no catalogue digest moved.

- T0.7: wrote `formal/OrderStateMachine.tla`, the generic TLA+ model of the path from a decision to an order, with its instantiated model, TLC configuration and README. It covers login, announce, notice delivery, the veto window, a final veto, two execution paths (the elapsed window and the owner's execute now, both through one pre-trade predicate), standing GTT orders placed in a session and filled without one, the freeze and the kill switch; six invariants are checked.
- T0.7: `scripts/check_formal.py` pins TLA+ tools v1.7.4 by SHA-256 and size (the jar is fetched, not committed), checks the specification clean, then removes the guard or guards behind one property per mutant and requires TLC to report the matching invariant. It refuses a guard that no longer matches the specification exactly once, so a renamed action cannot silently switch the control off. `.github/workflows/ci.yml` gained a `formal` job that downloads the same release.
- T0.7 findings: the baseline is 182,684 distinct states at depth 38 in about four seconds. TLC proved a draft invariant false (a resting standing order can sit above the cap after an unrelated fill), so the cap is enforced at fill time and the open design question is recorded rather than invented. It also showed that the first model let the cash guard shadow the cap guard; the capital was widened until each mutant failed for its own reason.
- T0.7 verification: Windows Python 3.12.14 — Ruff, formatting (157 files), Pyright (0 errors), 115 tests and five checker results pass. No source module, dependency, service, image or volume changed; `third_party/` is untouched.

- T0.8: added `src/sanjaya/secmaster/` — frozen records with an ISO 6166 Luhn ISIN check, a `SecurityMaster` that validates every record before answering and resolves symbol, name, listing and state for a date, a `TradingCalendar` that knows only declared holidays and special sessions, and corporate actions (split, bonus, dividend, rights) applied backward with an `as_of` cut-off. A merger or demerger is refused because its cost split belongs to the tax ledger.
- T0.8: validation refuses a duplicate ISIN, overlapping names, overlapping or shared symbols, a symbol outside its listing, a delisting before listing, a resumption after delisting and a symbol exchange with no lifecycle event; it reports every problem, not the first. The calendar refuses unordered sessions and undeclared holidays; `adjust_series` never looks past `as_of`.
- T0.8 verification: Windows Python 3.12.14 — Ruff, formatting (166 files), Pyright (0 errors) and 146 tests pass, 31 of them new. `docs/secmaster.md` records the data contract, refusals and limits; fixtures are synthetic only. No dependency, service, image or volume changed; `third_party/` is untouched.

## In progress

Nothing half-written. Production integrations and the later foundation tasks remain unimplemented. The local development stack is running and contains synthetic probe data only.

## Next step

Begin T0.9: the session calendar and cost tables covering every change in plan 6.7 (plan 6.4, 6.7, 30.7). Each row needs its primary source link, effective date, review date and unresolved status where applicable. Do not copy a holiday or cost figure from an unofficial page; if the primary source is not reachable, record the gap rather than a guess. Until O1 and O2 are settled, the tables stay synthetic or explicitly unverified. Keep A0/A1 only, leave the running stack and its volumes alone, and keep every `third_party/` digest unchanged. The order-state-machine specification is now `formal/`; do not change it unless the design changes, and if it does, re-run `scripts/check_formal.py` and add a mutant for any new invariant.

## Waiting on the owner

- O1: choose the licensed price-history source.
- O2: choose the brokers, and set up DDPI and a static IP.
- O3: draft the mandate.
- O5: identify/configure the intended GitHub repository and push the committed workflow, then verify both hosted CI jobs. No remote exists yet; hosted execution and branch protection remain unverified.
- O6: confirm the agent name for a third assistant. AGENTS.md names only `claude` and `chatgpt`; this session used `deepseek:` in the commit and in this file so as not to claim either identity. Amend the convention, or say which prefix the next agent should use.

## Problems

- T0.8 records carry valid time only and nothing is stored yet. Knowledge time, revisions, late arrivals, the query API and the Time Machine fixtures belong to T0.11; the 99.5% reconciliation and the exit gate belong to T0.14. No real holiday list, security universe or price exists: the fixtures are synthetic, and the dividend factor uses the caller's cum close, so an adjusted series is an approximation, not a vendor-grade total-return series. Mergers and demergers are refused rather than modelled. Hypothesis remains unadmitted pending an owner licence disposition, so property tests use a fixed seed.

- T0.7 the model is not the system. It checks ordering and the two guards the plan names, not the duration of the veto window, partial fills, rejections, price bands, ASM/GSM, duplicate detection or settlement; no run-time check yet compares the Python order path with the specification, which ADR-034 requires. The specification deliberately leaves open whether the standing book should be trimmed when a fill consumes its cap room; that needs an owner decision. The CI `formal` job has never run on a hosted runner (O5).

- T0.6 records are reasoning, not evidence or legal opinion. ADR-019's constitution, ADR-045's restricted list, ADR-049's licence-to-flow mapping, ADR-058's reconciliation and ADR-059's duress and key-custody protocol are designs that still need the tests, professional review and owner signatures the plan specifies. A record's status says what the plan decided, not that any of it is implemented.

- T0.5 admission evidence is a Git-reviewed integrity record, not a signature, legal opinion or security audit. The verifier proves internal coherence, file coverage, lock freshness and continued non-admission; the REVIEW.md prose is reviewed by people, not parsed. It cannot certify licence compatibility, bundled native notices, vulnerabilities or artifact safety. Qlib stays blocked; Docling's native and model artifacts and Arelle's taxonomy bundles remain unadmitted. The application inventory is metadata only: certifi, psycopg, psycopg2-binary and tqdm still need an owner licence disposition before any distributed or bundled release.

- T0.4 is an application-owned output boundary, not a process-wide secret sandbox. Independent Dagster/third-party handlers, direct prints, unknown free-text secrets, deliberate transformations and traceback-local capture are not covered. Future adapters require output tests before receiving credentials. Failed log sinks drop events; operational sink monitoring, keychain/vault adapters and wider infrastructure controls remain future work. Actual .env secret quality was not audited. Review details and rulings are in docs/superpowers/plans/2026-12-05-secrets-handling.md.

- Python 3.12 is now established: host 3.12.14, pinned container 3.12.16. Earlier P1–P6 verification used Python 3.14 as recorded below. Use uv and the lockfile for current checks.
- Windows physical power-loss durability and full RPO/RTO are not proven by T0.2. T0.5 recorded licence metadata, not a distribution decision: the LGPL-family database adapters installed unmodified for development still need an owner disposition. Do not treat local installation as approval to distribute a bundled application.
- Deferred minor from review: the .env prerequisite paragraph in docs/development.md follows the initial command block; setup is documented, but ordering can be improved.

## How to run the tests

Current: `uv sync --locked`, `uv run --no-sync ruff check .`, `uv run --no-sync ruff format --check .`, `uv run --no-sync pyright`, `uv run --no-sync pytest`, `uv run --no-sync python scripts/check_dependencies.py`, `uv run --no-sync python scripts/check_formal.py`. Runtime: `docker compose config --quiet`, `docker compose up -d --wait --wait-timeout 180`, then `docker compose exec -T dagster-webserver python scripts/check_stack.py verify t02_20261205_a`. Full seed/restart procedure and service controls are in docs/development.md. Do not print expanded Compose configuration or .env.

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
