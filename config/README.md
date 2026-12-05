# Config

Universe, cost table, risk limits and schedules, as versioned YAML (MASTER_PLAN.md 19.2). The market-structure registry is JSON, which is valid YAML 1.2, so it follows the same convention while needing only the standard library.

`market_structure.json` holds the T0.9 registry of dated market-structure changes, cost components and session regimes. Every row is currently unresolved: it records the plan's claim plus the metadata needed to verify it, and the loader refuses to mark a claim verified without a primary source and an observation date.
