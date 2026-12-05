# ADR-005 Cross-sectional 1–12 month targets

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

Next-day price prediction sits where transaction costs and short-term capital gains tax bite hardest and where capacity is smallest. The plan's mandate holds positions for long periods, so the prediction horizon must match the holding period.

## Decision

Predict cross-sectional excess returns over 1–12 month horizons instead of next-day prices.

## Consequences

The label for a 12-month target is only observable a year later, so evaluation lags and the prospective monitoring of ADR-074 must carry that delay. Anything needing intraday or days-level prediction is excluded by ADR-021, and labour invested in very short-horizon features has no route into the system.
