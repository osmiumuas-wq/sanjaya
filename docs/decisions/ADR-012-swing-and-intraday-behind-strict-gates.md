# ADR-012 Swing and intraday desks behind the strictest gates

## Status

Superseded by ADR-021, which excludes swing and intraday trading entirely. Kept in the log.

## Context

Intraday trading is where SEBI's loss data is worst and where Indian costs are highest, and there is a real chance that no edge survives those costs. The original plan allowed the activity only behind the strictest gates, with intraday fully cash-funded and flat by 15:15.

## Decision

Swing and intraday desks were permitted only behind the strictest gates, with intraday fully cash-funded and flat by the close.

## Consequences

The permission no longer exists; ADR-021 excludes both. The reasoning survives as evidence for that exclusion, and any future attempt to reintroduce short-horizon trading must pass a constitutional amendment rather than a desk charter.
