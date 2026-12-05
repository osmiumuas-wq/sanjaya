# Decision records

One file per decision: `ADR-NNN-short-title.md`. ADR-001 to ADR-068 come from
MASTER_PLAN.md, Appendix B (task T0.6). ADR-069 to ADR-074 amend the plan; ADR-069
supersedes ADR-068's restriction on research-led amendments for the requested review.

Each record has four parts:

- **Status:** proposed, accepted or superseded (and by which record).
- **Context:** the problem and the evidence.
- **Decision:** what was decided.
- **Consequences:** what follows, good and bad.

Loosening a limit or the constitution also needs the owner's signature and the
Owner's Board (MASTER_PLAN.md 4.5, invention 40).

## Index

| ID | Decision | Status |
|---|---|---|
| [ADR-001](ADR-001-python-3-12-with-uv.md) | Python 3.12 with uv | Accepted |
| [ADR-002](ADR-002-postgresql-pgvector-and-parquet-lake.md) | PostgreSQL with pgvector, plus a Parquet and DuckDB lake | Accepted |
| [ADR-003](ADR-003-dagster-for-orchestration.md) | Dagster for orchestration | Accepted |
| [ADR-004](ADR-004-gradient-boosted-rankers-first.md) | Gradient-boosted rankers as the primary model family | Accepted |
| [ADR-005](ADR-005-cross-sectional-1-12-month-targets.md) | Cross-sectional 1–12 month targets | Accepted |
| [ADR-006](ADR-006-no-speculative-derivatives.md) | No speculative derivatives | Superseded by ADR-021 |
| [ADR-007](ADR-007-claude-opus-5-5-default-route.md) | Claude Opus 5.5 as the default language-model route | Accepted |
| [ADR-008](ADR-008-deterministic-risk-kernel.md) | A deterministic Risk Kernel, separate from all AI | Accepted |
| [ADR-009](ADR-009-licensed-and-official-data-only.md) | Licensed and official data only | Accepted |
| [ADR-010](ADR-010-streamlit-first-next-js-later.md) | Streamlit first, Next.js later | Accepted |
| [ADR-011](ADR-011-six-desks-with-earned-capital.md) | Six desks with charters, limits and earned capital | Superseded by ADR-020 |
| [ADR-012](ADR-012-swing-and-intraday-behind-strict-gates.md) | Swing and intraday desks behind the strictest gates | Superseded by ADR-021 |
| [ADR-013](ADR-013-skill-pack-and-mcp-server-interface.md) | A Claude skill pack and MCP server as the human interface | Accepted |
| [ADR-014](ADR-014-third-party-skills-and-mcp-policy.md) | Third-party skills and MCP servers only under the policy in 13.6 | Accepted |
| [ADR-015](ADR-015-openalgo-as-separate-service.md) | OpenAlgo only as an optional, separate, unmodified adapter | Accepted |
| [ADR-016](ADR-016-arena-first-adoption-rule.md) | Arena first: no rival idea is adopted until it beats the incumbent | Superseded by ADR-025 and ADR-026 |
| [ADR-017](ADR-017-dated-session-calendar-and-cost-tables.md) | Dated session calendar and cost tables, with execution aware of the auctions | Accepted |
| [ADR-018](ADR-018-crown-standard-defines-best.md) | The Crown Standard, reviewed quarterly, defines best | Accepted |
| [ADR-019](ADR-019-buffett-constitution-in-code.md) | The Buffett Constitution in code | Accepted |
| [ADR-020](ADR-020-five-divisions-replace-six-desks.md) | Five divisions replace the six desks | Accepted |
| [ADR-021](ADR-021-exclude-swing-intraday-derivatives.md) | Swing, intraday, short-horizon events, derivatives and hedging are excluded | Accepted |
| [ADR-022](ADR-022-autonomy-ladder-a0-to-a3.md) | Autonomy ladder: R and A0 to A3, with no A4 | Accepted |
| [ADR-023](ADR-023-daily-human-broker-login.md) | A daily human login to the broker, never automated | Accepted |
| [ADR-024](ADR-024-standing-gtt-buy-below-orders.md) | Standing GTT buy-below orders for the first tranche | Accepted |
| [ADR-025](ADR-025-open-source-integration-modes.md) | Open-source projects enter as libraries, vendored code, services, patterns or contestants | Accepted |
| [ADR-026](ADR-026-proving-ground-replaces-arena.md) | The Proving Ground replaces the Bharat Arena | Accepted |
| [ADR-027](ADR-027-intrinsic-value-engine-and-buy-below-price.md) | E12, the Intrinsic Value and Moat Engine, sets the buy-below price | Accepted |
| [ADR-028](ADR-028-panic-protocol-for-dry-powder.md) | A pre-committed panic protocol for dry powder | Accepted |
| [ADR-029](ADR-029-request-review-instead-of-propose-ticket.md) | request_review replaces propose_ticket | Accepted |
| [ADR-030](ADR-030-quarterly-owner-letter.md) | A quarterly and annual owner's letter, drafted from the ledger | Accepted |
| [ADR-031](ADR-031-version-4-inventions-in-three-waves.md) | Version 4 inventions enter as hypotheses in three waves | Accepted |
| [ADR-032](ADR-032-proof-carrying-research.md) | Proof-carrying research | Accepted |
| [ADR-033](ADR-033-provenance-typed-agent-runtime.md) | A provenance-typed agent runtime | Accepted |
| [ADR-034](ADR-034-two-key-kernel.md) | The two-key kernel | Accepted |
| [ADR-035](ADR-035-risk-as-probability-of-permanent-loss.md) | Risk is the probability of permanent loss of capital | Accepted |
| [ADR-036](ADR-036-circle-of-competence-as-measured-map.md) | The circle of competence is a measured map | Accepted |
| [ADR-037](ADR-037-look-through-owner-earnings.md) | Look-through owner earnings are the primary measure of progress | Accepted |
| [ADR-038](ADR-038-owner-continuity-protocol-before-a2.md) | The owner continuity protocol is live before A2 | Accepted |
| [ADR-039](ADR-039-earned-expansion-charter.md) | The Earned Expansion Charter | Accepted |
| [ADR-040](ADR-040-self-improvement-only-in-sandbox.md) | Evolutionary and self-improving research runs only in the sandbox | Accepted |
| [ADR-041](ADR-041-triangulation-and-people-data-licensing.md) | Triangulation and people data come only from licensed or official feeds | Accepted |
| [ADR-042](ADR-042-version-5-inventions-in-waves.md) | Version 5 inventions arrive in waves, three under construction at once | Accepted |
| [ADR-043](ADR-043-alternative-data-as-corroboration.md) | Alternative data corroborates or questions a thesis; it never trades alone | Accepted |
| [ADR-044](ADR-044-claims-court-on-primary-evidence.md) | Contested allegations are judged by the claims court on primary evidence | Accepted |
| [ADR-045](ADR-045-upsi-firewall.md) | The UPSI firewall | Accepted |
| [ADR-046](ADR-046-intangible-adjusted-figures-beside-reported.md) | Intangible-adjusted figures are shown beside reported ones | Accepted |
| [ADR-047](ADR-047-incentives-and-contingent-liabilities.md) | Incentive alignment and priced contingent liabilities are inputs to value | Accepted |
| [ADR-048](ADR-048-supply-chain-integrity.md) | Supply-chain integrity for every dependency and release | Accepted |
| [ADR-049](ADR-049-licence-typed-data.md) | Licence-typed data | Accepted |
| [ADR-050](ADR-050-owners-board.md) | The Owner's Board | Accepted |
| [ADR-051](ADR-051-votes-recommended-not-cast.md) | SANJAYA recommends votes; the owner casts them | Accepted |
| [ADR-052](ADR-052-supply-chain-links-from-disclosed-data.md) | Customer, supplier and country links mapped only from disclosed or licensed data | Accepted |
| [ADR-053](ADR-053-valuation-runway-and-life-cycle-stage.md) | Every valuation states its runway and life-cycle stage | Accepted |
| [ADR-054](ADR-054-climate-risk-as-cost.md) | Climate enters valuation as physical risk and legal cost, never as a score | Accepted |
| [ADR-055](ADR-055-state-exposure-as-tail-risk.md) | Exposure to the state is measured and priced as tail risk | Accepted |
| [ADR-056](ADR-056-lender-x-ray-gate.md) | A bank or NBFC becomes a candidate only after the Lender X-ray | Accepted |
| [ADR-057](ADR-057-regulator-findings-as-evidence.md) | Regulators' findings are evidence on the thesis card | Accepted |
| [ADR-058](ADR-058-depository-record-and-reconciliation.md) | The depository's record is the source of truth for holdings | Accepted |
| [ADR-059](ADR-059-passkey-instructions-and-duress-pin.md) | Only passkey-signed instructions change anything | Accepted |
| [ADR-060](ADR-060-constitution-compiled-and-replayed.md) | The constitution is compiled into an analysable policy | Accepted |
| [ADR-061](ADR-061-model-risk-inventory.md) | Every model, prompt and agent is inventoried and graded by materiality | Accepted |
| [ADR-062](ADR-062-provider-independent-llm-interface.md) | One language-model interface, at least two providers and an open-weight model | Accepted |
| [ADR-063](ADR-063-capability-ladder-for-agent-tasks.md) | Tasks pass to agents only on benchmark reliability | Accepted |
| [ADR-064](ADR-064-index-twin.md) | Every rupee has an index twin | Accepted |
| [ADR-065](ADR-065-gips-performance-reporting.md) | Performance reporting follows the GIPS methods | Accepted |
| [ADR-066](ADR-066-litigation-data-sources.md) | Litigation data comes only from official publications and licensed providers | Accepted |
| [ADR-067](ADR-067-life-ledger-and-selling-order.md) | The life ledger of needs sets the reserve and the selling order | Accepted |
| [ADR-068](ADR-068-plan-closed.md) | The plan is closed | Accepted |
| [ADR-069](ADR-069-evidence-driven-plan-upgrade.md) | Evidence-driven plan upgrade | Accepted |
| [ADR-070](ADR-070-frontier-capabilities.md) | Frontier capabilities with measurable admission gates | Accepted |
| [ADR-071](ADR-071-autonomous-operation.md) | Autonomous operation with verifiable control | Accepted |
| [ADR-072](ADR-072-issuer-economics-and-independent-validation.md) | Issuer economics and independent validation | Accepted |
| [ADR-073](ADR-073-investment-literature-integration.md) | Investment literature integration | Accepted |
| [ADR-074](ADR-074-evaluation-claims-and-monitoring.md) | Evaluation claims and prospective monitoring | Accepted |
