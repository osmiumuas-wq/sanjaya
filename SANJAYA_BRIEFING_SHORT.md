# Project SANJAYA: briefing for discussion (short version)

**Version 12.0 evaluation hardening.** [Chapter 35](MASTER_PLAN.md#35-evaluation-claims-and-prospective-monitoring) and [ADR-074](docs/decisions/ADR-074-evaluation-claims-and-monitoring.md) add six contracts covering observable outcomes, useful intervals, selective forecasts, guarantee scope, prospective readouts and dependence-aware comparisons. The [method register](docs/research/evaluation-methods.md) reviews five papers and four upstream projects; eleven executable synthetic examples expose misleading calculations. Production methods and empirical evidence remain pending. The inventory stays at 93 capabilities.

**Version 11.0 literature integration.** [Chapter 34](MASTER_PLAN.md#34-investment-literature-as-testable-requirements), [ADR-073](docs/decisions/ADR-073-investment-literature-integration.md) and the [literature register](docs/research/investment-literature.md) map 33 books and five Berkshire writings to 18 contracts. These strengthen owner earnings, reinvestment, valuation, accounting, evidence, judgement, forecasting, benchmarks and autonomous verification within the existing 93 capabilities. Access ranges from primary passages to publisher summaries, with two discovery-only entries. Full-book study, software implementation and empirical validation remain pending.

**Version 10.0 issuer economics and validation.** [Chapter 33](MASTER_PLAN.md#33-issuer-economics-and-independent-validation) and [ADR-072](docs/decisions/ADR-072-issuer-economics-and-independent-validation.md) add capabilities 86–93. They cover linked accounts, consolidation, per-share values, reference classes, competing outcomes, independent grading and simulator validity. Three numerical counterexamples have an executable SQL fixture. Full capabilities await implementation.

**Version 9.0 autonomous operation.** [Chapter 32](MASTER_PLAN.md#32-autonomous-operation-with-verifiable-control) and [ADR-071](docs/decisions/ADR-071-autonomous-operation.md) specify capabilities 74–85. Durable obligations, scoped service permissions, resource reservations, recovery and independent outcome verification support continuous operation. The initial 30-day operational campaign supplements all strategy and promotion gates. The plan now contains 85 capabilities.

**Version 8.0 expansion.** [Chapter 31](MASTER_PLAN.md#31-frontier-capabilities-with-measurable-admission-gates) and [ADR-070](docs/decisions/ADR-070-frontier-capabilities.md) add sixteen capabilities, numbered 58–73, with counterexamples and delivery waves. They deepen evidence quality, decision sensitivity, correction handling, experimentation and operator control. Each capability must earn admission through registered tests.

**Version 7.1 amendment.** Read Chapter 30 of [MASTER_PLAN.md](MASTER_PLAN.md#30-evidence-driven-engineering-amendment) and [ADR-069](docs/decisions/ADR-069-evidence-driven-plan-upgrade.md) before using the historical reference below. Version 7.1 selects Valkey and local content-addressed storage, adds public and observed history modes, filing conflict fixtures, sealed evaluation cohorts, mature-target scoring, balanced paper accounting and measured recovery. The amended TASKS.md carries the build order.

Master plan version 10.0, 5 December 2026. This briefing is drawn from the plan itself so that another AI, or a person, can review the project without reading the original 29 chapters and amendments in Chapters 30–33. This short version holds Part 1, the core. The complete reference, with every list and table of the plan, is SANJAYA_BRIEFING.md.

## Read this first

**What it is.** SANJAYA is a plan for a personal software system that invests in Indian listed shares (NSE and BSE) for its owner's own account, in the way Warren Buffett describes investing: buy wonderful businesses below a conservative estimate of their value, hold them for years, keep cash ready for panics, and place its own orders within rules the owner signs. It is inspired by principles Warren Buffett and Charlie Munger have explained in public; it is not affiliated with, endorsed by or connected to Warren Buffett or Berkshire Hathaway. It is not investment advice.

**Status.** It is a plan, not a product. No code has been written and there is no track record. The plan has 29 chapters and four appendices, 57 "frontier" inventions, 68 decision records, a 120-term glossary and 283 external sources. The full document is MASTER_PLAN.md, about 75,000 words.

**Facts.** Market, legal and research facts are as of early December 2026, and many come from secondary sources. Treat them as claims to check. Text quoted from the plan addresses the owner as "you".

**What the owner wants from the reviewer.**

1. Find the weakest assumptions, and say which of them could sink the project.
2. Say what is unrealistic for one builder working about 30 hours a week with an AI coding assistant.
3. Check the comparison with other systems (Part 1, section 11) and name any serious system it leaves out.
4. Say what to cut, simplify or reorder. The plan's own minimum viable version is in Part 1, section 9.
5. Challenge the legal and safety design for India: SEBI's rules, tax, data licences and custody.
6. Keep to the design of the system. Do not recommend specific shares or give personal investment advice.

## Part 1. The core

### 1. The idea in one paragraph

SANJAYA reads everything that moves Indian businesses, values each eligible company from its owner earnings, and has a committee of AI analysts argue every case. Then deterministic code, not a language model, decides under a written Buffett Constitution and a hard Risk Kernel. It earns autonomy step by step, from shadow decisions to paper trading to small live orders with a veto window to autonomous operation. It records every decision and forecast on a tamper-evident ledger before the outcome is known, so that its skill can be measured honestly against the index, a rules-based Buffett-factor portfolio, open-source AI pipelines and its owner, and it reports to the owner in a quarterly letter that puts mistakes first.

### 2. The loop, and who presses the button (plan 1.1)

SANJAYA is a personal, institutional-grade investing system for Indian listed equities that **invests on its own, the way Warren Buffett describes investing**: it buys wonderful businesses below a conservative estimate of their value, holds them for years, keeps cash ready for panics, and places its own orders. It runs a continuous loop:

1. **Observe.** Ingest everything that moves Indian businesses and their shares: every exchange filing, results, annual reports, earnings-call transcripts, ownership and pledges, the footprints of the big players, macro data, policy, courts, global markets, commodities, and the high-frequency "digital exhaust" of the economy.
2. **Orient.** Store every fact in a point-in-time **Time Machine** that records when each fact became knowable, and link it through an **India Economic Knowledge Graph** to every company it touches.
3. **Decide.** The **Intrinsic Value and Moat Engine** values every eligible business from its owner earnings; an **owner's committee** of AI analysts with Buffett-, Munger-, Graham- and Fisher-inspired lenses argues each case; the **Odds Engine** prices every decision. Then a deterministic **decision engine** applies the **Buffett Constitution** (circle of competence, moats, honest management, margin of safety, concentration, patience, no leverage, sell only for a reason), and the **Risk Kernel** enforces hard limits.
4. **Act.** SANJAYA places its own orders through a SEBI-compliant execution service, climbing an **autonomy ladder** from shadow decisions to autonomous paper trading, then live orders with a **veto window**, then autonomous live operation with capital ramped one clean quarter at a time. Standing **buy-below orders** wait at the broker, so SANJAYA buys at its price even when nobody is watching.
5. **Learn.** Every decision and forecast is written to a tamper-evident **Prediction Ledger** before its outcome is known. Divisions, AI agents, integrated open-source pipelines and your own vetoes gain or lose influence according to their measured forward record, and SANJAYA reports to you in a quarterly and annual **owner's letter**, mistakes included.

**Who presses the button.** SANJAYA does. Deterministic code decides, using evidence from the engines and agents; the Risk Kernel checks; you are notified and can veto; the execution service sends. No language model holds a tool that can place an order. That is not a limit on autonomy: it is what makes autonomy safe, because a poisoned filing or a hallucination can at worst distort an analysis, and the analysis still has to pass rules it cannot change (8.6). Your daily part is a two-minute broker login with two-factor authentication, which SEBI's framework requires and which SANJAYA never automates.

### 3. The core bet (plan 1.2)

Nobody reliably predicts tomorrow's price, and most participants lose. In calendar 2025, 84% of Indian large-cap active funds lagged their benchmark, and 75.6% lagged it over ten years (SPIVA India, year-end 2025). About 91% of individual equity-derivative traders lost money in FY25 (Business Standard on the SEBI study) and 87.7% in FY26 (Business Today). Seven in ten individual intraday traders in the cash market lost money in FY23 (SEBI).

So SANJAYA does not bet on a magic predictor, and it does not trade. It bets on the edges an owner of businesses can keep:

| Edge | Why it exists | How SANJAYA captures it |
|---|---|---|
| **Quality at a sensible price** | "Buffett's Alpha" traced Berkshire's record to cheap, safe, high-quality stocks (4.3) | The Intrinsic Value and Moat Engine, the Buffett-factor division and the margin-of-safety rule |
| **Breadth and depth** | Over 5,000 listed companies; analysts cover a few hundred; problems hide in notes to accounts and related-party tables | AI reads every annual report and filing of every company, and the forensic radar flags trouble early |
| **Patience and tax** | Most participants are short-term; India taxes long-term gains at 12.5% against 20% short-term, and unrealised gains compound untaxed | Holdings meant to last years; low turnover; tax-aware lots |
| **Temperament** | People sell in panics and buy in manias | A pre-committed panic protocol, a froth brake, and no sales for price alone |
| **Workouts** | Open offers, delistings, buybacks and schemes have dated, documented payoffs that are too small for large funds | A workouts division with base rates for every type of situation |
| **Not losing** | Avoiding a few blow-ups adds more than finding a few winners | Integrity red flags that make a company ineligible at any price; hard limits; no leverage |

### 4. What the evidence on AI in markets says (plan 1.3)

- Tested without look-ahead, LLM trading agents earned market beta, not alpha. In one 2026 benchmark the agents did as well without their news headlines, and a simple trend rule beat every agent (arXiv 2611.19530). Agents' apparent edge around earnings faded after their training cutoffs (arXiv 2611.22177).
- Over two decades and 100+ stocks, previously reported LLM investing advantages "deteriorate significantly"; regime awareness and risk management mattered more than architectural complexity (FINSABER, KDD 2026).
- In live, contamination-free benchmarks, the agent framework mattered more than the underlying model (Agent Market Arena), and high general-reasoning scores did not translate into better trading (LiveTradeBench).
- Off-the-shelf time-series foundation models showed negative out-of-sample R² on stock returns (arXiv 2511.18578).
- But an LLM that rated every Russell 1000 stock daily in real time, with every rating recorded before the outcome, found a top-20 portfolio with significant factor-adjusted alpha. It was good at picking winners, not losers (arXiv 2601.11958).

**The design follows from this.** AI is a superb reader and analyst and a poor oracle; it is at its best reading annual reports at a scale no person can, and at its worst guessing tomorrow's price. So SANJAYA uses AI to read, value and argue, and leaves decisions to a constitution in code, proof to a forward ledger, and safety to a deterministic kernel.

### 5. What makes it different (plan 1.5)

1. **The Buffett Constitution in code**: twelve articles, from circle of competence to candour, enforced by the decision engine and the kernel rather than suggested in a prompt.
2. **The Intrinsic Value and Moat Engine (E12)**: owner earnings, conservative value ranges from base rates, moat and management grades, and a buy-below price for every eligible company, each value ledgered and scored.
3. **Autonomy with a veto window**: SANJAYA places its own orders, announces each one, treats silence as consent, and ramps capital only on a clean record.
4. **Standing buy-below orders** at the broker, cancelled within seconds of a red flag.
5. **The panic protocol**: pre-committed, rehearsed deployment of dry powder into the wish list when markets crash, without ever selling a sound business in a panic.
6. **The Time Machine**: replay any past day of the Indian market exactly as it was knowable, so backtests and AI agents cannot peek at the future.
7. **The Prediction Ledger**: a hash-chained record of every decision and forecast by every model, division, agent, pipeline and human, scored automatically. Influence is earned.
8. **Management Say-Do Ledger** and the **forensic radar**: every promise tracked to delivery; every integrity red flag a permanent veto.
9. **Five divisions with earned capital**: compounders, value, workouts, the Buffett factor and the reserve, each with a charter, limits and a record.
10. **Built on the best open source**: 23 projects integrated under strict licence and security rules, each a challenger that must earn its influence.
11. **The skill pack and MCP server**: 40 India-native Claude skills, with no order tool exposed to any language model.
12. **The owner's letter**: a quarterly and annual report in the spirit of Berkshire's letters, drafted from the ledger, mistakes included.

### 6. The non-negotiables

**What SANJAYA will never do (plan 1.8).** No leverage, margin trading facility or borrowed money; no futures, options or short sales; no intraday or swing trading; no high-frequency trading; no sale of a sound business for price alone; no trading on tips, Telegram groups or unpublished price-sensitive information; no scraping of exchange websites against their terms; no automated broker login, and no storing of your password or authenticator secret; no order-placing tool for any language model; no autonomy beyond what its record has earned and you have signed; and no selling of signals, advice or algorithms to others without SEBI registration and exchange empanelment.

**Where it will not compete (plan 2.3).**

| Field | Why not |
|---|---|
| Latency and high-frequency trading | Belongs to co-located firms with exchange-grade infrastructure |
| Retail futures and options speculation | Negative expectancy for most individuals (SEBI data). Securities transaction tax was raised on futures from 0.02% to 0.05% and on option premiums from 0.10% to 0.15% from 1 April 2026 (HDFC Securities, CAclubindia) |
| Predicting tomorrow's index direction | Mostly noise; even good models sit near 51% to 53% |
| Forecasting price levels with LSTMs and similar | The "yesterday's price" baseline wins; level-based accuracy claims mislead |
| Short-term trading: intraday, swing and expiry-day options | Excluded by the constitution (14.8): the losses documented in 2.1, the costs in 6.4 and short-term taxes |
| Tips, finfluencers, Telegram channels | A known channel for pump-and-dump schemes; used by SANJAYA only to build an avoid list |

**Every limit, and who can change it (plan 29.6).** Intelligence has no fixed ceiling; actions do have limits.

| Kind of limit | Examples | Who can change it | How |
|---|---|---|---|
| The law | SEBI's algo framework, the daily two-factor login, insider-trading rules, tax law, data licences | Only Parliament, the regulators and the courts | SANJAYA follows every change and never works around one |
| Invariants | No order tool for any language model; the Risk Kernel and the kill switch; the veto window for big decisions; the hash-chained ledger; your right to stop everything | No one | They are the price of autonomy, and the reason it can be trusted |
| Constitutional exclusions | Leverage, derivatives, short sales, short-term trading; the index twin's fallback rule | You | An amendment under 4.5, after the Owner's Board's 30 days and a replay of the ledger under the new rules (invention 50) |
| Prudence limits | Position size, circle of competence, universe, capital under autonomy, divisions | Evidence, plus your signature where marked | The Earned Expansion Charter (26.6) |
| Intelligence | What SANJAYA reads, the models it uses, the depth of its research, the languages it covers | Nothing caps it | Model independence, the Capability Ladder and the Perpetual Engine keep raising it |
| Reality | The future is uncertain; prices can stay wrong for years; liquidity is finite | No one | Margins of safety, patience, the reserve and the index twin |

### 7. The autonomy ladder (plan 8.6)

| Level | Name | What happens | Promotion gate | Automatic demotion trigger |
|---|---|---|---|---|
| R | Research | Dashboards, screens, research cards, Ask SANJAYA | None | None |
| A0 | Shadow | The decision engine makes every decision as if live and ledgers it; nothing is sent | Data service levels met for 20 trading days; a division's playbooks pass G0–G6 | Repeated data failures |
| A1 | Autonomous paper | The whole loop runs on paper with live prices: decisions, notices, standing orders and panic drills | 20 clean trading days at A0 | Operational errors; paper results outside the validated range |
| A2 | Live with a veto window | Real orders, each announced with a veto window (16.8); at most 10% of intended capital | 8 clean weeks at A1, and your signature | Any kernel breach, reconciliation error, unknown order state or unexplained order: back to A1 |
| A3 | Autonomous live | Routine orders execute, then notify; big decisions keep an overnight veto window; capital ramps from 25% to 50% to 100%, one step per clean quarter | One clean quarter at A2, and your signature | The brakes of 15.4 drop one level; system faults drop to A0 |

"Clean" means no kernel breach, no reconciliation error, no unexplained order, every notice delivered, and decisions inside their validated ranges. There is no A4: changes to the mandate, the constitution and the kernel's limits always need the owner, and the kill switch always works. The owner logs in to the broker every trading day with two-factor authentication, as SEBI's framework requires; SANJAYA never automates that login.

### 8. Roadmap at a glance (plan 1.6)

| Phase | When | Outcome | Exit gate |
|---|---|---|---|
| 0. Foundation | Weeks 1–3 | Survivorship-free prices, session rules and costs as code, the Time Machine core, pinned upstream projects | Reconciles with a second source; point-in-time tests pass |
| 1. Knowledge core | Weeks 4–9 | Every company: point-in-time financials, annual reports, ownership, pledges, red flags; first skills | 3,000+ companies; 95% extraction accuracy |
| 2. Intelligence | Weeks 10–16 | Real-time filings and news, big-investor tracker, Say-Do Ledger, daily briefs, MCP server, the owner's committee | 20 trading days of on-time, cited briefs; filing alerts within a minute |
| 3. The Buffett engine | Weeks 17–24 | Value and moat engine, wish list, odds, 20-year replays, ledger, gauntlet, decisions in shadow | Division playbooks pass G0–G6, or an honest finding that they do not |
| 4. Autonomous paper (A1) | Weeks 25–32 | Decision engine, kernel, panic protocol, login ritual, notices and standing orders, all on paper | 8 clean weeks, crashes replayed |
| 5. Live with a veto window (A2) | Months 9–12 | Real orders with at most 10% of intended capital, each announced with a veto window | One clean quarter, and your signature |
| 6. Autonomous live (A3) | Month 12+ | Routine orders without a window; capital ramped 25%, 50%, 100% | Brakes untripped; each step signed by you |
| 7. Crown review | Month 18+ | The first assessment against the Crown Standard; the first annual letter | Criteria met, or documented gaps with a plan |

### 9. The minimum viable SANJAYA (plan 21.3)

Phase 0; engines E1, E2, E3 and E12; the daily brief; the Prediction Ledger; the Odds Engine in long-horizon mode; ten skills (`doctor`, `stock360`, `forensic`, `screen`, `valuation`, `wishlist`, `premarket`, `filings`, `ledger`, `autopilot`); the compounders and Buffett-factor divisions on autonomous paper; and the reserve. Defer real-time news, the full committee, workouts, nowcasting, the tape engine, the integrated pipelines and the live Proving Ground.

### 10. What success looks like (plan 1.7), and the index-twin rule

- Every decision and forecast ledgered before its outcome; zero look-ahead incidents; zero risk-limit breaches; zero orders without their required notice.
- A value engine whose cards rank future returns better than the Buffett-factor portfolio and the integrated pipelines, with calibrated intervals.
- A compounder portfolio built patiently at or below buy-below prices, with turnover under 20% a year, and a reserve deployed by the protocol in any panic.
- Quarterly owner's letters that explain what SANJAYA did, what it did not do, and what it got wrong.
- A Proving Ground report showing where SANJAYA leads, matches or trails each benchmark, challenger and you, with confidence intervals.
- A long-run portfolio target of beating the Nifty 500 total-return index by 3% to 6% a year after costs and taxes, over a full cycle, with drawdowns no worse than the index. This is an ambition to be tested, not a forecast, and Berkshire's record is not the yardstick: it relied on leverage that SANJAYA refuses.

**The index-twin rule (invention 54).** Every rupee SANJAYA manages has a passive twin: the same cash flows on the same days in a low-cost Nifty 500 index fund. From the fifth year of live operation, if SANJAYA trails its twin after all its own costs over a rolling five-year window, autonomy steps down one level, new money goes to a real index fund held outside SANJAYA, and the Mistake Engine must explain the gap. Only a constitutional amendment can loosen this rule.

### 11. SANJAYA against other builds

On paper SANJAYA is the most complete design for its job: one Indian owner, long-term, Buffett-style, acting on its own within signed rules. In reality it ranks last today, because it has no code and no record, while everything else below already runs. Open-source projects are treated as building blocks and challengers, not rivals: they compete on SANJAYA's own ledger.

| | SANJAYA v7 (design only) | Open-source AI agents (TradingAgents, ai-hedge-fund, FinRobot, FinGPT) | Quant platforms (Qlib, RD-Agent, FinRL, Kronos) | Indian retail tools (Screener.in, Trendlyne, Tijori, Streak) | Nifty 500 index fund |
|---|---|---|---|---|---|
| Runs today | No: a plan | Yes | Yes | Yes | Yes |
| Live record on Indian shares after costs and tax | No | No | No | No | Yes |
| Point-in-time Indian data | Yes | No: US-first | Partly: you supply the data | Partly | Not needed |
| Buffett rules enforced in code | Yes | Partly: a persona in a prompt | No | No | Not needed |
| Values whole businesses | Yes: owner earnings, moats, value ranges | Partly | No | Partly: ratios and screens | No |
| Risk limits no prompt can override | Yes | Partly: ai-hedge-fund has an approval step and a kill switch | No | The user decides | Not needed |
| Places real orders on its own | Yes, earned step by step, within SEBI's rules | No: research or paper trading | No | Partly: rules the user writes | Not needed |
| Every forecast on a tamper-evident record | Yes | Partly: ai-hedge-fund's session ledger | No | No | Not needed |
| Counts every trial, so luck is not mistaken for skill | Yes | No | Partly | No | Not needed |
| Improves itself, tested before use | Yes | No | Partly: RD-Agent | No | Not needed |
| Cost to the owner | Build time plus running costs | Free | Free | Free to paid | Lowest |

**Where SANJAYA would win, once built.** Point-in-time Indian data and every filing read within a minute; rules enforced in code rather than suggested in a prompt; a ledger and Proving Ground on which every other pipeline must compete openly; and an index twin that makes it give way if it cannot beat a cheap index fund.

**Where it loses.** It does not exist yet. It has no record, and its return criterion needs five years of results. It is very large for one builder (the plan's own pre-mortem names scope explosion as the most likely failure). Institutional quant funds beat everyone here on data, people, capital and history; SANJAYA does not race them on speed, and competes on patience, low turnover and tax instead. And the index fund wins by default until SANJAYA proves otherwise after costs: most active Indian large-cap funds trail their benchmark over ten years.

**Verdict.** The best design is not the best system. SANJAYA becomes "best" only by meeting all twelve criteria of the Crown Standard (plan 3.4) on its own ledger, and it must re-earn them every quarter. Until then it is a contender.

### 12. Known weak points

- **Nothing is built.** Every capability described is design intent.
- **Scope.** 29 chapters and 57 inventions for one builder. Mitigations in the plan: the minimum viable SANJAYA, inventions in waves behind phase gates, and at most three frontier inventions under construction at once.
- **Proof takes years.** Valuation skill needs at least 12 months of live forecasts; the return criterion needs five years; the index-twin rule bites only from the fifth year of live operation.
- **Data.** Point-in-time Indian data is costly, and licences restrict how it may be used (budget tiers in plan 9.8).
- **AI limits.** Tested without look-ahead, LLM trading agents have earned market beta rather than alpha; SANJAYA therefore uses AI to read, value and argue, never to predict prices or hold an order tool.
- **Regulation.** Under SEBI's February 2025 framework for retail algorithmic trading, in force for all brokers from 1 April 2026, SANJAYA's orders go only through a broker's API, from a static IP, tagged with an algo-ID, at no more than 2 orders a second, after the owner's daily two-factor login. SEBI's guidelines on AI in markets are not yet final.
- **Concentration.** Buffett-style concentration raises single-company risk: by default one company may take up to 15% of capital at cost, and a holding that grows above 25% is trimmed back to 20%. The cap rises only with evidence and the owner's signature.
- **The owner.** The owner can loosen rules; the Owner's Board adds a 30-day cooling-off period and an independent reader.
- **Cost.** SANJAYA must beat the index after all its own data, model and computing costs, which weigh more on a small portfolio.

### 13. Questions for discussion

1. Can a Buffett-style process, which depends on judgements about people and moats, be made systematic enough to automate? Or does automation drift towards a quality-and-value factor portfolio that cheaper products already offer?
2. Is the index-twin fallback well designed: too slow, too fast, or unfair to a concentrated portfolio?
3. Is "AI reads and argues, code decides" the right split? Where could a wrong or poisoned analysis still do harm despite the kernel?
4. Which of the 57 inventions would you cut first, and which are essential?
5. Is the minimum viable SANJAYA small enough? What would a 90-day version contain?
6. Are the gauntlet thresholds (G0 to G8) realistic for the history of Indian market data?
7. What do point-in-time Indian data and its licences really cost, and at what portfolio size does the system pay for itself?
8. Does the design comply with SEBI's retail algorithmic-trading framework, insider-trading rules and Indian tax law? What would a compliance lawyer flag?
9. How should model risk be handled when model providers change models every few months?
10. What would make you trust the ledger's numbers?
11. Is a 15% cap on a single position at cost, rising to 25% only with evidence, prudent for one owner?
12. What is missing entirely?

---

Sources: the plan cites 283 external sources, listed in Appendix D of MASTER_PLAN.md. This briefing reduces links to their names.
