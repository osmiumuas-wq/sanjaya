---
name: sanjaya-stock360
description: Read-only point-in-time company dossier with citations and explicit unknowns (MASTER_PLAN.md 13.2). Never provides investment advice or order tools.
---

# `sanjaya-stock360` (v0)

Builds a point-in-time, read-only dossier (`sanjaya.stock360@0.1.0`) for one Indian cash equity (`ISIN`, `exchange`, `as_of`, `history_mode`).

## Hard constraints

- **Point-in-time only:** every lookup uses `known_at <= as_of`; future filings, restatements or price moves are excluded.
- **No order capability:** read-only research tools only (`order_tools_allowed: false`); order placement flows exclusively from the deterministic decision engine through the Risk Kernel and veto window.
- **Honest unknowns:** absent datasets (such as unprocured price history under `O1`, unbuilt knowledge-graph edges, or valuation cards) appear explicitly in `unavailable_sections`.
- **No investment advice:** summarises verifiable citations (`SecurityMaster`, `TimeMachine`, filings, annual reports, fundamentals) without buy/sell recommendations.
