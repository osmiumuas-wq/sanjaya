# T0.3 Continuous Integration Implementation Plan

> For agentic workers: use executing-plans in the shared checkout; only the primary agent edits. This implements T0.3 without amending the master plan.

**Goal:** Run the project's locked Python 3.12 quality checks automatically on pushes, pull requests and manual dispatch.

**Architecture:** One GitHub Actions workflow with Linux and Windows jobs. SHA-pinned checkout/setup actions, read-only token permissions, no persisted checkout credentials, no provider/broker secrets or local service credentials. uv installs the interpreter from `.python-version`, validates the lockfile and installs the default dev/services groups needed by tests.

**Spec:** TASKS.md T0.3; MASTER_PLAN.md 19.1 and 19.7.

## Steps

- [x] Inspect foundation checks and verify action release SHAs against upstream Git refs.
- [x] Add `.github/workflows/ci.yml`; include `scripts` in the existing Pyright check.
- [x] Validate YAML/action inputs with actionlint and verify the pinned uv release has bundled checksums for both runners.
- [x] Run exact quality commands on Windows and in a clean Linux container; keep this distinct from a hosted Actions result.
- [x] Fresh read-only review, update documentation/handoff and commit.

## Review focus

Check event and expression syntax, pinned action identity, runner support, lockfile drift failure, platform-specific tests, service-group availability, secret-free execution and unnecessary token access. Hosted execution requires a configured GitHub remote, which this checkout currently lacks. Container checks cannot prove hosted runner setup or repository branch-protection settings.

## Progress

- Base a83de34. No remote is configured. T0.3 can deliver a locally validated workflow; hosted execution remains an explicit outstanding external check.

- actionlint 1.7.12 passed; its downloaded binary was checked against the official release checksum manifest. Both runner architectures have a bundled checksum for uv 0.12.17 in the pinned setup action.
- Windows: locked sync, Ruff, formatting (74 files), Pyright and 67 tests passed on Python 3.12.14. A temporary metadata-drift fixture was rejected by `uv sync --locked` without rewriting its lockfile.
- The first clean Linux validation stopped at Pyright: the slim service image lacks `libatomic.so.1` required by the Node runtime downloaded by Pyright. The disposable validation container was rerun with Debian `libatomic1`; no application image or running service was changed.
- Fresh independent read-only review: no critical, important or minor findings.
- Final: Ruling: hosted runner execution and branch protection remain unverified because no GitHub remote exists — local validation can deliver the workflow, but the first hosted run is an explicit follow-up before relying on it — runner-specific setup failures remain possible.
- Final: Ruling: the reviewer did not independently run Linux checks — the primary agent owns the recorded container validation — this supplies local evidence, not an independent or hosted execution result.

- Linux type checking then exposed an existing test fixture assigning Windows-only `PermissionError.winerror`. Reproduced as a Pyright failure; replaced the simulated error with an explicit subclass declaring the attribute. Final locked checks passed on both Windows and Linux: Ruff, 74 formatted files, zero Pyright errors, 67/67 tests on each platform.
- Final completion: T0.3 locally implemented and validated; O5 records the outstanding hosted run. HANDOFF points to T0.4. No plan amendment, remote push, service restart or volume changes.
