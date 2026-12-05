# ADR-001 Python 3.12 with uv

## Status

Accepted in MASTER_PLAN.md Appendix B (Chapter 21.1).

## Context

The system depends on numerical and machine-learning libraries, so the interpreter must be one for which those libraries publish working binary wheels. Environment drift and hand-managed virtual environments make a past backtest hard to reproduce, and an unpinned toolchain would let a silent upgrade change results.

## Decision

Use Python 3.12, pinned in `.python-version`, managed with uv, with `uv.lock` committed. Every check and test run uses the locked environment.

## Consequences

A library without a Python 3.12 wheel is blocked until it is reviewed; Qlib's `gym` requirement is the present example. Interpreter and dependency upgrades become deliberate, reviewed changes rather than incidental ones, and every agent needs uv installed.
