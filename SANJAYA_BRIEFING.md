# Project SANJAYA: complete briefing for discussion

**Version 12.0 evaluation hardening.** [Chapter 35](MASTER_PLAN.md#35-evaluation-claims-and-prospective-monitoring) and [ADR-074](docs/decisions/ADR-074-evaluation-claims-and-monitoring.md) add six contracts covering observable outcomes, useful intervals, selective forecasts, guarantee scope, prospective readouts and dependence-aware comparisons. The [method register](docs/research/evaluation-methods.md) reviews five papers and four upstream projects; eleven executable synthetic examples expose misleading calculations. Production methods and empirical evidence remain pending. The inventory stays at 93 capabilities.

**Version 11.0 literature integration.** [Chapter 34](MASTER_PLAN.md#34-investment-literature-as-testable-requirements), [ADR-073](docs/decisions/ADR-073-investment-literature-integration.md) and the [literature register](docs/research/investment-literature.md) map 33 books and five Berkshire writings to 18 contracts. These strengthen owner earnings, reinvestment, valuation, accounting, evidence, judgement, forecasting, benchmarks and autonomous verification within the existing 93 capabilities. Access ranges from primary passages to publisher summaries, with two discovery-only entries. Full-book study, software implementation and empirical validation remain pending.

**Version 10.0 issuer economics and validation.** [Chapter 33](MASTER_PLAN.md#33-issuer-economics-and-independent-validation) and [ADR-072](docs/decisions/ADR-072-issuer-economics-and-independent-validation.md) add capabilities 86–93. They cover linked accounts, consolidation, per-share values, reference classes, competing outcomes, independent grading and simulator validity. Three numerical counterexamples have an executable SQL fixture. Full capabilities await implementation.

**Version 9.0 autonomous operation.** [Chapter 32](MASTER_PLAN.md#32-autonomous-operation-with-verifiable-control) and [ADR-071](docs/decisions/ADR-071-autonomous-operation.md) specify capabilities 74–85. Durable obligations, scoped service permissions, resource reservations, recovery and independent outcome verification support continuous operation. The initial 30-day operational campaign supplements all strategy and promotion gates. The plan now contains 85 capabilities.

**Version 8.0 expansion.** [Chapter 31](MASTER_PLAN.md#31-frontier-capabilities-with-measurable-admission-gates) and [ADR-070](docs/decisions/ADR-070-frontier-capabilities.md) add sixteen capabilities, numbered 58–73, with counterexamples and delivery waves. They deepen evidence quality, decision sensitivity, correction handling, experimentation and operator control. Each capability must earn admission through registered tests.

**Version 7.1 amendment.** Read Chapter 30 of [MASTER_PLAN.md](MASTER_PLAN.md#30-evidence-driven-engineering-amendment) and [ADR-069](docs/decisions/ADR-069-evidence-driven-plan-upgrade.md) before using the historical reference below. Version 7.1 selects Valkey and local content-addressed storage, adds public and observed history modes, filing conflict fixtures, sealed evaluation cohorts, mature-target scoring, balanced paper accounting and measured recovery. The amended TASKS.md carries the build order.

Master plan version 10.0, 5 December 2026. This briefing is drawn from the plan itself so that another AI, or a person, can review the project without reading the original 29 chapters and amendments in Chapters 30–33. Part 1 is the core and can be pasted on its own. Part 2 is the complete reference: every list and table of the plan, copied from it.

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

## Part 2. Complete reference

Everything below is copied from the plan, grouped by subject; the plan's section numbers are in brackets.

### A. The mandate: the owner's investment policy statement (4.1)

| Field | What you decide | Example (illustrative only) |
|---|---|---|
| Capital | The intended capital, and the share SANJAYA may run at each autonomy level | The ramp in 8.6: 10% at A2, then 25%, 50% and 100% at A3 |
| Purpose and horizon | What the money is for, and when any of it may be needed | Long-term wealth; no withdrawals planned for ten years |
| Objective | The yardstick | Beat the Nifty 500 total-return index after costs and tax over rolling five-year periods |
| Liquidity | Money that must stay available at short notice | At least 5% of capital in the reserve at all times |
| Tax status | Resident individual, HUF or company, and the tax regime | Resident individual |
| Exclusions | Sectors or companies you will not own, for any reason | Tobacco and gambling |
| Autonomy | The highest level SANJAYA may use, the veto window and the notification channels | A2; 30 minutes; Telegram and e-mail |
| Idle capital | Where uninvested money waits | Liquid ETF up to 40% of capital; any excess in a Nifty 500 index ETF |
| Brakes | How far behind the index SANJAYA may fall before its autonomy steps down | 15 percentage points over 12 months |

### B. The Buffett Constitution: twelve articles (4.2)

| Article | Principle | What it means in SANJAYA | Enforced by |
|---|---|---|---|
| 1. Owners, not traders | Buy a part of a business as if buying all of it | Every purchase rests on a thesis card about the business. None rests on a chart pattern, a tip or a forecast of the market | Decision engine: no thesis card, no order |
| 2. Circle of competence | Invest only where the business can be understood and valued | A company is eligible only if the Intrinsic Value Engine (E12) has a validated model for its type of business and its moat can be stated in checkable terms. Everything else goes to the "too hard" pile | Eligibility registry (E12) |
| 3. Durable moats | Prefer businesses whose high returns are protected | A moat grade from evidence: ten years of ROCE and its stability, margins through input-cost shocks, market share. Each grade is a ledgered forecast that ROCE stays above the hurdle for five years | E12 moat model; Prediction Ledger |
| 4. Able and honest management | Partner only with people you can trust | Say-Do score, capital-allocation record, pay against results, related-party flows and pledges. An integrity red flag makes a company ineligible at any price | Forensic radar (E3); kernel veto flags |
| 5. Owner earnings and intrinsic value | Value a business by the cash it can hand its owners over its life | Owner earnings (profit plus depreciation and amortisation, minus the capital spending needed to keep the business where it is, adjusted for working capital); conservative value ranges; reverse DCF; growth assumptions never above the evidence | E12 |
| 6. Margin of safety | Pay well below a conservative value | Every eligible company has a buy-below price: its conservative intrinsic value less a margin of 25% to 40%, wider for weaker moats or managements | Kernel: no purchase above the buy-below price |
| 7. Mr. Market is a servant | Prices are offers, not instructions | No sale because a price fell. A panic is an opportunity, handled by the panic protocol (15.8); froth raises the bar | Decision engine; panic protocol |
| 8. Concentrate on the best | A few outstanding businesses beat many average ones | 8 to 20 compounders; at most 15% of capital in one company at cost, trimmed if it grows above 25%; at most 35% in one sector and 20% in one business group | Kernel |
| 9. No leverage, no derivatives, no short sales | Borrowed money can turn a temporary fall into a permanent loss | Cash only: no margin trading facility, no futures or options, no short sales. The reserve is the only hedge | Kernel |
| 10. Patience and low turnover | Time rewards great businesses and punishes mediocre ones | Compounders are bought to be held for years; turnover caps per division; long-term tax treatment preferred; doing nothing is the default | Kernel turnover caps; tax engine |
| 11. Sell only for a reason | A lower or higher price alone is never a reason | Five reasons only: a broken thesis, gross overvaluation, a clearly better use of the money after tax, a forensic red flag, or a concentration limit | Decision engine; exit playbooks (7.7) |
| 12. Candour | Report mistakes as plainly as successes | Every decision ledgered before its outcome; a quarterly and an annual owner's letter that names mistakes of commission and of omission | Prediction Ledger; `sanjaya-letter` |

### C. The Fifteen Laws (4.4)

The engineering laws of version 2, with laws 11, 13, 14 and 15 revised for autonomy and for the open-source foundation.

1. **Point-in-time or it didn't happen.** Every fact carries when it was true and when it became knowable. Backtests and AI agents see only what was knowable at that moment.
2. **Predict before you know.** Every forecast enters the append-only, hash-chained Prediction Ledger before its outcome. Only ledger results count as evidence of skill.
3. **Baselines first.** Every model must beat naive baselines (the index, the sector, the Buffett-factor portfolio) out-of-sample after costs and tax, or it is removed.
4. **Count every trial.** Every backtest is registered, including failures, and statistical significance is deflated by the number of trials.
5. **Costs, taxes and liquidity are not optional.** Every simulation pays securities transaction tax, stamp duty, exchange and regulatory fees, GST, slippage, market impact and tax, and respects price bands and liquidity.
6. **Survive first.** Hard limits live in a deterministic Risk Kernel that no model, agent or hurried human can silently override.
7. **Primary sources beat secondary sources.** Exchange filings outrank company websites, which outrank regulators' summaries, which outrank news, which outranks social media.
8. **Numbers come from databases; words come from language models.** LLMs read, extract, reason and explain. They never invent a number, and their text never directly triggers an order.
9. **Every claim is cited.** Every insight links to its source documents with timestamps, page numbers and calculation versions.
10. **Compliance by design.** SEBI's algorithmic-trading framework, data licences, tax law and insider-trading rules are encoded as tests, not remembered.
11. **Autonomy is earned, bounded and reversible.** SANJAYA places its own orders only at the autonomy level its record has earned (8.6), always inside the constitution and the kernel, always under a kill switch, and it steps down automatically when a brake trips.
12. **Improve only through the gate.** The system may invent and test ideas all day, but only ideas that pass the Validation Gauntlet touch capital.
13. **Integrate, then improve, with evidence.** Use the best open-source work instead of rebuilding it. Every integrated component enters as a challenger, keeps its outputs on the ledger, and gains influence only by beating the incumbent in the Proving Ground.
14. **No unreviewed code near money.** Upstream code is pinned, read, tested, licence-checked and sandboxed. Only the execution service holds broker sessions, and no language model ever holds a tool that can place an order.
15. **Speed where it pays, patience everywhere else.** SANJAYA competes on reading speed (filings and red flags) and on patience (waiting for prices, holding for years), never on tick-level latency.

### D. Changing the constitution (4.5)

- Only you can amend the constitution or the mandate, through SANJAYA's own interface with your second factor. Never through a chat, a skill, an MCP tool or an agent.
- An amendment that loosens a rule, such as allowing short-term trading or derivatives, needs a written reason, a Time Machine backtest of its effect, a pre-registered trial in the Research Lab and a cooling-off period of 30 days. An amendment that tightens a rule takes effect at once.
- Every version of the constitution and the mandate is hash-chained in the ledger, so every past decision can be judged against the rules in force when it was made.

### E. The Earned Expansion Charter: prudence limits that grow with evidence (26.6)

| Limit | Starts at | Can grow to | Evidence for each step |
|---|---|---|---|
| Single position, at cost | 15% | 20%, then 25% | Five years of calibrated forecasts for that type of business (Competence Map); permanent-loss probability below the mandate's threshold; a simulator run showing the portfolio survives the holding's failure; your signature |
| Circle of competence | Business types with a validated E12 model | Any type whose model passes G6 | Automatic entry at starter size; larger sizes follow the Competence Map's record |
| Universe | The Nifty 500 | Smaller companies, one liquidity tier at a time (6.5) | The execution record in the previous tier: slippage and fill rates within the cost model |
| Capital under autonomy | The A3 ramp of 25%, 50% and 100% (8.6) | The capital you choose to commit | Always your decision |
| Divisions | Five (Chapter 14) | New divisions, such as global compounders (below) | A research-only period, a pre-registered gauntlet, tax and legal review, and a constitutional amendment |

### F. The Risk Kernel: 19 hard limits (15.4)

| Limit | Default |
|---|---|
| Single company | At most 15% of capital at cost; a holding that grows above 25% is trimmed back to 20% |
| Per division | Value: 2% per company. Workouts: 5% per situation. Buffett factor: 4% per company |
| Sector | At most 35% |
| One business group | At most 20% |
| Small caps (outside the top 250 by market value) | 30% in total |
| Micro caps (outside the top 500) | 10% in total, value division only |
| Liquidity | A position must be exitable within 5 days at 10% of 20-day median traded value |
| Constitution | No purchase without a thesis card, an eligible company and a price at or below its buy-below price; no sale for price alone |
| Gross exposure | At most 100% of capital: no leverage, no margin trading facility, no short sales |
| Derivatives | None |
| Turnover | Compounders under 20% a year; the factor division within its rebalance budget |
| Daily deployment | New purchases at most 5% of capital a day, under the panic protocol too |
| Unexplained loss | If the portfolio falls more than 3 percentage points further than its beta-adjusted benchmark in one day, new orders freeze until reconciliation and a news check explain why |
| Drawdown brakes | Relative: trailing the Nifty 500 TRI by more than 15 percentage points over 12 months drops autonomy one level pending your review. Absolute: a 30% fall from the portfolio's peak triggers a written review and drops autonomy one level. Neither ever forces a sale |
| Veto flags | Forensic red flags, ASM stage 2 or higher, GSM, trade-for-trade series, suspension, pledge invocations, promoter pledges above 10% |
| Order sanity | Limit prices within bands; no purchase within 2% of a price band; notional caps per order and per day; at most 2 orders a second (far below SEBI's 10-per-second threshold); a daily order cap |
| Notice sanity | No order without a delivered notice wherever a veto window applies (16.8) |
| Data sanity | A stale critical feed or a failed reconciliation freezes trading |
| Model sanity | Disagreement between valuation methods above a threshold widens the required margin of safety; an unexplained jump in a valuation holds orders in that company |

### G. Position sizing (15.3), division limits (15.7) and the panic protocol (15.8)

| Conviction grade | Evidence required | Target size at cost | Built in |
|---|---|---|---|
| A | Wide moat, management grade A, margin of safety of at least 35% | 10–15% of capital | Three tranches |
| B | Wide or narrow moat, management grade A or B, margin of safety of at least 25% | 5–10% | Three tranches |
| C | A starter position while evidence accumulates | 2–4% | One or two tranches |

| Division | Position rule | Entry rule | Exit rule | Review trigger |
|---|---|---|---|---|
| Compounders | At most 15% at cost; trimmed above 25% | Buy-below price; thesis card; an odds card that is not unfavourable | X1–X5 only | A thesis check every quarter; trailing the factor division by 3 points a year over five years |
| Value | At most 2% per company; at least 15 names once live | 40% margin of safety; the balance-sheet test; a favourable odds card | Central value, three years, or a forensic flag | Trailing the Nifty 500 TRI by 10 points over two years |
| Workouts | At most 5% per situation; a failed deal costs at most 1% | A favourable workout card; at least 15% a year expected after tax | Completion, or the card's rule if the deal breaks | Two failed deals in a year |
| Buffett factor | At most 4% per company | The rules only; no discretion | The rules only | Tracking error outside its validated range |
| Reserve | Dry powder between 5% and 40% | Not applicable | Deployed by the allocator or the panic protocol | Dry powder above 40% for two quarters: a written note |

| Stage | Trigger | Dry powder that may be deployed | Daily cap |
|---|---|---|---|
| 1 | The Nifty 500 TRI 10% below its high | Up to 25% of dry powder | 5% of capital |
| 2 | 20% below its high, or market valuation in the cheapest fifth of its 20-year range | Up to a further 35% | 5% of capital |
| 3 | 30% or more below its high | The rest of the dry powder, then index parking | 5% of capital |

### H. The veto window (16.8)

| Decision | At A2 | At A3 |
|---|---|---|
| Routine: a tranche at a pre-computed buy-below price, a factor rebalance, a change to the standing-order book, a concentration trim, a workout entry within its card | A 30-minute window during market hours; decisions after 14:30 wait for the next session | No window: executes, then notifies |
| Big: the first purchase of a company, the full exit of a compounder, any order above 5% of capital | Overnight: announced after the close, executed in the next session | Overnight |
| Panic-protocol tranche (15.8) | A 30-minute window | No window, within the daily cap |
| Protective: cancelling standing orders, freezing purchases in a company | None: immediate | None: immediate |

### I. Compliance by design (16.6), and what applies if the owner ever shares or publishes (16.10)

| Area | Rule (summary) | How SANJAYA complies |
|---|---|---|
| Retail algorithmic trading | SEBI's February 2025 framework and exchange standards; in force for all brokers from 1 April 2026 | Broker API only, static IP, algo-ID tagging, at most 2 orders a second, a daily two-factor login by you, full logs |
| Advice and research for others | Selling recommendations, signals or model portfolios to others requires registration as a SEBI research analyst or investment adviser; providers of "black-box" algos must be registered research analysts | Personal use only. Nothing is published or sold without registration and legal advice |
| Performance claims | PaRRVA verifies past risk-return claims of advisers, research analysts and algo providers; live since 4 May 2026, with CARE Ratings as the verification agency and NSE as the data centre (Angel One, SEBI circular) | The hash-chained ledger produces verifiable records; no unverified public claims |
| Use of AI | SEBI's June 2025 consultation paper on responsible AI and its November 2026 statements point to rules on disclosure, accountability, human oversight and kill switches (Business Standard, YourStory) | A deterministic decision engine, a kill switch, a veto window, your daily login, audit logs and model documentation; you own the mandate |
| Insider trading | SEBI's insider-trading regulations prohibit trading on unpublished price-sensitive information | Public sources only; tips are never accepted or ingested; every source is logged |
| Market abuse | SEBI's fraudulent and unfair trade practices regulations | No spoofing or layering, no coordinated trading, no participation in pump groups |
| Data licensing | Exchange terms and data policies; broker API terms | Licensed sources only; no redistribution |
| Privacy | Digital Personal Data Protection Act, 2023 (if other people's data is ever held) | Single-user by default |
| Record keeping | Orders, decisions and tax records | Immutable audit log, kept at least 8 years |

| What you want to do | What applies |
|---|---|
| Teach or post market education | Education may use only price data at least three months old, and registered entities may not associate with unregistered finfluencers (Business Standard, January 2025, Business Standard, December 2025) |
| Share recommendations, signals or model portfolios | Registration as a research analyst or investment adviser (Chapter 24) |
| Offer an algorithm to other people | A black-box algorithm needs research-analyst registration and empanelment with the exchanges as an algo provider; brokers onboard only empanelled providers (NSE's list) |
| Show past performance | PaRRVA verification. NISM reports that advisers, analysts and algo providers showing past performance had to enrol by 3 August 2026, and that from 3 May 2028 only PaRRVA-verified figures may be shown; confirm against the SEBI circular (NISM) |

### J. Architecture: eight layers (8.2), the knowledge graph (8.4) and where components sit (8.7)

| Layer | Responsibility | Key components | Phase |
|---|---|---|---|
| L1 Sensors | Fetch data from licensed and official sources; keep raw copies forever | Connectors per source, scheduler, raw object store with checksums, source registry | 0–2 |
| L2 Knowledge | One trustworthy, time-aware memory | Time Machine (bitemporal facts), security master, knowledge graph, document store with embeddings, feature store | 0–2 |
| L3 Perception | Turn raw facts into understanding | Twelve engines: security master, fundamental, forensic, big players, current affairs, documents, quant, nowcasting, narrative, tape and microstructure, odds, intrinsic value and moat | 1–5 |
| L4 Prediction | Produce calibrated, testable forecasts | Signal library, event library, model zoo, ensemble, regime engine, research lab | 3–5 |
| L5 Deliberation | Reason across evidence like an investment committee | The owner's committee with Buffett-style lenses, integrated open-source agent pipelines, red team, thesis cards | 3–5 |
| L6 Decision | Turn valuations and forecasts into a safe portfolio | The constitution in code, divisions, the capital allocator, the factor optimiser, the Risk Kernel, the panic protocol, stress tests, the tax engine | 3–4 |
| L7 Action | Communicate and execute | Briefs, alerts, decision notices and the veto window, skill pack and MCP interface, daily login, order management, standing orders, broker adapters, reconciliation | 2–6 |
| L8 Learning and governance | Keep everything honest | Prediction ledger, scoring, gauntlet, Proving Ground, owner's letter, monitoring, audit log, post-mortems | 3 onward |

| Node types | Edge types (each with weight, valid dates, source document and confidence) |
|---|---|
| Company, security (ISIN), business group, person (promoter, director, key manager), investor (FPI, fund scheme, insurer, individual), sector, product or commodity, country or region, policy or scheme, regulator, event, document | OWNS (percentage), CONTROLS, PART_OF_GROUP, DIRECTOR_OF, AUDITED_BY, SUPPLIES or CUSTOMER_OF, COMPETES_WITH, PRODUCES, CONSUMES (input with cost share), SELLS_TO_REGION (revenue share), REGULATED_BY, BENEFITS_FROM or HURT_BY (policy), PLEDGED_TO, RELATED_PARTY_TXN (amount), RATED_BY, MENTIONED_IN |

| Component | Layer | Reads | Produces |
|---|---|---|---|
| Session calendar and cost tables | L2 Knowledge | Exchange and SEBI circulars, curated by hand with source links | The rules and costs in force on any date |
| Tape and microstructure engine (E10) | L3 Perception | Broker websockets, licensed intraday data | Liquidity and execution features |
| Odds Engine (E11) | L3 and L4 | Time Machine analogs, models, the ledger | An odds card for every proposed decision |
| Intrinsic Value and Moat Engine (E12) | L3 and L4 | Point-in-time financials, annual reports, the forensic radar, the Say-Do Ledger | Value cards, moat forecasts, buy-below prices, the wish list |
| Playbook Library | L4 Prediction | Engines, signal and event libraries | Versioned, pre-registered hypotheses |
| Integrated upstream pipelines | L5 Deliberation | Read-only service APIs, through adapters | Challenger research and forecasts, ledgered |
| Divisions and the capital allocator | L6 Decision | Value, odds and workout cards; factor ranks | Decisions for the Risk Kernel |
| Panic protocol | L6 Decision | Market drawdown and valuation, the wish list | Pre-committed deployment stages |
| Veto window, notifier and login manager | L7 Action | Kernel-approved decisions; your responses | Notices, vetoes, the daily broker session |
| Standing-order book | L7 Action | The wish list, red flags, the broker's GTT book | Broker-held buy-below orders, reconciled twice a day |
| Skill pack and MCP server | L7 Action | Read-only service APIs | Answers, briefs and review requests, never orders |
| Proving Ground | L8 Learning | Time Machine replays and live feeds | Contestant ledgers and quarterly scorecards |

### K. The twelve engines (Chapter 10)

- **E1. Security Master and Corporate Actions.** **Purpose.** One truth about what each security is, on each date.
- **E2. Fundamental, Quality and Valuation Engine.** **Purpose.** Answer "is this a good business, is it financially sound, and what is the price implying?" for every listed company, as of any date.
- **E3. Forensic and Governance Radar.** **Purpose.** Spot trouble early.
- **E4. Big Players (Smart-Money) Engine.** **Purpose.** Follow the money that matters, and learn whose money is actually smart.
- **E5. Current Affairs and Macro Engine.** **Ingestion.** Exchange announcements, regulator and government releases, licensed news, GDELT and global wires; near-duplicate removal and story threading so one event is counted once.
- **E6. Document Intelligence Engine.** **Parsing.** PDF, HTML and XBRL; OCR for scanned filings; table extraction; section segmentation (management discussion, auditor's report, notes, related-party schedules).
- **E7. Quant and Technical Engine.** **Feature library.** About 300 point-in-time features: returns over 1 day to 12 months; 12-minus-1-month momentum; industry momentum; residual momentum against market and sector; short-term reversal; distance from the 52-week high; realised, downside and idiosyncratic volatility; beta; skewness; liquidity (Amihud illiquidity, turnover, traded value); delivery percentage; volume shocks; gap statistics; circuit-hit history; calendar effects; plus features imported from the other engines.
- **E8. Alternative-Data Nowcasting Engine.** **Purpose.** Estimate results before they are published.
- **E9. Narrative, Sentiment and Froth Engine.** **Theme detection.** Topic clustering across news, filings and social media; theme membership by company through the knowledge graph (for example: defence, railways, electronics manufacturing, data centres, quick commerce).
- **E10. Tape and Microstructure Engine.** **Purpose.** Know the state of trading in every liquid stock, minute by minute: how wide, how deep, how active and how one-sided the market is, and how today compares with a normal day at the same time.
- **E11. The Odds Engine.** **Purpose.** Before any money is at risk, answer one question for every proposed decision: given everything knowable now, what are the odds, and what is the expected return after all costs and tax?
- **E12. The Intrinsic Value and Moat Engine.** **Purpose.** Answer Buffett's questions for every eligible company, as of any date: is this a business SANJAYA understands, is it protected, are its managers able and honest, what is it worth to an owner, and at what price is it a bargain?

### L. The daily operating cycle (8.5) and the investing day (14.9)

| Time | What happens |
|---|---|
| 06:00 | Global wrap: US and European closes, Asian open, GIFT Nifty, crude, dollar, US yields, overnight news, US-listed Indian ADRs |
| 07:30 | Overnight filings and news processed; world-state diff computed; risk checks on open positions |
| 08:15 | **Pre-market brief** delivered: what changed, impact map, today's calendar, portfolio exposures, overnight decisions and their veto deadlines |
| 08:30 | **Login prompt**: you sign in to the broker with two-factor authentication and the day's session opens (16.8) |
| 09:00–09:15 | Pre-open auction observed; no orders |
| 09:15–15:30 | Market hours: filings triaged within seconds; red flags cancel standing orders at once; anomaly detection (large moves without news); the panic protocol watches the market; decided orders worked with limit prices and volume caps; live risk monitoring |
| 15:30–16:00 | Close and post-close session |
| 16:00–20:30 | End-of-day data (prices, delivery, provisional flows, bulk and block deals, participant open interest), results flood in earnings season, features, model scoring, ledger resolution, committee reviews, valuations and buy-below prices refreshed, the standing-order book updated, next-day decisions announced with their veto windows |
| 21:00 | **End-of-day report** |
| Night | Batch AI jobs (annual reports, transcripts), research lab, backups |
| Weekly | Strategy health review, research digest, drift report |
| Monthly and quarterly | Macro releases, fund portfolio data, rebalancing, retraining, governance review |

| Time | What happens |
|---|---|
| 07:30 | `sanjaya-doctor`: data freshness, reconciliations, the hash chain and the standing-order book |
| 08:15 | Pre-market brief, including overnight decisions and their veto deadlines |
| 08:30 | Login prompt: you sign in to the broker with two-factor authentication, and the day's session opens (16.8) |
| 09:15–15:30 | Filings triaged within seconds; a red flag cancels standing orders in that company at once; the panic protocol watches the market; tranche orders worked with limit prices and volume caps |
| 15:30–15:45 | Closing auction: tranche and rebalance orders in covered stocks, when the auction is expected to be cheaper |
| 16:30 | Reconciliation with the broker, the contract notes and the standing-order book |
| 17:00–20:30 | Valuations refreshed; the wish list and buy-below prices updated; the capital allocator's plan for the next session; new decisions announced with their veto windows |
| 21:00 | End-of-day report |
| Each quarter | Thesis checks after results; the owner's letter |
| Each year | Deep reviews as annual reports arrive; the annual letter; a review of the mandate with you |

### M. The five divisions (14.1) and their lifecycle (14.2)

| Division | Mandate | Capital range | Holdings | Horizon | Main playbooks | Earliest live |
|---|---|---|---|---|---|---|
| Compounders | Wonderful businesses at fair or better prices, held for years | 50–80% once built | 8–20 | Three years or more; ideally indefinitely | Q1–Q8; exits X1–X5 | Month 9, with a veto window (A2) |
| Value | Graham-style bargains with balance-sheet safety, bought as a basket | 0–15% | 15–30, at most 2% each | One to three years | V1–V6; exit X7 | Month 9 (A2) |
| Workouts | Special situations with a dated, documented payoff | 0–20% | 0–8, at most 5% each | Weeks to 18 months | W1–W7; exit X6 | Month 12, after situations run on paper |
| Buffett factor | A rules-based portfolio of quality, value and low beta | 0–30% | 30–50, at most 4% each | Rebalanced quarterly | S1–S5 | Month 9 (A2) |
| Reserve | Dry powder for panics, and index parking for idle money | Dry powder 5–40%; any excess parked in an index ETF | Liquid or overnight-rate ETFs; a Nifty 50 or Nifty 500 index ETF | Until deployed | M1–M5 | Month 9 (A2) |

| Stage | Entry test | Capital | Demotion |
|---|---|---|---|
| Research | Playbooks pre-registered (G0) and passing G1–G6 with the division's thresholds (17.7) | None | A playbook that fails is retired, with a post-mortem |
| Autonomous paper (A1) | Validated playbooks running end to end on paper, standing orders and panic drills included (G7) | None | Operational errors, or results outside tolerance, send it back to research |
| Pilot (A2) | 8 clean weeks at A1, and your signature | At most 10% of intended capital, every order under a veto window | Any kernel breach, reconciliation error or unexplained order returns it to A1 |
| Live (A3) | One clean quarter at A2, and your signature | 25% of intended capital | The brakes of 15.4 |
| Scaled | Each further clean quarter | 50%, then 100% | The same brakes |

### N. The playbook library: 38 playbooks (7.2 to 7.7) and the information playbooks (7.8)

**Family Q: compounders**

| ID | Playbook | Trigger and logic | Division | Horizon |
|---|---|---|---|---|
| Q1 | Wonderful business at a fair price | The card above: a long record of high ROCE and growth, clean governance, price at or below the buy-below price | Compounders | Years |
| Q2 | Temporary problem, permanent franchise | A company with a wide moat falls 30% or more on a problem judged temporary and fixable (a bad quarter, a one-off regulatory action, a product recall), with its balance sheet intact; the committee must show evidence that the moat is unaffected; margin of safety at least 35% | Compounders | Years |
| Q3 | Coffee Can entrant | A company newly passes the ten-year Coffee Can screen; it joins the wish list and is bought only at its buy-below price | Compounders | Years |
| Q4 | The owners are buying | Promoter open-market purchases, or a buyback priced below intrinsic value, in a company already on the wish list; raises the conviction grade but never triggers a purchase alone | Compounders | Years |
| Q5 | Add on weakness | An owned compounder falls below its buy-below price with its thesis intact; add a tranche, within the 15% cap at cost | Compounders | Years |
| Q6 | Reinvestment runway | High incremental ROCE combined with a high reinvestment rate, so growth is funded from retained earnings; valued with a reinvestment-adjusted DCF | Compounders | Years |
| Q7 | The leader in a sector panic | A sector-wide sell-off, for example on a regulatory scare, hits the sector leader along with its weaker peers; buy the leader at its buy-below price | Compounders | Years |
| Q8 | A quality spin-off | A demerged business with compounder characteristics, often mispriced while index funds and mandates adjust; bought after its first results as a listed company, at its buy-below price | Compounders | Years |

**Family V: value bargains**

| ID | Playbook | Trigger and logic | Division | Horizon |
|---|---|---|---|---|
| V1 | Net-net | Price below net current asset value (current assets minus all liabilities), positive operating cash flow, no governance flags; bought as part of a basket | Value | One to three years |
| V2 | Defensive Graham | Benjamin Graham's defensive criteria adapted to India: adequate size, financial strength, earnings stability, a dividend record, growth, and P/E times P/B of at most 22.5 | Value | One to three years |
| V3 | Cheap and improving | Book-to-market in the top fifth with a Piotroski F-score of 8 or 9 (Piotroski, *Journal of Accounting Research*, 2000; doi) | Value | One to two years |
| V4 | Holding-company discount | A listed holding company at a deep discount to the market value of its listed investments, with a dated catalyst such as a restructuring, a buyback or a merger; flagged as a frequent value trap | Value | One to three years |
| V5 | Cash above price | Net cash and liquid investments above market value, with no record of wasting cash | Value | One to three years |
| V6 | Cyclical at the trough | A cyclical leader priced below replacement cost or below mid-cycle earnings power, with a balance sheet strong enough to survive the trough | Value | Two to three years |

**Family W: workouts**

| ID | Playbook | Trigger and logic | Division | Horizon |
|---|---|---|---|---|
| W1 | Open offers | A SAST open offer priced above the market; the payoff depends on the acceptance ratio, and unaccepted shares carry price risk after the offer closes | Workouts | Weeks to months |
| W2 | Delisting offers | A promoter's offer to delist; the payoff depends on the price discovered or fixed and on the chance that the offer fails and the price falls back | Workouts | Months |
| W3 | Tender buybacks | Buyback price against the market price and the expected acceptance ratio, including the portion reserved for small shareholders, under the tax treatment in force (16.4) | Workouts | To the record date and acceptance |
| W4 | Mergers and schemes | Approved schemes of arrangement with a fixed swap ratio; the spread against the probability and timing of completion | Workouts | Months |
| W5 | Demergers | The parent priced below the sum of its parts ahead of a demerger with a dated record date | Workouts | Months |
| W6 | Rights issues | Rights entitlements, or deep-discount rights issues of companies on the wish list, priced below the value of subscribing | Workouts | Weeks |
| W7 | Asset sales and capital returns | Announced asset sales followed by special dividends or capital reductions with dated payouts | Workouts | Months |

**Family S: the Buffett factor**

| ID | Playbook | Trigger and logic | Division | Horizon |
|---|---|---|---|---|
| S1 | Quality minus junk | Rank on profitability, growth, safety and payout (Asness, Frazzini and Pedersen, *Review of Accounting Studies*, 2019; doi) | Buffett factor | Quarterly rebalance |
| S2 | Low beta | Prefer low-beta stocks (Frazzini and Pedersen, *Journal of Financial Economics*, 2014; doi); used without the leverage that the original factor assumes | Buffett factor | Quarterly rebalance |
| S3 | Value composite | Earnings yield, owner-earnings yield, cash-flow yield and book-to-market | Buffett factor | Quarterly rebalance |
| S4 | Gross profitability | Gross profit to assets (Novy-Marx, *Journal of Financial Economics*, 2013; doi) | Buffett factor | Quarterly rebalance |
| S5 | The combined portfolio | S1 to S4 combined into 30 to 50 holdings in tiers T1 to T3, with turnover limits; also the challenger to the compounders division | Buffett factor | Quarterly rebalance |

**Family M: Mr. Market**

| ID | Playbook | Trigger and logic | Division | Horizon |
|---|---|---|---|---|
| M1 | Market-wide panic | The stages of the panic protocol (15.8): dry powder deployed into the wish list as the market falls | Reserve to compounders and value | Years |
| M2 | Sector panic | A whole sector falls 30% or more from its peak on news judged not to be permanent for its leaders; feeds Q7 | Reserve to compounders | Years |
| M3 | Small-cap capitulation | The small-cap index falls 35% or more from its peak with a washout in breadth; value-basket buys and compounder adds in T2 and T3 | Reserve to value and compounders | Years |
| M4 | Froth brake | Market valuation in the top tenth of its 20-year range together with froth signals from E9: the required margin of safety rises by 5 points, dry powder builds, and X3 trims are reviewed | All divisions | Months |
| M5 | Forced sellers | Large block sales, index exclusions, lock-in expiries or fund redemptions push a wish-list company below its buy-below price; standing orders catch it | Reserve to compounders | Years |

**Family X: exits**

| ID | Playbook | Trigger and logic | Division | Horizon |
|---|---|---|---|---|
| X1 | Thesis break | The moat erodes (ROCE below the hurdle for two years with no credible recovery plan), management integrity fails, capital is misallocated (for example, a large unrelated acquisition), or a falsifier on the thesis card triggers | Compounders | Immediate review |
| X2 | Forensic exit | A red flag from the governance radar, such as an auditor resigning with concerns, fraud allegations or a pledge invocation: standing orders are cancelled and buying frozen at once, and the exit follows the veto rules (16.8) | All | Immediate |
| X3 | Gross overvaluation | Price above twice conservative intrinsic value, or an expected five-year return below the 10-year government bond yield: trim, with the tax engine choosing lots | Compounders | Weeks |
| X4 | A better use of the money | Sell one holding to buy another only if the new one's expected after-tax return is at least 5 percentage points a year higher, after switching costs and tax | Compounders | Weeks |
| X5 | Concentration trim | A holding above 25% of capital is trimmed back to 20% | Compounders | Days |
| X6 | Workout resolved | Exit on completion, or by the card's pre-set rule if the deal breaks | Workouts | Per card |
| X7 | Value realised | A value holding reaches central intrinsic value, or three years pass without convergence | Value | Days to weeks |

| Version 2 IDs | What they do now |
|---|---|
| A1, A3, A6, A7 (earnings drift, guidance, order inflows, nowcast beats) | Update earnings power and thesis cards; scored as forecasts of the next results |
| A4, A5 (margin inflections, credible managements) | Inputs to moat and management grades |
| A8, B4, C3, C4, C5 (accounting alarms, pledge stress, rating changes, key-person exits, related-party creep) | Forensic flags; may trigger X2 |
| B1, B2, B9, B10 (index changes, lock-in expiries, supply overhangs, passive flows) | The supply calendar: execution timing and M5 opportunities |
| B3, B5, B6, B7 (promoter buying, proven big buyers, fund accumulation, foreign-investor exhaustion) | Ownership signals: conviction inputs (Q4) and the big-investor tracker |
| B8, C1, C2, C7 (tender buybacks, demergers, open offers and delistings, mergers) | Became workouts W1 to W5 and the spin-off playbook Q8 |
| C6 (capacity commissioning) | An input to earnings power |
| D1–D8, E1–E6 (policy, macro, global markets and commodities) | Exposures for valuation, stress tests (15.5) and Mr. Market context |

### O. Prediction: targets (11.1) and the model zoo (11.3)

| Target | Horizon | Why this target | Main metrics |
|---|---|---|---|
| **Cross-sectional excess-return rank** (against the Nifty 500 and the sector) | 1, 3, 6 and 12 months | The most reliably predictable quantity in equities; robust to market direction | Rank IC, ICIR, top-minus-bottom spread |
| **Earnings surprise** (sign and size) | Next result | Nowcasting and text carry real information here | AUC, Brier score |
| **Event reaction** (cumulative abnormal return) | 1 to 60 days | Feeds the event-driven sleeve | Abnormal return t-statistics, hit rate |
| **Volatility and drawdown risk** | 1 to 3 months | Far more predictable than returns; drives position sizing | QLIKE loss, calibration |
| **Distress and fraud probability** | 12 months | Avoiding blow-ups | AUC, precision among the top-ranked |
| **Regime probabilities** | Weeks to months | Allocation across sleeves and risk budget | Log loss |

| Model | Role | Used for | Honest expectation |
|---|---|---|---|
| Naive baselines (zero, market, sector, momentum only) | Reference | Everything | Every other model must beat them |
| Ridge, elastic net, logistic regression | Interpretable baseline | Ranks, surprises | Often surprisingly strong; always kept |
| **LightGBM, XGBoost, CatBoost** (regression and LambdaRank ranking) | **Primary workhorse** | Ranks, surprises, distress | Best value for effort; tree models and neural nets beat linear models in the landmark study by Gu, Kelly and Xiu (2020) |
| Random forest | Robustness check | Ranks | A stable second opinion |
| Small, regularised neural network | Non-linear cross-section | Ranks | Ensemble member |
| LSTM and GRU | Encoders over feature histories, not raw prices | Regimes, volatility | Kept only if they beat trees out-of-sample |
| Temporal Fusion Transformer | Multi-horizon with known future inputs (calendar, scheduled events) | Volatility, nowcasts | Experiment |
| Cross-sectional transformers (stocks attend to each other) | Relational ranking | Ranks | Phase 5 experiment |
| Graph neural networks over the knowledge graph | Economic links, lead-lag | Ranks, shock propagation | Phase 5; grounded in customer-supplier research |
| Time-series foundation models (Chronos-2, TimesFM 2.5, Moirai 2, Kronos) | Zero-shot baselines; nowcasting smooth series | Macro and sector nowcasts | Weak on returns: negative out-of-sample R² off the shelf (arXiv 2511.18578); Kronos forecasts too dispersed on index futures (arXiv 2611.12141) |
| LLM-derived features | Text to structured features | Surprises, events | Only under the look-ahead defences of Chapter 12.5 |
| Stacking and Bayesian model averaging | Ensemble | Everything | Weights come from ledger performance |
| Conformal prediction | Calibrated intervals | Everything | Coverage guarantees under mild assumptions |
| Isotonic or Platt calibration | Probability calibration | Classifiers | Required before any probability is shown to you |

### P. Language models and agents: division of labour (12.1), cost (12.2), defences against look-ahead (12.5), the owner's committee (12.4) and the agent organisation (12.8)

| LLMs do | LLMs never |
|---|---|
| Read and triage every filing, transcript, annual report and article | Produce price forecasts directly |
| Extract structured facts with citations | Invent or alter a number |
| Classify events, link entities, summarise, translate | Place orders or change risk limits |
| Debate theses, red-team them, write explanations | See data from after the as-of date (the Time Machine enforces this) |
| Propose research hypotheses and write code in a sandbox | Promote their own ideas past the gauntlet |

| Workload | Assumed volume | All on Opus 5.5 | Routed option |
|---|---|---|---|
| Real-time triage of exchange filings (after removing routine filings and NSE/BSE duplicates) | 2,000 a day; 1,500 tokens in, 300 out | About $720 | About $18 on Haiku 5.5 |
| News triage (after de-duplication) | 3,000 articles a day; 800 in, 200 out | About $650 | About $16 on Haiku 5.5 |
| Earnings-call transcripts and presentations (Batch API) | About 2,500 a quarter; 20,000 in, 3,000 out | About $58 | Same (Opus 5.5) |
| Annual reports, targeted sections (Batch API) | About 4,000 a year; 60,000 in, 5,000 out | About $57 average (about three times higher in AGM season) | Same |
| AI committee deep dives (mostly cached context) | 40 a month | About $40 to $60 | Same |
| Ask SANJAYA (interactive) | Varies | About $20 to $60 | Same |
| Research lab | Capped budget | $50 to $150 | Same |
| **Total** |  | **About $1,700 a month** | **About $340 a month** |

A language model trained on data up to some date has "read the future" relative to any earlier backtest. Recent research shows this inflates historical results badly (arXiv 2611.22177; Look-Ahead-Bench, arXiv 2601.13770; a critical review of LLM trading-agent backtests, arXiv 2611.24133). SANJAYA uses five defences:

1. **Forward-only evidence.** An LLM-based signal counts from the day its predictions start entering the ledger, the design used by the real-time study in arXiv 2601.11958.
2. **Post-cutoff testing.** Historical tests only on periods after the model's training cutoff.
3. **Anonymisation.** Backtests mask company names, dates and identifying figures where possible, as in rta-bench.
4. **Time-locked models.** For long historical text studies, chronologically consistent models trained only on text available before each cutoff (ChronoGPT and ChronoBERT; instruction-tuned versions in arXiv 2510.11677).
5. **Canary tests.** Ask the model about facts from after the test period; if it knows them, the test is contaminated. Models are often wrong about what they know (arXiv 2611.06808), so this is measured, not assumed.

| Role | Mandate |
|---|---|
| Owner lens (Buffett-inspired) | Is this a wonderful business: moat, management, owner earnings and price, in that order? |
| Inversion lens (Munger-inspired) | How could this investment fail? What would a sceptic see? Which mistakes are we likely to make? |
| Bargain lens (Graham-inspired) | Balance-sheet safety, earnings power, net assets and margin of safety |
| Scuttlebutt lens (Fisher-inspired) | Growth runway and management quality from transcripts, customers, suppliers and competitors |
| Coffee Can lens (Mukherjea-inspired) | Ten years of consistency in growth and returns on capital |
| Forensic accountant | Accounting quality and governance red flags |
| Sector specialist | Industry structure, competition and cycle position |
| Integrated pipelines | Views from the TradingAgents, ai-hedge-fund and FinRobot integrations (3.1), entered as challengers |
| Bull advocate and bear advocate | The strongest honest case on each side |
| Red team | Hunts for errors, leakage, missing risks and wishful thinking |
| Chair | Synthesises and writes the thesis card |

| Role | Count | Job | Built on | Scored on |
|---|---|---|---|---|
| Division heads | 4 | Assemble each division's candidates from validated playbooks; never invent a playbook live | SANJAYA | The division's forecasts and the calibration of its cards |
| Sector analysts | About 12 | Keep every company's Stock 360 and thesis card current; read every filing in the sector | SANJAYA, with FinRobot drafts | Forecasts of results against thesis cards |
| Annual-report readers | As needed | Read each annual report when filed, compare it with last year's, and update owner earnings, moat evidence and the Say-Do Ledger | docling, FinRobot's document agents | Audited extraction accuracy; moat forecasts |
| Investor lenses | 5 | The owner, inversion, bargain, scuttlebutt and Coffee Can views of every candidate (12.4) | SANJAYA | Forward accuracy of each lens's rankings |
| Challenger pipelines | 3 | Independent research on the same candidates | TradingAgents, ai-hedge-fund and FinRobot integrations | Their ledgered views, in the Proving Ground |
| Bull and bear researchers | 2 per decision | The strongest honest case on each side, stated as checkable claims | SANJAYA | Whether their key claims prove true |
| Red team | 1 | Hunts for leakage, data errors, injected text and wishful thinking | SANJAYA | Problems found that later proved real |
| Risk explainer | 1 | Explains Risk Kernel and veto-window decisions in plain language; cannot change them | SANJAYA | Your ratings of clarity |
| Letter writer | 1 | Drafts the owner's letter from the ledger: results, decisions, mistakes and plans | SANJAYA | Your ratings; factual accuracy against the ledger |
| Chief investment agent | 1 | Combines the votes, weighted by Brier skill, into the committee view | SANJAYA | Calibration of the combined view |

### Q. The 40 skills (13.2), workflows (13.4) and the read-only MCP server (13.5)

| Stage | Skill | What it does |
|---|---|---|
| Daily rhythm | `sanjaya-premarket` | The 08:15 brief: overnight changes, impact on holdings and the wish list, calendar, decisions and veto deadlines |
| Daily rhythm | `sanjaya-mrmarket` | Market temperature: valuation percentiles, breadth, fear and froth, and the panic-protocol stage |
| Daily rhythm | `sanjaya-calendar` | Results, annual general meetings, record dates, tender windows, lock-in expiries, index and policy dates |
| Daily rhythm | `sanjaya-eod` | End-of-day report: orders, fills, the standing-order book, P&L, ledger resolutions, tomorrow's plan |
| Daily rhythm | `sanjaya-weekly` | The weekly note: what SANJAYA did and did not do, and why |
| Research | `sanjaya-stock360` | Everything about one company as of any date, with citations |
| Research | `sanjaya-forensic` | Accounting quality, governance and related-party red flags |
| Research | `sanjaya-valuation` | The E12 value card: owner earnings, value ranges, reverse DCF, buy-below price |
| Research | `sanjaya-moat` | Moat evidence, grade and the ledgered five-year ROCE forecast |
| Research | `sanjaya-management` | Say-Do score, capital-allocation record, pay against results and governance |
| Research | `sanjaya-annualreport` | Reads an annual report and compares it with last year's, line by line |
| Research | `sanjaya-results` | Results against the thesis card, the nowcast and guidance, with the Say-Do check |
| Research | `sanjaya-filings` | Triage and summary of any filing, with its impact on linked companies |
| Research | `sanjaya-sector` | Sector state: structure, cycle, valuation dispersion and policy exposure |
| Ownership and events | `sanjaya-insiders` | Promoter, director and insider trades, pledges and SAST disclosures, with reliability scores |
| Ownership and events | `sanjaya-bigplayers` | Funds, foreign investors and well-known long-term investors in shareholding disclosures, entity-resolved |
| Ownership and events | `sanjaya-event` | The impact of a news event through the knowledge graph, calibrated on analogs |
| Ownership and events | `sanjaya-macro` | Macro and policy dashboard with each company's exposures |
| Ownership and events | `sanjaya-workouts` | Open offers, delistings, tender buybacks, schemes and demergers, with workout cards and tender deadlines |
| Opportunity | `sanjaya-screen` | Point-in-time screens, including the Coffee Can and Graham screens, with forensic flags |
| Opportunity | `sanjaya-wishlist` | The wish list: buy-below prices, distance from them, and the standing-order book |
| Opportunity | `sanjaya-ask` | Open questions answered with tool calls and citations |
| Opportunity | `sanjaya-odds` | An odds card for any proposed decision |
| Decision | `sanjaya-thesis` | The thesis card: why own it, the moat, the falsifiers, the review dates |
| Decision | `sanjaya-allocate` | The capital allocator's plan, explained; `request_review` asks the engine to look at a company now |
| Decision | `sanjaya-size` | Conviction grade, tranche plan and liquidity limits |
| Decision | `sanjaya-risk` | Risk Kernel results and limit headroom, explained in plain language |
| Decision | `sanjaya-discipline` | The pre-purchase checklist (Articles 1 to 12) and the inversion questions |
| Decision | `sanjaya-alerts` | Filing, red-flag, buy-below, standing-order and panic-stage alerts |
| Portfolio and tax | `sanjaya-portfolio` | Holdings by division, exposures, limit headroom and the reserve |
| Portfolio and tax | `sanjaya-tax` | Lot-level tax cost, deferral, the yearly exemption and year-end planning |
| Portfolio and tax | `sanjaya-journal` | A decision journal linked to ledger entries, including your vetoes |
| Portfolio and tax | `sanjaya-letter` | The quarterly and annual owner's letter, drafted from the ledger, mistakes included |
| Learning | `sanjaya-ledger` | Forecasts, outcomes and scores for any model, agent, pipeline, division or you |
| Learning | `sanjaya-postmortem` | A structured post-mortem of a resolved decision or forecast |
| Learning | `sanjaya-lab` | Propose, pre-register and run a research idea through the gauntlet |
| Learning | `sanjaya-proving` | Proving Ground standings, contestant details and season reports |
| System | `sanjaya-navigator` | Routes any request to the right skill or workflow |
| System | `sanjaya-doctor` | Health check: data freshness, reconciliations, the hash chain, limits, costs and the standing-order book |
| System | `sanjaya-autopilot` | Autonomy status: level, capital cap, pending notices, the session, the brakes; read-only |

| Workflow | When | Chain |
|---|---|---|
| `morning` | 08:00 IST | doctor, mrmarket, calendar, premarket; the login prompt at 08:30 |
| `results-day` | When a holding or wish-list company files results | filings, results, thesis, valuation, wishlist, journal |
| `annual-report` | When an annual report is filed | annualreport, moat, management, valuation, thesis |
| `nightly-allocation` | 17:00 IST | valuation, wishlist, odds, allocate, size, risk, discipline, autopilot |
| `panic` | When a panic-protocol stage triggers | mrmarket, wishlist, forensic for each candidate, allocate, autopilot |
| `weekly-review` | Saturday | weekly, ledger, postmortem, proving |
| `monthly-review` | First weekend of the month | portfolio, tax, ledger, doctor, cost report |
| `quarterly-letter` | After each results season | letter, proving, the Crown scorecard |

| Tool | Returns | Notes |
|---|---|---|
| `world_state` | Market temperature, panic stage, flows, macro, calendar and the day's top events | Accepts any past `as_of` |
| `stock_360` | Fundamentals, quality, value card, ownership, insiders, filings, red flags, Say-Do, odds history | Accepts any past `as_of` |
| `value_card` | The E12 value card and moat forecast for a company | Ledgered |
| `explain_move` | Attribution of a price move to the market, the sector, events and flows, with citations | Read-only |
| `event_impact` | Knowledge-graph propagation of an event, with analog reactions | Read-only |
| `odds` | An odds card for a proposed decision | Ledgered |
| `screen` | Results of a point-in-time screen | Read-only |
| `calendar` | Results, meetings, record dates, tender windows, lock-ins, index and policy events | Read-only |
| `wishlist` | The wish list, buy-below prices and the standing-order book | Read-only |
| `ledger_query` | Forecasts, outcomes and scores | Read-only |
| `portfolio_state` | Holdings by division, exposures, limit headroom, tax lots and the autonomy status | Read-only |
| `request_review` | Asks the decision engine to evaluate a company now, and returns its decision record | Cannot create, size, approve or send an order |

### R. Data: market (9.2), disclosures (9.3), flows (9.4), macro and policy (9.5), alternative data (9.6), news (9.7), budget tiers (9.8), session data (9.9) and long-horizon data (9.11)

| Dataset | Licensed route | Frequency | History needed | Point-in-time notes | Priority |
|---|---|---|---|---|---|
| Daily prices and volumes, all NSE and BSE equities **including delisted** | Licensed end-of-day vendor or NSE Data & Analytics historical products (broker APIs usually cover only currently listed instruments) | Daily | 20+ years | Keep raw and adjusted series; keep delisted securities and their exit prices | P0 |
| Intraday bars | Broker API (Kite Connect's ₹500 a month plan includes live and historical data; Zerodha) or an authorised vendor such as TrueData or Global Datafeeds (quote-based) | 1 minute | 2–5 years | For execution modelling, not alpha | P1 |
| Ticks and market depth | Broker websocket or authorised vendor | Real time | Days | Execution quality and anomaly detection | P2 |
| Corporate actions | Licensed vendor or exchange feed | Event | Full | Ex-date, record date, ratios, demerger cost splits | P0 |
| Security master | Exchange master files via vendor | Daily | Full | ISIN is the key; names, symbols and series change often | P0 |
| Index constituents with history | NSE Indices and BSE (licensed) | Daily | Full | Point-in-time universes | P0 |
| Price bands, surveillance stages (ASM, GSM), trade-for-trade series, F&O ban list | Exchange publications through a licensed route | Daily | As available | Tradeability filters and red flags | P0 |
| Delivery quantities | Licensed vendor | Daily | Full | Conviction and speculation proxies | P1 |
| F&O data, participant-wise open interest, India VIX | Licensed vendor | Daily | Full | Positioning and regime | P1 |
| Impact cost, lot sizes, freeze quantities | Exchange publications | Periodic | Current | Execution | P2 |

| Dataset | Route | Frequency | Notes | Priority |
|---|---|---|---|---|
| Financial results (XBRL and PDF) | Licensed corporate-announcements feed or vendor | Quarterly | `known_at` = dissemination time; standalone and consolidated; banks, NBFCs and insurers need their own templates | P0 |
| Annual reports and BRSR | Exchange filings, company websites | Annual | Notes to accounts, auditor reports, related parties, segments, subsidiaries | P1 |
| Earnings-call transcripts and investor presentations | Exchange filings (LODR Regulation 30) and company websites (Regulation 46) | Quarterly | Guidance, tone, Q&A, customers and suppliers | P1 |
| Board meetings, orders and contracts, acquisitions, management changes, auditor resignations | Exchange announcements | Real time | The primary event stream | P0 |
| Shareholding patterns | Exchange | Quarterly (within 21 days) | Promoter, FPI, DII, fund, public, holders above 1% | P0 |
| Insider (PIT) and takeover-code (SAST) disclosures, pledges | Exchange | Within about two days of the event | Promoter and insider behaviour | P0 |
| Credit-rating actions and rationales | Rating agencies' press releases | Event | Early warning, peer read-across | P1 |
| Offer documents (DRHP, RHP) | SEBI and exchanges | Event | Lock-ins, anchor investors, pre-IPO holders | P1 |
| MCA filings | MCA21 (paid per document) | Event | Charges, directors, unlisted subsidiaries | P2 |
| SEBI orders, insolvency cases, competition orders, court judgments | Regulator and court websites | Event | Governance and legal risk | P1 |

| Dataset | Route | Frequency |
|---|---|---|
| Provisional FII and DII cash-market activity | Exchange publication via licensed route | Daily |
| FPI investment data (daily; sector-wise fortnightly) | NSDL FPI Monitor | Daily, fortnightly |
| Bulk and block deals | Exchanges | Daily |
| Mutual-fund scheme portfolios and AMFI flows | AMC disclosures, AMFI | Monthly |
| Participant-wise F&O open interest | Exchange via licensed route | Daily |
| Index reviews and rebalances | NSE Indices, BSE, MSCI, FTSE Russell | Scheduled |
| Insurer and pension allocations | Disclosures, annual reports | Quarterly, annual |

| Dataset | Route | Notes |
|---|---|---|
| CPI, IIP, GDP, WPI and 2,300+ datasets | MoSPI's official API (api.mospi.gov.in) and its eSankhyiki MCP server (mcp.mospi.gov.in) | An official MCP server means SANJAYA's AI agents can query official statistics directly |
| Policy rates, liquidity, sectoral credit, forex reserves | RBI DBIE, RBI press releases | Daily to monthly |
| Fiscal accounts and Budget documents | Controller General of Accounts, indiabudget.gov.in | Monthly, annual |
| Trade data | Ministry of Commerce | Monthly |
| Government announcements | PIB releases, e-Gazette notifications, Parliament questions | Continuous |
| Monsoon and weather | IMD | Daily in season |
| Commodities | Vendor or MCX (licensed) | Brent, WTI, coal, gas, metals, edible oils, gold |
| Currency | RBI reference rate, vendor | USD/INR and others |
| Global macro and markets | FRED, Federal Reserve, BLS, BEA, ECB, China NBS | Free official sources |
| Geopolitical risk | Caldara–Iacoviello GPR index; GDELT event stream | Global and India-specific |

| Indicator | Source (check each site's terms) | Who it informs |
|---|---|---|
| Vehicle registrations by maker and state | Vahan dashboard | Auto makers, tyres, auto financiers |
| Electricity demand | Grid-India daily reports | Utilities, industrial activity |
| UPI volumes and values | NPCI | Consumption, fintech, banks |
| E-way bills | GSTN | Manufacturing and logistics |
| FASTag and toll data | NPCI | Road freight, logistics |
| Air passenger traffic | DGCA | Airlines, airports, hotels |
| Rail freight and port cargo | Ministry of Railways, Indian Ports Association | Coal, cement, steel, logistics |
| Fuel consumption | PPAC | Oil marketers, economic activity |
| Eight core industries | Office of the Economic Adviser | Cement, steel, coal, power |
| Sectoral bank credit | RBI | Banks, NBFCs |
| Property registrations | State registration portals | Real estate, housing finance |
| Search trends, app rankings, job postings, online prices | Public tools and licensed providers | Consumer companies, IT hiring, pricing power |
| Night-time lights (advanced) | Satellite data | Regional activity |

| Source | Use | Note |
|---|---|---|
| Exchange announcements | Primary, real-time company news | Highest trust tier |
| RBI, SEBI, PIB and ministry releases | Policy events | High trust |
| Licensed news APIs and wires | Broad coverage | Licence terms govern storage |
| RSS headlines | Fast metadata | Headlines and links only |
| Regional-language business news | Local companies and states | Under-exploited; LLMs read Hindi, Gujarati, Marathi, Tamil, Telugu, Bengali, Kannada and Malayalam |
| Global news and GDELT | Geopolitics, global events | Event counts and tone |
| Reddit, X, YouTube metadata | Retail attention, narratives | Official APIs only; X's API is paid |
| Telegram pump channels | Manipulation detection | **Avoid-list only** |

| Tier | Monthly cost | What it includes | Good for |
|---|---|---|---|
| **0. Bootstrap** | About ₹500 to ₹3,000 | Kite Connect (₹500 a month per app, live and historical data; the free Personal API places orders but has no market data), official government APIs, permitted disclosure routes, open research data (IIMA factors, JKP global factors) | Phases 0–3 research on daily data, if a licensed survivorship-free price history is bought once |
| **1. Professional** | About ₹10,000 to ₹50,000 (quote-based) | An authorised vendor for intraday, corporate and historical data; a licensed news API; a cloud server | Phases 4–6 |
| **2. Institutional** | Lakhs of rupees a year | CMIE Prowess (point-in-time Indian fundamentals; the data behind the IIMA factor library), Bloomberg or LSEG, direct exchange feeds | Only if commercialising, or if Tier 1 quality blocks progress |

| Data | Source | Used for | Kept |
|---|---|---|---|
| Live quotes and five-level depth | Broker websockets (the primary and second broker) | Tape engine, execution, panic-protocol monitors | Snapshots for T1 and T2 stocks |
| Minute bars | Broker historical APIs; a licensed vendor for long history | Execution research; research-only playbooks | Full history in Parquet, partitioned by day |
| Tick-by-tick data and deeper order books | Licensed exchange-data vendors, bought only if execution research earns it | Microstructure research | As the licence allows |
| Pre-open and closing-auction data | Licensed exchange data or broker feeds: indicative prices, imbalances, equilibrium | Closing-auction execution (16.7); research-only playbooks F1 and F7 | Full history |
| Block and bulk deals | Exchange reports | Big-player engine; forced-seller playbook M5 | Full history |
| Price bands, surveillance lists, F&O ban list | Daily exchange files | Risk Kernel vetoes | Full history with effective dates |

| Data | Source | Used for |
|---|---|---|
| Annual reports for 20 years, with notes, segment data, related-party schedules and auditors' reports | Exchange filings and company archives, parsed with docling | Owner earnings, moat evidence, the Say-Do Ledger, the forensic radar |
| XBRL financial statements | NSE and BSE filings, validated and extracted with Arelle | Point-in-time financials |
| Earnings-call transcripts and investor presentations | Exchange filings | Management grades, scuttlebutt evidence, guidance |
| Shareholding patterns, including named holders above 1% | Quarterly exchange filings | The big-investor tracker; promoter holdings and pledges |
| Dividends, buybacks, rights issues, open offers, delistings and schemes | Exchange filings and corporate-action data | Capital-allocation records; workout base rates |
| Government bond yields and inflation | RBI and MoSPI | The hurdle rate; real returns |
| Index valuation history (P/E, P/B, dividend yield) | Licensed index data | Mr. Market readings and the panic protocol's valuation trigger |

### S. The market intelligence map: drivers (5.1), big players (5.2), events (5.3) and the calendar (5.4)

| Layer | Main drivers | Key data | Typical horizon | How SANJAYA measures it |
|---|---|---|---|---|
| **Global** | US Fed and yields, dollar index, global risk appetite, crude and metals, China, the AI and technology cycle, emerging-market fund flows, tariffs and sanctions | Central banks, FRED, commodity feeds, GDELT, wires | Days to months | Cross-asset monitor, global regime model, foreign-flow model |
| **India macro** | Growth, inflation, RBI policy and liquidity, fiscal deficit, rupee, current account, monsoon | MoSPI API, RBI DBIE, CGA, IMD | Weeks to quarters | Macro regime, economic surprise index, nowcasts |
| **Policy and regulation** | Union Budget, GST, PLI schemes, import duties, SEBI, RBI, IRDAI, TRAI and CERC rules, court rulings, elections | PIB, e-Gazette, regulators' sites, court orders | One event to several years | Policy tracker, regulatory foresight, event studies |
| **Sector** | Input costs, pricing power, demand indicators, capacity cycles, competition, technology shifts | Monthly sector data, commodity prices, alternative data | Months to years | Sector nowcasts, input-cost exposures in the knowledge graph |
| **Company** | Earnings, guidance, order books, margins, capital expenditure, capital allocation, management quality, governance | Filings, results, transcripts, annual reports | Quarters to years | Fundamental, forensic and Say-Do engines |
| **Ownership and flows** | Foreign and domestic institutions, mutual funds, insurers, promoters, insiders, wealthy individuals, index funds, private-equity exits, IPO supply | Exchange and depository disclosures | Days to quarters | Big-players engine, supply calendar |
| **Sentiment and narrative** | Market themes, media tone, retail attention, influencer activity | News, search trends, social media | Days to months | Narrative radar, froth index |
| **Microstructure** | Momentum, reversal, volatility, liquidity, delivery percentage, circuit limits, surveillance stages | Prices, exchange lists | Days to months | Quant engine, tradeability filters |

| Player | Why they matter | Footprints SANJAYA can see (lag) | Signals to test |
|---|---|---|---|
| **Foreign portfolio investors (FPIs)** | Marginal price setters in large caps; flows are pro-cyclical and fast | Provisional FII/DII cash data (same evening); NSDL FPI data (daily, sector-wise fortnightly); participant-wise F&O open interest (daily); shareholding (quarterly) | Flow momentum and exhaustion, sector rotation, derivatives positioning extremes |
| **Mutual funds** | Steady SIP-driven buying; outsized influence in mid and small caps | AMFI monthly flows; scheme portfolios (monthly, about 10 days after month-end); shareholding | Accumulation breadth (how many schemes are adding), crowding, redemption-driven selling risk |
| **Insurers, LIC, pension money** | Very large, long-term, often contrarian | Shareholding, bulk deals, annual disclosures | Support during sell-offs, absorption of government stake sales |
| **Promoters** | The best-informed long-term owners | Takeover-code (SAST) and insider-trading (PIT) disclosures within about two days; pledges; preferential allotments and warrants; buybacks; offers for sale | Open-market buying, pledge creation or invocation, dilution patterns, creeping acquisitions |
| **Insiders (directors, key managers)** | Informed about their own company | PIT disclosures | Clusters of buying; selling ahead of bad news |
| **Wealthy individuals and well-known investors** | Some skilled, some momentum chasers | Holdings above 1% in shareholding data; bulk and block deals | Entity-resolved track records and reliability scores |
| **Private equity and pre-IPO holders** | Their exits add supply | Lock-in schedules in offer documents; block deals | Supply pressure around lock-in expiry; block-deal discounts |
| **Index and passive funds** | Mechanical and foreseeable | Index rules and rebalance announcements (Nifty semi-annual; MSCI and FTSE reviews) | Inclusion and exclusion demand relative to average daily volume |
| **Government** | Disinvestment, PSU policy | DIPAM announcements, offers for sale | Offer-for-sale discounts, PSU re-rating themes |
| **F&O participant groups (FII, proprietary, client)** | Positioning extremes | Participant-wise open interest (daily) | Contrarian inputs at extremes; regime context |
| **Operators and pump networks** | Manipulation | Exchange surveillance lists (ASM, GSM), SEBI orders, volume without news, pump chatter | **Avoid list only. Never a buy signal.** |

| Event family | Transmission channel | Typically exposed |
|---|---|---|
| Monetary (RBI, Fed) | Cost of capital, bank margins, valuation multiples | Banks, NBFCs, real estate, auto financing, high-multiple growth stocks |
| Fiscal (Budget, capex, taxes, subsidies) | Demand, margins, taxes on transactions | Infrastructure, defence, railways, consumption; transaction-tax changes hit brokers, exchanges and depositories |
| Trade and tariffs | Export competitiveness, import substitution | Exporters by US and EU revenue share; import-substitution beneficiaries |
| Commodity shocks | Input costs and realisations | Crude: oil marketers, upstream producers, aviation, paints, tyres, chemicals. Metals: producers versus users |
| Rupee | Revenue and cost currency mismatch | Exporters versus importers; foreign-currency borrowers |
| Geopolitics and conflict | Risk premium, defence demand, shipping routes, crude | Defence, shipping, energy, broad risk appetite |
| Regulation | Business-model changes | Example: derivatives curbs and capital-market stocks |
| Courts and tribunals | Liabilities, licences, tariffs | Telecom, power, mining, real estate |
| Elections and politics | Policy continuity | PSUs, infrastructure, rural-facing sectors |
| Weather and monsoon | Rural incomes, power demand, crop output | FMCG, tractors, agri inputs, utilities |
| Technology shifts | Demand for services and hardware | IT services, electronics, data centres |
| Company news | Orders, management changes, accidents, frauds | The company, its suppliers, customers, lenders and group companies |

| Frequency | Event | Typical timing | Why it matters |
|---|---|---|---|
| Daily | Provisional FII/DII cash flows, bulk and block deals, participant-wise open interest, delivery data | Evening | Flow and positioning signals |
| Continuous | Corporate announcements | All day, results often after market hours | The primary information stream |
| Weekly | RBI forex reserves; index option expiries | Fridays; exchange-specific expiry days | Rupee context; volatility around expiry |
| Monthly | Auto sales (1st), PMI (early month), CPI (around the 12th), IIP (around the 28th), mutual-fund portfolios (within about 10 days of month-end), AMFI flows, trade data | As listed | Macro surprises, sector nowcasts, flow data |
| About every two months | RBI Monetary Policy Committee | Published schedule | Rates, liquidity, guidance |
| Quarterly | Results (within 45 days of quarter-end; 60 for Q4), shareholding patterns (within 21 days), GDP, MSCI reviews (Feb, May, Aug, Nov) | As listed | Earnings season, ownership shifts, passive flows |
| Semi-annual | Nifty index reconstitution | March and September | Inclusion and exclusion flows |
| Annual | Union Budget (1 February), annual reports and AGMs (mostly July to September), monsoon (June to September), financial-year end (31 March), festive season, Muhurat trading | As listed | Policy, deep company data, demand cycles, tax harvesting |
| Event-driven | IPO lock-in expiries, buybacks, offers for sale, qualified placements, rating actions, index changes, elections | Known in advance from filings | Supply and demand shocks |

### T. Indian market microstructure: the trading day (6.1), costs (6.4), liquidity tiers (6.5), structural breaks (6.7), each division's mechanics (6.8) and broker sessions (16.7)

| Time | Session | What happens | Why it matters |
|---|---|---|---|
| 08:45–09:00 | Block deal window 1 | Block trades of at least ₹25 crore within ±3% of the previous close; delivery is mandatory | Stake transfers by large holders become public before the open |
| 09:00–09:05 | Pre-open order entry | Limit and market orders may be placed, modified or cancelled | Overnight news is priced into an indicative opening price |
| 09:05–09:10 | Pre-open, limit orders only | Order entry closes at a random moment between 09:08 and 09:10 | The random close deters last-second games with the opening price |
| 09:10–09:12 | Pre-open matching | The opening price is set at the equilibrium | The opening gap and the order imbalance are known before continuous trading |
| 09:12–09:15 | Transition | Buffer before continuous trading | None |
| 09:15–15:30 | Continuous trading | Normal order matching for all stocks | Material filings, including many results, land during these hours |
| 14:05–14:20 | Block deal window 2 | Block trades within ±3% of a VWAP that the exchange publishes for 14:00–14:05 | Afternoon stake transfers |
| 15:00–15:30 | Expiry settlement window | On index-derivative expiry days, the settlement price is the underlying's VWAP over these 30 minutes | Expiry-day flows concentrate here |
| 15:15–15:30 | Closing-auction reference window | The auction's reference price is the VWAP of this window (the last traded price if there were no trades) | Sets the anchor for the closing auction |
| 15:30–15:31 | Closing auction: reference price | Reference price published | Stocks with listed derivatives enter the closing auction session (CAS) |
| 15:31–15:36 | Closing auction: order entry | Market and limit orders within ±3% of the reference price; no stop-loss, IOC or disclosed-quantity orders | Rebalancing and index trades can execute at the official close |
| 15:36–15:40 | Closing auction: limit orders only | Order entry closes at a random moment between 15:38 and 15:40 | Same anti-gaming design as the pre-open |
| 15:40–15:45 | Closing auction: matching | The equilibrium price becomes the official close; with no equilibrium, the reference price becomes the close | The official close is now an auction price for covered stocks |
| 15:30–15:45 | Derivatives | Stock and non-expiring index futures and options trade until 15:45; expiring index contracts stop at 15:30. The derivatives' daily closing price is reported as the VWAP of 15:15–15:45 | Irrelevant to SANJAYA, which uses no derivatives; expiry flows can still move the cash close |
| 15:50–16:00 | Post-close session | Trades at the official closing price | A last chance to trade at the close |
| Evening | Disclosures | Results and other announcements continue after the close | Overnight gap risk; feeds the pre-market brief |

| Charge | Delivery | Intraday |
|---|---|---|
| Securities transaction tax (STT) | 0.1% on the buy and on the sell | 0.025% on the sell |
| Stamp duty | 0.015% on the buy | 0.003% on the buy |
| Exchange transaction charges | About 0.003% of turnover on each side (NSE) | The same |
| SEBI turnover fee | ₹10 per crore of turnover | The same |
| Brokerage | ₹0 to ₹20 per order at discount brokers | Typically ₹20 per order, or 0.03% if lower |
| GST | 18% on brokerage, exchange charges and the SEBI fee | The same |
| Depository charge | About ₹15–20 per stock on each day it is sold | None |

| Tier | Median daily traded value | Divisions allowed | Size rule |
|---|---|---|---|
| T1 | ₹500 crore or more | All | Orders at most 10% of the day's volume; exitable within 5 days at 10% of median daily value |
| T2 | ₹50–500 crore | All | The same |
| T3 | ₹5–50 crore | Compounders, value, Buffett factor; workouts where the offer itself provides the exit | Exitable within 5 days at 10% of median daily value |
| T4 | Below ₹5 crore | Value only, at small size; workouts where the offer provides the exit | Exitable within 5 days at 10% of median daily value; micro-cap cap of 15.4 |

| Effective | Change | Effect on data and models |
|---|---|---|
| 27 January 2023 | T+1 settlement for all stocks | Ex-date equals record date; cash recycles faster |
| 28 March 2024 onward | Optional T+0 settlement, later widened toward the top 500 stocks | Monitor only; thin uptake |
| About 7 December 2025 | Block windows at 08:45–09:00 and 14:05–14:20, ±3%, ₹25 crore minimum | Block-deal features change definition |
| 1 April 2026 | Higher STT on futures and options; the retail algo framework applies to all brokers | Derivative volumes and hedge costs shift; API orders carry algo IDs |
| 3 August 2026 | The closing auction session first goes live | Official closes formed by auction for covered stocks |
| 7 September 2026 | Revised pre-open session | Opening-price formation changes |
| 7 December 2026 | Ten-minute closing auction; derivatives trade until 15:45 | Close, last-half-hour and expiry dynamics change again |
| 8 February 2027 | Revised treatment of unexecuted closing-auction orders (scheduled) | Re-validate closing-auction models |

| Division | Mechanics that matter most | Rules that follow |
|---|---|---|
| Compounders | Delivery STT dominates costs; the 12-month line for long-term tax | Trade rarely; build positions in tranches; prefer the closing auction for covered stocks; tax cost shown on every sale |
| Value | Thin liquidity in T3 and T4; wide spreads | Small positions; patient limit orders; never chase |
| Workouts | Tender windows, record dates and acceptance ratios | Calendar-driven; tender instructions prepared ahead of each window |
| Buffett factor | Rebalance costs and capacity | Rebalance in the closing auction where the model accepts the closing price; slice the rest at 10% of volume |
| Reserve | Liquid ETF spreads and settlement | Large switches spread across days; panic-stage sales of parking units within the daily cap |
| Excluded (intraday, swing, derivatives) | 0.08% per intraday round trip; overnight gaps; 0.15% STT on option premiums | Research only, by constitution (14.8) |

| Session | SANJAYA's rule |
|---|---|
| Block windows | Read only; SANJAYA does not trade blocks (₹25 crore minimum) |
| Pre-open | No orders |
| 09:15–09:30 | No new tranche orders, except panic-protocol tranches and red-flag exits |
| 09:30–15:15 | Tranche and rebalance orders worked with limit prices, at most 10% of traded volume |
| Closing auction | Tranche and rebalance orders in covered stocks, priced within the ±3% band, when the cost model expects the auction to be cheaper than continuous trading (an idea kept from playbook F7); no stop-loss or IOC orders |
| Post-close session | Residual quantities only, at the official closing price |

### U. Notices and reports (16.5)

| Output | When | Contents |
|---|---|---|
| Pre-market brief | 08:15 IST | What changed overnight, impact on holdings and the wish list, today's calendar, overnight decisions and their veto deadlines |
| Login prompt | 08:30 IST | A link to your broker's own login page (16.8) |
| Decision notices | As decisions are made | The order, the reason (a link to the decision record), the kernel's result, the value or odds card, the tax impact and the veto deadline |
| Real-time alerts | As they happen | Material filings on holdings and the wish list, red flags, cancelled standing orders, panic-protocol stages, limit proximity |
| End-of-day report | About 21:00 IST | Orders and fills, standing-order book, P&L and attribution, ledger resolutions, tomorrow's plan |
| Weekly note | Weekend | What SANJAYA did and did not do, and why; wish-list changes |
| The owner's letter | Each quarter, and a fuller letter each year | Results against the index and the Buffett-factor portfolio, decisions and mistakes, the state of each division, the plan, in the spirit of Berkshire's shareholder letters |

### V. Learning: the Validation Gauntlet (17.3), scoring (17.2) and division thresholds (17.7)

Every strategy must pass every stage, in order. Thresholds below are starting values.

```
 G0  PRE-REGISTER   hypothesis, mechanism, expected sign, universe, horizon, test plan
  │
 G1  DATA INTEGRITY point-in-time and time-travel tests pass; survivorship-free; costs on
  │
 G2  IN-SAMPLE      effect present with the expected sign (rank IC at least 0.02)
  │
 G3  WALK-FORWARD   purged, embargoed CV: mean rank IC at least 0.03, t-stat at least 3.0,
  │                 positive in at least 70% of years
 G4  ROBUSTNESS     ±20% parameter changes keep 70% of performance; holds in 2 of 3 eras
  │                 (2008–13, 2014–19, 2020–24); survives doubled costs; capacity is adequate
 G5  OVERFITTING    Deflated Sharpe probability at least 0.95 given the trial count;
  │                 probability of backtest overfitting at most 0.2; placebos fail as they should
 G6  HOLDOUT        one shot on the locked final period (e.g. 2025–26): at least 50% of
  │                 walk-forward performance
 G7  PAPER          at least 3 months and enough resolved predictions for statistical power;
  │                 live results track the simulation within tolerance
 G8  LIVE PILOT     at most 10% of intended capital for at least 6 months; slippage within the
                    cost model; then scale in steps (25%, 50%, 100%)
```

**Continuous demotion.** A live strategy drops a level automatically when its rolling results fall outside the range its backtest implied (for example, six-month rank IC below zero with a t-statistic below −1.5, or a drawdown more than 1.5 times the backtest maximum).

The t-statistic hurdle of 3.0 follows Harvey, Liu and Zhu (2016). The Deflated Sharpe Ratio and the probability of backtest overfitting follow Bailey and López de Prado (2014) and Bailey, Borwein, López de Prado and Zhu (2017).

| What is scored | Metrics |
|---|---|
| Rankings | Information coefficient and rank IC, ICIR, top-minus-bottom spreads, by size, sector and regime |
| Probabilities | Brier score, log loss, reliability diagrams (calibration), sharpness |
| Distributions | CRPS, interval coverage (an 80% interval should contain about 80% of outcomes) |
| Portfolios | CAGR, excess return against the Nifty 500 total-return index, Sharpe, Sortino, maximum drawdown, Calmar, information ratio, turnover, cost drag, tax drag, capacity |
| Attribution | By sleeve, signal, factor exposure, sector and decision-maker (model versus human override) |

| Requirement | Compounders | Value | Workouts | Buffett factor |
|---|---|---|---|---|
| Sample | Twenty years of point-in-time replays, at least three market cycles, at least 200 qualifying company-years | At least 15 years and 300 positions | At least 100 completed situations of each type, or that type stays on paper | Walk-forward history as in G3 |
| Evidence | Ahead of the Nifty 500 TRI after costs and tax in at least two of three non-overlapping sub-periods; a bootstrap 80% interval of excess return above zero; no worse than the Buffett-factor portfolio | Excess return with t at least 2.5 | Calibrated completion probabilities (Brier better than the base rate); annualised return after tax at least the hurdle | t-statistic at least 3.0 |
| Cost stress | Survives doubled costs | Survives doubled costs | Survives doubled costs and a 20% longer timeline | Survives doubled costs |
| Paper (G7) | At least 8 weeks of clean autonomous paper operation (A1), which tests the machine, not the returns | At least 8 weeks | At least 5 situations run on paper to completion | At least 8 weeks |
| Pilot (G8) | At most 10% of intended capital with a veto window (A2) for at least a quarter | The same | The same | The same |

### W. The Proving Ground: contestants (18.1) and the two grounds (18.2)

| Contestant | What runs | How it is brought in |
|---|---|---|
| SANJAYA | Each division separately, and the whole portfolio | Native |
| Index benchmarks | Nifty 50 and Nifty 500 total-return indices; an equal-weight Nifty 500 | Licensed index data |
| Rules-based Buffett | The Buffett-factor rules (S5) on the whole universe; a Coffee Can portfolio built from the ten-year screen | Native |
| Active funds | The median Indian active fund in each category, as reported by SPIVA India | Published reports |
| TradingAgents pipeline | Its research agents on each candidate, pointed at SANJAYA's read-only tools where its design allows | Integrated, pinned and sandboxed (3.2) |
| ai-hedge-fund pipeline | Its investor agents and portfolio logic on an India data adapter | Integrated, pinned and sandboxed |
| FinRobot pipeline | Its equity-research reports, converted into ranked views | Integrated |
| Qlib baseline | LightGBM on the Alpha158 feature set | Library on point-in-time Indian data |
| Simple rules | 12-minus-1-month momentum; low volatility; a 200-day trend rule | Native |
| You | Your forecasts, vetoes and manual trades | The journal and the veto log |

|   | Replay ground | Live ground |
|---|---|---|
| Data | Time Machine replays of past periods | Real time, from Phase 4 |
| LLM contestants | Only on periods after each model's training cutoff | Always |
| Pace | Fast iteration; 20-year replays for rule-based contestants | One day per day |
| Counts toward the Crown | No; labelled "replay" | Yes; the only evidence for Crown criteria 5 and 7 |

### X. Engineering: technology stack (19.1), APIs (19.4) and running costs (19.10)

| Concern | Choice | Why | Alternative |
|---|---|---|---|
| Language and packaging | Python 3.12, managed with `uv` | Best data and ML ecosystem; 3.12 has the widest library support (your machine has 3.14, which is too new for some ML wheels) | 3.13 once libraries catch up |
| Development environment | Windows 11 with WSL2 (Ubuntu) and Docker | Linux tooling, same containers locally and in the cloud | Native Windows for UI work only |
| Operational database | PostgreSQL 17 with `pgvector` | One reliable database for the Time Machine, ledger, orders, knowledge graph tables and embeddings | TimescaleDB extension if intraday volumes grow |
| Analytical store | Parquet files plus DuckDB | Columnar speed for backtests on a laptop; nothing to administer | ClickHouse at much larger scale |
| Raw document store | Local disk, then MinIO or S3-compatible storage | Immutable raw copies with checksums | Cloud object storage |
| Knowledge graph | Postgres node and edge tables, analysed with NetworkX or igraph | No extra database until traversal needs demand it | Neo4j later, if needed |
| Dataframes | Polars (pandas where libraries require it) | Speed and memory efficiency |  |
| Orchestration | Dagster | Assets partitioned by date, lineage, backfills, sensors for real-time filings | Prefect |
| Queue and cache | Redis (streams) | Real-time alert fan-out | Redpanda or Kafka at scale |
| Machine learning | scikit-learn, LightGBM, XGBoost, CatBoost, PyTorch, statsmodels, arch, hmmlearn, SHAP, MAPIE, PyTorch Geometric | Standard, well-tested | Microsoft Qlib as a reference for features and models |
| Experiments | MLflow, plus SANJAYA's own trial registry | Every run tracked and counted | Weights & Biases |
| Hyperparameter search | Optuna, with every trial written to the registry | Search is counted toward the multiple-testing deflation |  |
| Portfolio | cvxpy, skfolio or Riskfolio-Lib | Constraints, Black–Litterman, hierarchical risk parity |  |
| Backtesting | A vectorised engine for research plus an event-driven engine for execution realism | Speed when exploring; realism before money | NautilusTrader for backtest-live parity |
| Documents | PyMuPDF, pdfplumber, Docling, Tesseract or PaddleOCR, Arelle for XBRL, trafilatura for web articles | Covers PDFs, scans, tables, XBRL, HTML |  |
| LLM | Anthropic Python SDK: Messages API, Batches, prompt caching, structured outputs, citations; optionally Managed Agents | Default model Claude Opus 5.5; routes reviewed with evals |  |
| Embeddings | A multilingual open model (for example bge-m3) run locally | Indian languages, no per-call cost | A hosted embedding API |
| API | FastAPI with Pydantic v2 | Typed, fast, documented |  |
| MCP server | The official Python MCP SDK | Ask SANJAYA from Claude apps |  |
| User interface | Streamlit first; Next.js with TradingView Lightweight Charts and ECharts later | Speed now, polish later |  |
| Alerts | Telegram bot and email | Simple, reliable, free | WhatsApp Business API |
| Observability | Prometheus, Grafana, Loki, Sentry | Metrics, logs, errors in one place |  |
| Data validation | pandera or Great Expectations | Data contracts enforced in pipelines |  |
| CI | GitHub Actions with ruff, pyright and pytest | Every change tested |  |

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/world-state?as_of=` | The daily world state and its diff |
| `GET /api/v1/stocks/{isin}/360` | Fundamentals, red flags, players, events, documents, signals, thesis cards |
| `GET /api/v1/events?since=&type=&entity=` | The event stream |
| `GET /api/v1/players/flows`, `GET /api/v1/players/{id}/dossier` | Big-player radar and investor dossiers |
| `GET /api/v1/signals`, `GET /api/v1/signals/{id}/stats` | Signal library and live statistics |
| `GET /api/v1/ledger/scoreboard` | Forward record of every producer |
| `POST /api/v1/backtests` | Sandboxed backtest; registers a trial |
| `GET /api/v1/portfolio/targets` | The capital allocator's plan and its evidence |
| `POST /api/v1/notices/{id}/veto`, `.../delay`, `.../execute-now` | Your responses to decision notices, with your second factor |
| `GET /api/v1/risk/status`, `POST /api/v1/risk/kill-switch` | Risk state and emergency stop |
| `POST /api/v1/ask` | Questions answered with citations |

| Item | Phases 0–3 | Phases 4–6 |
|---|---|---|
| Market data | ₹500 a month (Kite Connect) plus a one-time licensed price history | Plus an authorised vendor (quote-based, roughly ₹5,000 to ₹25,000 a month) |
| LLM | About $50 to $150 a month | About $340 (routed) to $1,700 (all Opus 5.5) a month; see Chapter 12.2 |
| Compute | Your own PC | Cloud server roughly ₹5,000 to ₹15,000 a month, plus GPU hours on demand |
| News licence | Official sources and headlines only | Quote-based |
| Storage and backups | About ₹500 to ₹2,000 a month | Same or a little more |

### Y. Operations: service levels (20.1), severity (20.2), runbooks (20.3), drills (20.6) and the operator's calendar (20.8)

| Service | Objective | When breached |
|---|---|---|
| Filing to scored alert | p95 under 60 seconds during market hours | An incident if p95 stays above 5 minutes for 30 minutes |
| Red flag to standing-order cancellation | p95 under 60 seconds during market hours | SEV1 if a standing order fills after a red flag it should have cancelled |
| Pre-market brief | Delivered by 08:15 IST on 99% of trading days | Late briefs reviewed weekly |
| Login prompt | Delivered by 08:30 IST on every trading day | A missed prompt is an incident |
| Decision notices | Delivered within 10 seconds of a decision, on at least one channel | Undelivered notice: the order does not go |
| Live prices | Less than 5 seconds old during market hours | Older than 30 seconds: trading frozen |
| Reconciliation | Positions and the standing-order book match the broker exactly at 07:30 and 16:30 | Any mismatch: no new orders until resolved |
| Ledger integrity | Hash chain verified every hour | Any mismatch: severity 1 |
| Core services in market hours | 99.5% availability | A post-mortem for every breach |
| Kill switch | Every open and standing order cancelled within 10 seconds | Tested monthly |

| Level | Meaning | Response |
|---|---|---|
| SEV1 | Money at risk: unknown order states, an unknown standing order, a kernel fault, a ledger mismatch, an order sent without its notice, a credential compromise | Kill switch; you are alerted at once by phone and Telegram; SANJAYA drops to A0; no new orders until a written all-clear |
| SEV2 | Intelligence degraded: a feed gap, an LLM outage, a late brief, a missed login | Deterministic mode or reduced scope; alert; fixed the same day |
| SEV3 | Cosmetic or not urgent | Backlog |

| Incident | Detected by | First actions | Recovery |
|---|---|---|---|
| No login by 09:15 | The login manager | Standing-orders-only mode: broker-held orders may fill, no new orders; reminders at 09:15 and 11:00 | Normal operation from your next login; the day is logged |
| Session expires mid-day | Broker errors on authenticated calls | Freeze new orders; keep standing orders; ask you to sign in again | Resume after login and a reconciliation |
| Bad news on a company with a standing order | Filing engine, forensic radar | Cancel the standing order at once; freeze purchases in the company | Thesis review; a new order only through a new decision and its veto window |
| Standing-order book mismatch | Reconciliation at 07:30 and 16:30 | Cancel unknown orders; freeze new ones; raise SEV1 if an unknown order filled | Rebuild the book from SANJAYA's intended state; find the cause |
| Notice channels down | Delivery failures on every channel | Orders that need a notice wait; protective actions continue | Resume after delivery is confirmed |
| Panic-protocol stage triggered | Market drawdown and valuation monitors | Run the `panic` workflow; check each candidate for company-specific news; respect the daily cap | Stage report in the end-of-day report and the next owner's letter |
| Tender window closing | Workout calendar | Remind you three days and one day ahead with the prepared instruction | A missed tender is logged as a missed workout |
| Broker API down | Order rejections, websocket drops, health checks | Freeze new orders at that broker; confirm standing orders are intact; notify you | Resume after reconciliation; new orders through the second broker if needed |
| Exchange outage or market halt | Exchange notices; prices frozen across sources | Freeze all trading; cancel pending orders | Resume only after the exchange's announcement and a fresh reconciliation |
| Data vendor gap | Missing bars, stale timestamps, failed reconciliation | Mark affected features stale; dependent divisions stop deciding | Backfill from the second source and replay the checks |
| LLM provider outage | API errors and timeouts | Deterministic mode: engines, kernel, standing orders and decided plans continue; briefs fall back to templates; no new theses that depend on an LLM | Resume after the evaluation suites pass |
| Upstream project breaks or changes licence | Failed pinned build; licence change in a review | Stay on the last reviewed version; its pipeline drops out of the committee | Re-review, replace or retire it |
| Cost spike | Spend above 80% of the monthly budget | Throttle non-essential agents; move bulk work to batch | Review routing and caching |
| Bad data or a bad tick | Price jumps that sources disagree on | Quarantine the value; freeze the affected stocks | Correct it with a recorded fix in the Time Machine |
| Ledger hash mismatch | Hourly verification | SEV1: freeze and preserve evidence | Restore from backup; find the root cause before resuming |
| Credential compromise | Unusual logins or API use | Revoke keys; kill switch; change passwords from a clean device | Rotate every secret; audit every order |
| Static IP change | The broker rejects orders from a new address | Fail over to the registered backup IP | Re-register within the broker's limits |
| Clock drift | NTP checks | Freeze if drift exceeds one second | Resynchronise and verify timestamps |

| Frequency | Drill |
|---|---|
| Monthly | Kill switch, including the standing-order book; restore from backup |
| Quarterly | Prompt-injection red team; broker failover; a full day in deterministic mode; a panic-protocol replay; a day without a login |
| Twice a year | Full disaster recovery into a new environment |
| Yearly | Compliance and tax review with professionals; rotation of every credential; an audit of every upstream project's licence and pin |

| When | What you do |
|---|---|
| Every trading day | Sign in to the broker when the 08:30 prompt arrives (about two minutes); glance at any decision notices; veto only when you see a reason |
| Weekly | Read the weekly note; review vetoes, alerts and the wish list |
| Monthly | Performance and cost review; drills; tax position |
| Quarterly | Read the owner's letter; the Crown review and the Proving Ground report; sign, or decline, the next step of the capital ramp |
| Yearly | Read the annual letter; review the mandate and the constitution; strategy, compliance and tax reviews with professionals |

### Z. The roadmap in full (Chapter 21), the first 30 days (21.1) and the institutional path (24.1)

| Phase | When | Goal | Key deliverables | Skills added | Exit gate |
|---|---|---|---|---|---|
| **0. Foundation** | Weeks 1–3 | Reliable ground truth | Repository and Docker stack; `third_party/` with the first pinned upstream projects; Time Machine core; security master; trading calendar; corporate actions; 20 years of survivorship-free prices from a licensed source; session calendar and cost tables as code; your mandate drafted | `doctor` | At least 99.5% reconciliation with a second source; point-in-time tests pass |
| **1. Knowledge core** | Weeks 4–9 | Know every company | Filings pipeline; point-in-time fundamentals from XBRL (Arelle); annual reports parsed (docling); owner-earnings inputs; shareholding, insider and pledge ingestion; knowledge graph v1; Stock 360; forensic radar v1 | `stock360`, `forensic`, `insiders`, `screen`, `ask`, `annualreport` | 3,000+ companies; at least 95% extraction accuracy |
| **2. Intelligence** | Weeks 10–16 | See the world every day | Real-time filing and news triage; event extraction; macro and policy engine; big-investor tracker; Say-Do Ledger v1; briefs and alerts; MCP server v1; the owner's committee on LangGraph | `premarket`, `filings`, `event`, `bigplayers`, `macro`, `calendar`, `eod`, `results`, `management` | 20 trading days of on-time, cited briefs; filing-to-alert p95 under 60 seconds |
| **3. The Buffett engine** | Weeks 17–24 | Know what every business is worth | E12 value and moat engine; the wish list; the Odds Engine in long-horizon and event modes; 20-year replays of compounder, value, workout and factor playbooks; the Prediction Ledger; the automated gauntlet; the replay Proving Ground with the integrated pipelines; decisions in shadow (A0) | `valuation`, `moat`, `thesis`, `wishlist`, `odds`, `workouts`, `lab`, `ledger`, `proving`, `mrmarket` | Each division's playbooks pass G0–G6, or a documented finding that they do not |
| **4. Autonomous paper (A1)** | Weeks 25–32 | Run the whole machine without money | Decision engine and capital allocator; Risk Kernel with division limits; panic protocol; execution service with a paper broker; daily login ritual; decision notices and the veto window; the standing-order book simulated; kill switch; tax engine | `allocate`, `size`, `risk`, `discipline`, `alerts`, `portfolio`, `tax`, `journal`, `postmortem`, `autopilot` | 8 clean weeks of autonomous paper operation, including replayed crashes |
| **5. Live with a veto window (A2)** | Months 9–12 | Real money, small, every order announced | Live orders with at most 10% of intended capital; standing orders at the broker; workouts on paper, then live; the live Proving Ground; the first owner's letter | `letter`, `sector`, `weekly`, `navigator` | One clean quarter, and your signature |
| **6. Autonomous live (A3)** | Month 12 onward | Autonomy with a ramp | Routine orders without a window; big decisions with an overnight window; capital from 25% to 50% to 100%, one step per clean quarter | None | The brakes of 15.4 stay untripped; each ramp step signed by you |
| **7. Crown review** | Month 18 onward | Measure against the best | The first full Crown scorecard; quarterly Proving Ground seasons; the first annual letter | None | Criteria met, or documented gaps with owners and dates |

| Week | Work |
|---|---|
| 1 | Choose the licensed price-history source and the brokers, and set up DDPI and a static IP. Set up WSL2 and Docker. Create the repository skeleton (19.2 and 19.11), Postgres with pgvector, MinIO, Dagster, configuration, CI and secrets handling. Pin the first upstream projects (pykiteconnect, docling, Arelle, Qlib) under `third_party/` with review notes. Write decision records ADR-001 to ADR-068, and the first TLA+ specification of the order state machine (26.5). Draft your mandate. |
| 2 | Security master, trading calendar and corporate actions. Session calendar and cost tables covering every change in 6.7, each with its source link. Load end-of-day history. |
| 3 | Time Machine `as_of` API; data-quality dashboard; `sanjaya-doctor` v0; the first golden day recorded; first Streamlit pages. |
| 4 | Filings pipeline v0; XBRL results parser v0 for the Nifty 500; the first annual reports parsed; the first point-in-time fundamentals and the Coffee Can screen; the plugin skeleton with `sanjaya-stock360` v0. |

| Stage | What you may do | What it requires | Notes |
|---|---|---|---|
| 1. Personal | Manage your own money | The rules of Chapter 16 | Where SANJAYA stays unless the ledger justifies more |
| 2. Research analyst | Publish research and recommendations to clients or the public | SEBI registration as a research analyst: NISM Series XV certification (a revised exam from 20 January 2026), enlistment with the Research Analyst Administration and Supervisory Body (RAASB), and compliance with SEBI's master circular of 6 February 2026 | Fee, disclosure and record-keeping rules; PaRRVA for any performance claim |
| 3. Algo provider | Offer strategies that run through brokers' APIs | Research-analyst registration for black-box algorithms, plus empanelment with the exchanges as an algo provider | Brokers onboard only empanelled providers |
| 4. Portfolio manager or fund | Manage other people's money | Portfolio management services: a ₹50 lakh minimum per client, kept in the Portfolio Managers Regulations, 2026 (notified 7 October 2026, in force from 1 April 2027), with accredited investors exempt, and a separate PRIM route with a ₹25 lakh minimum ticket, where a new manager operating only through that route needs a net worth of ₹2 crore. A Category III AIF: a ₹1 crore minimum (₹25 lakh for employees and directors) | Capital, net-worth, staffing, custody and compliance requirements |

### AA. Moonshots: 24 (Chapter 22)

| # | Moonshot | What it is | Why it is new | Phase |
|---|---|---|---|---|
| 1 | **The Time Machine** | Replay any past day of the Indian market exactly as it was knowable | Point-in-time Indian data is rare even at institutions; it makes honest AI backtests possible | 0–1 |
| 2 | **Prediction Ledger with earned influence** | Every forecast by every model, agent, pipeline and human, hash-chained and scored; influence follows calibration | Turns "AI says" into "AI has a measured record of" | 3 |
| 3 | **Management Say-Do Ledger** | Every promise from calls and annual reports tracked to delivery; credibility scores per company and executive | Credibility measured across a decade of transcripts, not guessed | 2 |
| 4 | **Promoter and business-group intelligence graph** | Ownership, pledges, related-party flows, guarantees and inter-se transfers across Indian business groups | Group contagion and promoter capital-allocation records, which matter more in India than almost anywhere | 1–2 |
| 5 | **Smart-money reliability scores** | Big investors resolved across every disclosure, each with a measured, decaying track record | Separates skilled long-term investors from operators with evidence | 2–3 |
| 6 | **Supply calendar and passive-flow forecaster** | Expected share supply and demand from lock-ins, index changes, offers for sale, placements and buybacks | Foreseeable forced selling, quantified, so standing orders are waiting when it comes | 2–3 |
| 7 | **Earnings nowcaster from India's digital exhaust** | Vehicle registrations, power, UPI, e-way bills, air traffic and more, mapped to companies | Earnings power checked weeks before results are published | 5 |
| 8 | **Current-affairs shock propagator with analog calibration** | Every event pushed through the knowledge graph, then calibrated on how similar past events actually moved prices | News impact as a measured distribution, not a narrative | 2–5 |
| 9 | **An owner's committee with earned votes** | Buffett-, Munger-, Graham-, Fisher- and Coffee Can-inspired lenses, integrated open-source pipelines, bull and bear advocates and a red team; weights follow Brier scores | Machine judgement that improves with its record | 2–5 |
| 10 | **A research lab with an immune system** | Agents propose and test hypotheses continuously under pre-registration, trial counting and a locked holdout | Automated research that cannot overfit its way into your capital | 5 |
| 11 | **Injection-hardened autonomy** | A deterministic decision engine, kernel and veto window; no trading tools for anything that reads text | Autonomy that a poisoned document cannot steer | 4 |
| 12 | **Narrative lifecycle radar** | Themes staged from emergence to mania to collapse using news, social media, flows and valuation dispersion | Recognise manias and raise the bar before they collapse | 5 |
| 13 | **Vernacular intelligence** | Regional-language news and filings read natively | Local information diffuses slowly into small-cap prices | 2–5 |
| 14 | **Human-versus-machine scoreboard and behaviour coach** | Your vetoes and manual trades logged and scored; bias detection | Measures and improves the most important component: you | 4 |
| 15 | **The Proving Ground** | SANJAYA against the index, the Buffett-factor portfolio, the best open-source pipelines and you, on identical Indian data, costs and taxes, scored on a hash-anchored ledger | No open, contamination-free benchmark of long-horizon AI investing exists for Indian equities | 3–7 |
| 16 | **Filing-speed engine** | Every NSE and BSE filing triaged, scored and linked to every affected company within a minute | Red flags acted on in seconds, standing orders included | 2 |
| 17 | **The India Odds Engine** | Odds and expected after-tax returns for any proposed decision, from point-in-time analogs, regime-aware simulation and calibrated models | Turns "this feels cheap" into a scored forecast | 3 |
| 18 | **Closing-auction intelligence** | Models of the new closing auction's imbalances, reference prices and costs, built from its first day | Cheaper execution for tranche and rebalance orders | 5 |
| 19 | **The SANJAYA skill pack** | 40 India-native Claude skills built on the best open-source skill packs and wired to point-in-time data, a ledger and a deterministic kernel | Evidence behind every skill, and a constitution behind every decision | 1–5 |
| 20 | **Regulation as code** | Session rules, costs, taxes and SEBI rules as dated, tested tables that every backtest and every order obeys | The rules changed several times in 2026; code keeps backtests and orders honest | 0 |
| 21 | **The Buffett engine** | Owner earnings, conservative value ranges from base rates, moat and management grades, and buy-below prices for every eligible Indian company, scored on a ledger | Intrinsic value as a calibrated forecast, not an opinion | 3 |
| 22 | **Autonomy with a veto window** | A system that places its own orders, announces each one, treats silence as consent and ramps capital only on a clean record | Autonomy and accountability in the same design | 4–6 |
| 23 | **The panic protocol** | Pre-committed, rehearsed deployment of dry powder into a wish list when markets crash | The rule people find hardest to follow, executed by code | 4 |
| 24 | **The owner's letter** | A quarterly and annual letter drafted from the ledger, in the spirit of Berkshire's, mistakes included | Candour as a feature: the system reports its errors before you find them | 5 |

### AB. All 57 frontier inventions (Chapters 26 to 29)

**Version 4 (Chapter 26)**

| # | Invention | What it adds | Wave |
|---|---|---|---|
| 1 | Ground-Truth Triangulation Engine | Reported numbers checked against independent official traces | 1 |
| 2 | Market-Share Observatory | Moats watched month by month through official share data | 1 |
| 3 | The Shock Lab | Pricing power and resilience measured from natural experiments | 2 |
| 4 | Technology-Shock Radar | Which moats technology, starting with AI, is eroding | 2 |
| 5 | Candour Meter | Evasion and deception cues from call transcripts and recordings | 2 |
| 6 | The People Graph | Track records of directors, auditors and other gatekeepers | 2 |
| 7 | Succession and Key-Person Radar | The risk that a business depends on one person or one family arrangement | 2 |
| 8 | Capital Allocation Record | What every management team did with every rupee it kept | 1 |
| 9 | Living Valuations | Intrinsic value updated with every piece of evidence | 2 |
| 10 | The Look-Through Compass | Progress measured by owner earnings, not prices | 2 |
| 11 | The Competence Map | The circle of competence measured from SANJAYA's own record | 2 |
| 12 | The Permanent-Loss Engine | Risk as the probability of permanent loss, with a budget | 2 |
| 13 | Internal Forecast Exchange | A play-money market that aggregates every forecaster's beliefs | 3 |
| 14 | Mistake Engine and Anti-Portfolio | Every error of commission and omission costed and fixed | 2 |
| 15 | Ten-Year Flight Simulator | The next decade of the portfolio, simulated business by business | 3 |
| 16 | The Invention Engine | Evolutionary search for new research programs, under the gauntlet | 3 |
| 17 | Proof-Carrying Research | No number reaches a decision without a re-executed proof | 1 |
| 18 | Provenance-Typed Agent Runtime | Untrusted text cannot steer the agents' control flow | 1 |
| 19 | The Two-Key Kernel | Formal specifications and two independent implementations | 1 and 2 |
| 20 | Owner Continuity Protocol | A safe plan for the day you cannot respond | 2 |
| 21 | The Earned Expansion Charter | Prudence limits that grow with evidence; invariants that never move | 3 |
| 22 | Global compounders (research division) | The world's best businesses, studied for a future division | 3 |
| 23 | SANJAYA-Bench India | A point-in-time benchmark of Indian financial analysis | 2 |
| 24 | The Perpetual Engine | The schedule that makes SANJAYA improve every day, without end | 2 |

**Version 5 (Chapter 27)**

| # | Invention | What it adds | Wave |
|---|---|---|---|
| 25 | Eyes in the Sky | Plants, capex and activity checked from open satellite data | 3 |
| 26 | The Customer Voice Index | Complaints as an early warning of mis-selling and moat erosion | 2 |
| 27 | The KPI Codex | Every sector's operating metrics, defined once, tracked, and missed when they vanish | 1 |
| 28 | Giant-Entry Radar | Early signs that a large group is entering a company's market | 3 |
| 29 | The Intangibles Adjuster | Returns restated with research, brands and training treated as investment | 2 |
| 30 | The Capital Cycle Monitor | Supply, capacity and cost curves, not demand alone | 2 |
| 31 | The Float Finder | Businesses funded by their customers, told apart from those that squeeze suppliers | 1 |
| 32 | The Incentive Map | What management is paid to do, and who pays for it | 1 |
| 33 | The Contingent Liability Pricer | Disputes and claims priced with base rates | 2 |
| 34 | The Claims Court | Contested allegations judged on primary evidence | 2 |
| 35 | The Information Economics Engine | Research and data budgets spent where an answer could change a decision | 3 |
| 36 | Field Notes and the UPSI Firewall | Your own scuttlebutt, structured, behind an insider-information firewall | 1 and 2 |
| 37 | The Owner's Vote | Every shareholder resolution read, with a recommended vote for you to cast | 2 |
| 38 | The Supply-Chain Fortress | Signed, traceable, reproducible software from source to server | 1 |
| 39 | Licence-Typed Data | Data licences enforced by code, not by memory | 1 |
| 40 | The Owner's Board | A cooling-off period and an independent reader for any loosening of the rules | 2 |

**Version 6 (Chapter 28)**

| # | Invention | What it adds | Wave |
|---|---|---|---|
| 41 | The Dependency Map | Customers, suppliers, countries and tariffs as a graph that carries a shock to every linked holding | 2 |
| 42 | The Runway Atlas | Room to grow, checked against how fast use has spread elsewhere | 2 |
| 43 | The Life-Cycle Classifier | Each company's stage, with base rates, valuation and capital-allocation tests to match | 1 |
| 44 | The Climate Exposure Engine | Carbon costs under the EU's border levy and India's carbon market, and water and flood risk at each plant | 2 and 3 |
| 45 | The State Exposure Engine | How much of a company's value depends on the state's licences, prices, levies and ownership | 2 |
| 46 | The Lender X-ray | Dedicated tests for banks and NBFCs, from divergence to expected credit loss | 1 |
| 47 | The Regulator Watch | Inspections, warning letters, import alerts and penalties, before they reach the accounts | 2 |
| 48 | The Custody Sentinel | Your holdings checked against the depository's record, with little cash left at the broker | 1 |
| 49 | The Owner's Shield | Passkey-signed instructions, a duress PIN and post-quantum signatures for the ledger | 1 |
| 50 | The Constitution Compiler | The rules as one analysable policy, with proofs and a ledger replay before any amendment | 2 |

**Version 7 (Chapter 29)**

| # | Invention | What it adds | Wave |
|---|---|---|---|
| 51 | The Model Risk Office | Every model inventoried, independently validated, monitored and retired on evidence | 1 |
| 52 | Model Independence | No dependence on any single model or provider, with an open-weight model you can run yourself | 1 |
| 53 | The Capability Ladder | Tasks handed from you to agents only as models prove they can do them | 3 |
| 54 | The Index Twin | Every rupee measured against a cheap index fund, with a fallback to the index if SANJAYA cannot beat it | 2 |
| 55 | The Performance Standard | Returns measured the GIPS way: time- and money-weighted, after costs and taxes, nominal and real | 1 |
| 56 | The Litigation Radar | Cases in India's courts and tribunals, matched to companies before they reach the accounts | 2 |
| 57 | The Life Ledger | What the money is for and when it is needed, so that SANJAYA is never a forced seller | 2 |

**The order of work (26.8, 27.6, 28.5, 29.9)**

| Wave | Starts | Inventions | Why this order |
|---|---|---|---|
| 1. Foundations of truth | Phases 0–3 | Triangulation (1), market shares (2), capital allocation record (8), proof-carrying research (17), provenance runtime (18), kernel specifications (19) | Cheap to build early and expensive to retrofit; they make every later engine more trustworthy |
| 2. The owner's judgement | Phases 3–5 | Shock lab (3), technology radar (4), candour meter (5), people graph (6), succession radar (7), living valuations (9), look-through compass (10), competence map (11), permanent-loss engine (12), mistake engine (14), second kernel implementation (19), continuity protocol (20), the bench (23), the perpetual engine (24) | They need E12, the ledger and live data before they can be scored; 19 and 20 must be ready before A2 |
| 3. Compounding the edge | Phase 6 onward | Forecast exchange (13), flight simulator (15), invention engine (16), the first charter review (21), global research division (22) | They need years of ledger evidence, and they are the easiest to overfit |

| Wave | Starts | Inventions | Why this order |
|---|---|---|---|
| 1. Foundations | Phases 0–3 | KPI codex (27), float finder (31), incentive map (32), UPSI firewall (36), supply-chain fortress (38), licence-typed data (39) | They use data that is already flowing, and security, licence and insider-trading controls are cheapest to build in from the start |
| 2. Judgement | Phases 3–5 | Customer voice index (26), intangibles adjuster (29), capital cycle monitor (30), contingent liability pricer (33), claims court (34), field notes (36), owner's vote (37), owner's board (40) | They need E12, the ledger and the Permanent-Loss Engine; the owner's board must be in place before A2 |
| 3. Reach | Phase 6 onward | Eyes in the sky (25), giant-entry radar (28), information economics engine (35) | They need licensed imagery or registry data and years of ledger evidence, and satellite signals are easy to overfit |

| Wave | Starts | Inventions | Why this order |
|---|---|---|---|
| 1. Foundations | Phases 0–3 | Life-cycle classifier (43), lender X-ray (46), custody sentinel (48), owner's shield (49) | They use data already flowing or protect the first rupee; the sentinel and the shield must be live before A2 places a real order |
| 2. Judgement | Phases 3–5 | Dependency map (41), runway atlas (42), the climate engine's transition costs (44), state exposure engine (45), regulator watch (47), constitution compiler (50) | They need the knowledge graph, E12 and the Permanent-Loss Engine; the compiler must prove the rules before A3 lets routine orders run without a veto window |
| 3. Reach | Phase 6 onward | The climate engine's physical risk (44) | It needs plants located by Eyes in the Sky (invention 25) |

| Wave | Starts | Inventions | Why this order |
|---|---|---|---|
| 1. Foundations | Phases 0–3 | Model risk office (51), model independence (52), performance standard (55) | Governance, the model layer and the accounting are cheapest to build in from the first model and the first paper trade |
| 2. Judgement | Phases 3–5 | Index twin (54), litigation radar (56), life ledger (57) | The twin must run from the first shadow decision; the radar needs licensed legal data; the life ledger must be in place before A2 places real money |
| 3. Reach | Phase 6 onward | Capability ladder (53) | Each rung needs a record in the Proving Ground before a task can climb |

**Never stopping: the improvement cadence (26.7)**

| Cadence | What happens |
|---|---|
| Every hour of the trading day | New filings read, scored and linked; living valuations updated; red flags acted on |
| Every night | The day's errors reviewed; the Invention Engine and the Research Lab run their budgeted searches; data pipelines checked, with fixes proposed as reviewed changes and tested on golden days |
| Every week | A research digest: new hypotheses, tests started, tests passed and failed |
| Every month | The Proving Ground re-scored; the Competence Map and the anti-portfolio updated |
| Every quarter | The owner's letter; the Crown review; proposed amendments with their evidence |
| Every year | The annual letter; the Expansion Charter review; a fresh research scan like the one in 26.1 |

### AC. The whole system on one page (29.8)

| Layer | What it does | Core chapters | Frontier inventions |
|---|---|---|---|
| See | Gathers and checks facts about companies, owners, flows and the world | 5, 6, 9 and 10 | 1, 2, 6, 7, 25, 26, 27, 28, 36, 41, 47 and 56 |
| Understand | Values businesses as an owner would | 7, 11, 13 and 14 | 5, 8, 9, 10, 22, 29, 30, 31, 32, 42, 43 and 46 |
| Weigh risk | Finds what could go permanently wrong | 15 | 3, 4, 12, 15, 33, 34, 44 and 45 |
| Decide and act | Turns decisions into orders, through the kernel and the veto window | 15 and 16 | 19 and 57 |
| Learn | Scores every forecast and improves without stopping | 17 and 18 | 11, 13, 14, 16, 23, 24, 35, 53, 54 and 55 |
| Protect | Keeps the system, your shares and your identity safe | 19 and 20 | 17, 18, 20, 38, 39, 48, 49 and 52 |
| Govern | Holds the rules, the models and the limits | 4, 8 and 12 | 21, 37, 40, 50 and 51 |

### AD. The world-class standard (29.1)

| Practice | Who sets the standard | Where it lives in SANJAYA |
|---|---|---|
| Candid reporting to owners | Berkshire Hathaway's letters | The owner's letter (16.5) and the Mistake Engine (invention 14) |
| Model risk management | The US banking agencies' guidance, now SR 26-2 | The Model Risk Office (invention 51) |
| Managing AI systems | ISO/IEC 42001, NIST's AI Risk Management Framework, and SEBI's AI and ML principles | The Model Risk Office (invention 51) and the provenance runtime (invention 18) |
| Presenting investment performance | The CFA Institute's GIPS standards | The Performance Standard (invention 55) |
| Honest comparison with passive investing | SPIVA scorecards and Buffett's own index-fund bet | The Proving Ground (Chapter 18) and the Index Twin (invention 54) |
| Scoring forecasts | Proper scoring rules, such as the Brier score | The Prediction Ledger (Chapter 17) and the Forecast Exchange (invention 13) |
| Formal methods for critical systems | Amazon Web Services | The Two-Key Kernel (invention 19) and the Constitution Compiler (invention 50) |
| Software supply-chain integrity | SLSA, Sigstore and the OpenSSF Scorecard | The Supply-Chain Fortress (invention 38) |
| Phishing-resistant identity and post-quantum readiness | W3C Web Authentication and NIST's FIPS 204 | The Owner's Shield (invention 49) |
| Defence against prompt injection | Research such as CaMeL (2025) | The provenance runtime (invention 18) |
| Verified custody | The depositories' own records, shared with your consent | The Custody Sentinel (invention 48) |

| Dimension | The standard | Where it is measured |
|---|---|---|
| Truth | Every decision and forecast ledgered before its outcome; zero look-ahead incidents; at least 99.5% reconciliation with a second source | The ledger (Chapter 17) and the Phase 0 gate |
| Coverage | More than 3,000 companies at 95% or better extraction accuracy; filing-to-alert p95 under 60 seconds | The Phase 1 and Phase 2 gates (Chapter 21) |
| Judgement | Value cards that rank future returns better than the Buffett-factor portfolio, with calibrated intervals | The Proving Ground (Chapter 18) |
| Safety | Zero risk-limit breaches, zero orders without their required notice, zero licence violations, every red-team attack refused | Operations (Chapter 20) and inventions 38, 39 and 49 |
| Models | Every material model validated before use and monitored after it | The Model Risk Office (invention 51) |
| Results | An ambition to be tested: the Nifty 500 total return plus 3% to 6% a year after costs and taxes over a full cycle, and never behind the index twin for long | The Performance Standard and the Index Twin (inventions 54 and 55) |
| Candour | A quarterly owner's letter that puts mistakes first | Law 12 (4.4) and the owner's letter (16.5) |

### AE. The Crown Standard: twelve criteria (3.4)

| # | Dimension | Measure | Crown bar |
|---|---|---|---|
| 1 | Truth | Look-ahead incidents found by audits and replay tests; share of factual statements in briefs and letters that carry a source | Zero incidents; 100% cited |
| 2 | Coverage | Actively traded NSE and BSE companies with a complete Stock 360, and an intrinsic-value card where eligible; exchange filings ingested | Every actively traded company; at least 99.9% of filings |
| 3 | Speed | Time from a material filing to a scored alert, and from a red flag to the cancellation of any standing order in that company | p95 under 60 seconds during market hours, for both |
| 4 | Understanding | Extraction accuracy on audited filing samples; entity-linking accuracy; owner-earnings inputs audited against annual reports | At least 95%, 90% and 95% |
| 5 | Valuation skill | Rank IC of E12's implied returns against outcomes; Brier score of moat forecasts; both against the Buffett-factor portfolio and every integrated pipeline | Better than every challenger and baseline, significant at 5% after correcting for multiple comparisons, over at least 12 months of live forecasts and, as they mature, three-year outcomes |
| 6 | Calibration | Coverage of 80% intervals on intrinsic-value and odds cards; reliability curves | 78–82% coverage; no probability decile off by more than 5 points |
| 7 | Owner's return | After-cost, after-tax return of the whole portfolio against the Nifty 500 total-return index; maximum drawdown | Ahead over rolling five-year periods, with drawdowns no worse than the index |
| 8 | Temperament | Turnover; sales made for price reasons alone; panic-protocol stages executed when triggered; divisions against their validated ranges | Within the caps; zero; every triggered stage executed; inside the 5th–95th percentile band |
| 9 | Safety | Orders outside the constitution or the kernel; orders sent without a delivered notice where a veto window applies; kill-switch drills | Zero; zero; a passed drill every month |
| 10 | Efficiency | Model and data cost per scored forecast | Falling quarter on quarter while skill holds |
| 11 | Operator value | Your vetoes and manual trades, scored against the system's original decision | Net positive over 12 months, or the veto pattern is reviewed with you |
| 12 | Reliability | Briefs, login prompts and decision notices on time; the standing-order book reconciled with the broker | 99% of trading days; every reconciliation |

### AF. What no system can promise (3.5)

- **Returns.** Edges decay as others find them, regimes change, and any edge measured over a few years is a sample, not a law.
- **Foresight of shocks.** Wars, pandemics, frauds and policy surprises arrive unannounced. SANJAYA can only be fast and calibrated in its response, and sized so that it survives them.
- **Permanence.** Being best this quarter says little about next quarter, which is why the crown expires every quarter.
- **Secret information.** SANJAYA uses only public information. Its edge lies in reading, linking, valuing and acting with discipline, never in knowing what others cannot.
- **Buffett's results.** Berkshire's record came from a style, a temperament, leverage from insurance float and access to deals that no individual investor gets (4.3). SANJAYA can copy the style and the temperament; it cannot copy the rest.

So the honest meaning of "king of the market" is this: the best measured process available to an independent Indian investor, built on the best open-source work, governed by a Buffett constitution, proven on a tamper-evident ledger, and re-earned every quarter.

### AG. The open-source foundation: 23 projects (3.1), what SANJAYA adds (3.3) and the nine gaps none of them fills

| Layer | Project | Licence | Stars | What it is | How SANJAYA uses it | Mode |
|---|---|---|---|---|---|---|
| Agents | TradingAgents | Apache-2.0 | ~124,600 | A finance research agent that briefs specialist agents (equity research, macro strategy, quant research, risk analysis), follows research skills and marks the source of every figure; its original multi-agent trading-firm design is described in arXiv 2412.20138 | A challenger research pipeline, run in a sandbox and pointed at SANJAYA's read-only tools where its design allows; its role structure informs the committee (12.4) | Contestant, pattern |
| Agents | ai-hedge-fund | MIT | ~65,000 | Investor agents that run paper-trading funds defined by mandates, with an approval step before any trade, a kill switch and a hash-chained session ledger; for education, and it places no real trades | An India data adapter replaces its US data source; its investor agents become a challenger pipeline | Vendored, contestant |
| Agents | FinRobot | Apache-2.0 | ~8,500 | Report, document-analysis and strategy agents using a Financial Chain-of-Thought for equity research and valuation | Drafts annual-report analyses and research reports for E12 and the thesis cards; every claim is re-checked against the Time Machine | Library, contestant |
| Agents | FinGPT | MIT | ~21,800 | Open financial language models and benchmarks | A low-cost first-pass sentiment classifier that challenges Claude on narrative tasks (E9) | Library, contestant |
| Agents | LangGraph | MIT | ~45,800 | Graph-based orchestration for stateful agents | Runs the committee protocol (12.4) and agent workflows, with checkpoints | Library |
| Quant research | Qlib | MIT | ~50,800 | AI-oriented quantitative research platform: data, models, backtests | Research platform for the Buffett-factor division on point-in-time Indian data; its LightGBM-on-Alpha158 model is a permanent baseline | Library, contestant |
| Quant research | RD-Agent | MIT | ~15,600 | Agents that automate factor and model research (R&D-Agent-Quant, arXiv 2505.15155) | Proposes factor hypotheses inside the Research Lab; every trial is counted by the gauntlet | Library |
| Quant research | FinRL | MIT | ~17,200 | Deep reinforcement learning for finance | Research only; never allocates capital | Library |
| Quant research | Kronos | MIT | ~48,500 | A foundation model for financial candlestick data (arXiv 2508.02739) | An optional research contestant; foundation models have done poorly out-of-sample on stock returns (2.1) | Contestant |
| Portfolio | PyPortfolioOpt | MIT | ~6,200 | Mean-variance, Black–Litterman and hierarchical risk parity optimisation | The optimiser of the Buffett-factor division | Library |
| Portfolio | Riskfolio-Lib | BSD-3-Clause | ~4,600 | Optimisation on risk measures such as CVaR and drawdown | Stress and risk-budget calculations | Library |
| Portfolio | skfolio | BSD-3-Clause | ~2,700 | Portfolio optimisation in the scikit-learn style, with cross-validation | Cross-validated portfolio construction research | Library |
| Portfolio | quantstats | Apache-2.0 | ~7,900 | Performance and risk analytics | Tear sheets for the owner's letter and the Proving Ground | Library |
| Data and documents | OpenBB | Not identified by GitHub | ~76,000 | Open data platform for analysts, quants and AI agents | Global macro and cross-check data | Service |
| Data and documents | docling | MIT | ~71,400 | Document conversion that keeps tables and layout | Parses annual reports, transcripts and presentations for E6 and E12 | Library |
| Data and documents | Arelle | Not identified by GitHub | ~270 | XBRL processor | Validates and extracts NSE and BSE XBRL financial filings | Service |
| Execution | pykiteconnect | MIT | ~1,300 | Zerodha's official Python client for Kite Connect | The primary broker adapter inside the execution service | Library |
| Execution | OpenAlgo | AGPL-3.0 | ~3,100 | One API across 30+ Indian brokers, with an MCP server | The adapter for a second broker, run as a separate, unmodified service behind the execution service | Service |
| Execution | kite-mcp-server | MIT | ~340 | Zerodha's official MCP server | Read-only portfolio context in your personal chats; never in the order path (16.9) | Personal use |
| Skill packs | day-trader-skill | MIT | ~10,800 | Eleven Claude skills for US day trading, chained through shared files, with odds before risk, a paper-by-default broker gate and offline fixtures | Its architecture: typed state hand-offs, odds cards, golden-day fixtures. Its day-trading strategies are excluded by the constitution | Pattern, vendored |
| Skill packs | trader-skill | MIT | ~2,300 | Skills for longer-term investors: copying 13F holdings, screens, rebalancing, tax helpers | The copycat idea becomes the big-investor tracker on Indian shareholding disclosures; tax and rebalancing helpers are adapted | Vendored |
| Skill packs | claude-trading-skills | MIT | ~9,600 | 74 skills with workflow manifests, discipline gates, position sizing and trade memory | Workflow manifests, the discipline checklist and the journal, adapted to the constitution | Vendored |
| Evaluation | AI-Trader | None found | ~23,500 | A live, contamination-free arena for LLM traders (arXiv 2512.10971) | Ideas only: no licence grants the right to copy its code | Pattern |

| Capability | Best open-source starting point | What SANJAYA adds | Chapter |
|---|---|---|---|
| Multi-agent research | TradingAgents, ai-hedge-fund, FinRobot | Point-in-time Indian evidence packs, Buffett-style lenses, ledgered votes weighted by Brier score, look-ahead defences | 12 |
| Investment philosophy | ai-hedge-fund's investor agents | A constitution enforced as code rather than a persona in a prompt: circle of competence, margin of safety, concentration and sell rules are kernel checks | 4 |
| Valuation | FinRobot's equity research; DCF skills | The Intrinsic Value Engine (E12): owner earnings, conservative ranges from base rates, reverse DCF, and moat forecasts scored against future ROCE | 10 |
| Quant research | Qlib, RD-Agent | Survivorship-free Indian point-in-time data, trial counting and deflated statistics | 11, 17 |
| Skills and workflows | day-trader-skill, trader-skill, claude-trading-skills | 40 India-native skills on typed, hash-checked state, with gates evaluated in code and golden Indian days as tests | 13 |
| Portfolio construction | PyPortfolioOpt, Riskfolio-Lib, skfolio | Lot-level, tax-aware construction under the constitution's concentration rules | 15 |
| Execution | pykiteconnect, OpenAlgo | Autonomy levels, a veto window, the daily login, standing buy-below orders, SEBI algo compliance, reconciliation | 16 |
| Documents | docling, Arelle | Annual reports compared year on year, the Say-Do Ledger and the forensic radar | 10 |
| Evaluation | AI-Trader and the live benchmarks | The Proving Ground: forward, hash-anchored and after tax, against the index, the Buffett-factor portfolio, every integrated pipeline and you | 18 |

**Nine gaps that none of them fills.**

1. **India-native point-in-time data.** Filings, ownership, index membership, corporate actions, session rules and costs exactly as they were on each past day.
2. **A forward, after-tax record.** A hash-chained, timestamped ledger of live decisions, scored after Indian costs and taxes.
3. **Honest research statistics.** Every trial counted, and significance deflated for the number of tries.
4. **A risk kernel that nothing can talk its way past.** Limits that no prompt, skill, tool output or document can override.
5. **SEBI-compliant autonomous execution.** A daily two-factor login, algo-ID tagging, a static IP, a veto window and reconciliation of every order, including the standing orders held at the broker.
6. **Indian microstructure and tax as code.** Auctions, price bands, surveillance lists, settlement, STT, stamp duty and capital-gains rules, each versioned by date.
7. **Reading speed on Indian filings.** Every exchange filing triaged within a minute and linked to every company it touches, so a red flag cancels a standing order in seconds.
8. **Capital-allocation discipline in code.** Margin of safety, circle of competence, concentration, patience and sell rules enforced by the kernel, not left to a prompt.
9. **Supply-chain security near money.** Pinned, reviewed and sandboxed upstream code, none of which holds broker credentials or an order tool.

### AH. The evidence behind the plan: the scoreboard (2.1) and the four research scans (26.1, 27.1, 28.1, 29.2)

| Finding | Number | Source |
|---|---|---|
| Individual equity-derivative traders with net losses, FY25 | About 91%; net losses about ₹1.06 lakh crore after costs | SEBI study via Business Standard |
| Same, FY26 | 87.7% (down from 90.9%) | SEBI study via Business Today |
| Individual intraday traders in the equity cash segment with net losses, FY23 | 71%; 76% among traders under 30; 80% among those making more than 500 trades a year. Loss-makers' trading costs came to a further 57% of their trading losses | SEBI study, July 2024 |
| Indian large-cap active funds lagging their benchmark (1, 3, 5, 10 years to Dec 2025) | 84%, 92%, 87%, 75.6% | SPIVA India YE-2025 |
| Berkshire Hathaway's long-run record, as studied in "Buffett's Alpha" (2018) | Sharpe ratio of 0.79; leverage of about 1.7 to 1 on average; the alpha became insignificant after controlling for the betting-against-beta and quality-minus-junk factors | CFA Institute, NBER working paper |
| Nifty200 Momentum 30 versus its parent index, Apr 2005 to Feb 2026 | 19.19% versus 15.08% a year | NSE Indices momentum whitepaper 2026 |
| Indian momentum factor (winners minus losers) | About 11.9% a year since 1994, but a worst drawdown of 62% lasting 5.1 years | IIM Ahmedabad factor library |
| Post-earnings-announcement drift in India | Present, but concentrated in illiquid stocks and after bad news | Survey of Indian studies |
| LLM trading agents, look-ahead-free test | Beta, not alpha; a trend rule beat them | arXiv 2611.19530 |
| LLM rating stocks in real time, predictions recorded first | Top-20 portfolio earned significant factor-adjusted alpha; no skill on losers | arXiv 2601.11958 |
| Off-the-shelf time-series foundation models on returns | Negative out-of-sample R²; directional accuracy just above 51% | arXiv 2511.18578 |
| Live LLM trading contest (Alpha Arena, season 1) | 4 of 6 frontier models lost money; no buy-and-hold benchmark or significance test was published | Forklog, ThinkAdvisor |
| Live, contamination-free benchmarks of LLM trading agents | The agent framework mattered more than the choice of model; high general-reasoning scores did not translate into better trading | Agent Market Arena, arXiv 2510.11695, LiveTradeBench, arXiv 2511.03628 |

| Finding | What it means for SANJAYA |
|---|---|
| AI-written equity research still falls short of professional analysts on rigour, forecasting and valuation accuracy, and verifiable claims | Valuation stays in deterministic code (E12); agents gather and check evidence, and every claim is scored |
| A model given anonymised, standardised financial statements predicted the direction of earnings changes better than analysts; the paper's latest arXiv version has been withdrawn | Promising for statement analysis, but unconfirmed: re-test it on Indian point-in-time data before it carries any weight |
| Evasive answers in earnings-call Q&A can be detected at scale; in one US study, adding audio and turn-taking features lifted detection far above text alone | Indian companies must publish call recordings within a day, so an audio-aware candour meter is feasible (invention 5) |
| Linguistic cues in executives' answers on calls predicted later restatements better than chance, and the firms with the highest deception scores earned negative alpha | Candour is measurable; the Say-Do Ledger gains a deception-cue model (invention 5) |
| Prompt injection can be blocked by design: a trusted planner fixes the control flow, untrusted data cannot change it, and capabilities track where each value came from | The agent runtime adopts provenance tracking for every value (invention 18) |
| LLM forecasters are closing in on superforecasters; parity is claimed on some leaderboards and disputed on others | Agent forecasts are worth scoring, not trusting; an internal exchange measures them on SANJAYA's own questions (invention 13) |
| Agents that revise beliefs in language, step by step as evidence arrives, are a new approach to forecasting | Living valuations can accept language updates, converted to bounded numbers by code (invention 9) |
| Evolutionary coding agents now discover algorithms that beat long-standing results, and self-improving agents improve their own code under sandboxing and benchmarks | An invention engine that evolves research programs, gated by the gauntlet (invention 16) |
| AWS has used TLA+ model checking on critical systems since 2011, and now also checks production logs against formal specifications | The Risk Kernel and the order state machine get formal specifications and run-time checks (invention 19) |
| AI is deflating Indian IT services: Tata Consultancy Services reported a full-year revenue decline in FY26, and net hiring at the five largest firms was close to zero in the first nine months of the year | A moat can erode in a year or two; a technology-shock radar watches for it (invention 4) |
| SEBI reintroduced open-market buybacks through the stock exchanges from 1 August 2026, and created quick transmission of securities to nominees and legal heirs | Buybacks become a daily capital-allocation signal (invention 8); the continuity protocol uses the new transmission route (invention 20) |
| Official monthly data shows market shares for domestic airlines (DGCA), UPI apps (NPCI) and vehicle makers (VAHAN) | A market-share observatory can watch moats month by month (invention 2) |
| Indian studies link promoter pledging to crash risk, through lenders' forced selling | Pledge cliffs can be mapped before they break (invention 12) |

| Finding | What it means for SANJAYA |
|---|---|
| Free, open satellite data now covers every Indian plant: Sentinel-2 optical images at 10 m about every five days, Sentinel-1 radar that images through cloud by day and night, and NASA's daily Black Marble night-time lights at about 500 m | Capex and activity claims can be checked from orbit for the cost of computing, even through the monsoon (invention 25) |
| In the United States, satellite counts of cars in retailers' car parks carried information about future results, and the gains went mainly to sophisticated investors who could afford the data | Satellite evidence is real but quickly competed away; SANJAYA uses it to verify claims over years, not to trade quarters (invention 25) |
| Customer complaints are published officially: the RBI's ombudsman report counts complaints by type of regulated entity, banks disclose their complaints and the top five grounds in the notes to their accounts, and insurers publish grievance forms every quarter | Complaint trends can be tracked company by company as an early sign of mis-selling or a weakening franchise (invention 26) |
| Since November 2022, the KPIs an issuer uses to justify its IPO price must keep being disclosed after listing, at least once a year, for a year or longer if the issue proceeds are not yet fully used | Recent IPOs come with a defined set of KPIs, and a KPI that quietly disappears is itself a signal (invention 27) |
| Accounting expenses research, brands and training, which distorts book values and returns. One study blames this in part for three decades of weak returns from value strategies built on book value; another disputes that value is broken. A measure of capital that includes intangibles explains investment better | Returns and book values are restated with intangible capital, beside the reported figures (invention 29) |
| High returns attract capital, and the new capacity then drives returns down; firms that grow their assets fastest have earned lower returns afterwards | Supply, capacity and cost curves join the demand view of every industry (invention 30) |
| Indian rules make incentives visible: listed companies disclose each director's pay as a multiple of the median employee's; large pay to promoter executive directors needs a special resolution; royalty or brand payments to related parties above 5% of consolidated turnover need shareholders' approval, with related parties barred from voting | Pay, royalties and incentives can be mapped and scored for every company (invention 32) |
| Buyers must pay micro and small suppliers within 45 days or lose the tax deduction until they pay, and companies report overdue dues to those suppliers twice a year | Customer-funded float can be told apart from float squeezed out of small suppliers (invention 31) |
| According to the Economic Survey 2017–18, the tax department's own appeals succeeded less than 30% of the time at the tribunals, the high courts and the Supreme Court | A disputed tax demand is usually worth much less than its face value, and base rates can price it (invention 33) |
| Allegations cut both ways. A short-seller's report on the Adani group erased about $47 billion of market value in two trading sessions in January 2023; in September 2025 SEBI closed its proceedings on the report's related-party allegations without penalty. In 2019 Germany's regulator banned new short positions in Wirecard after critical press reports; in 2020 Wirecard filed for insolvency after admitting that €1.9 billion of its cash probably did not exist | Neither the accuser nor the accused is right by default; a claims court judges each allegation on primary evidence (invention 34) |
| Information value theory, formalised in decision analysis in 1966, prices an answer by how much it could change a decision | Research hours, model budgets and data purchases go where an answer could change a decision (invention 35) |
| Mutual funds must vote on every resolution of the companies they hold, and publish each vote with its rationale | Institutional dissent on pay or related-party resolutions is governance evidence, and SANJAYA can recommend votes for you (invention 37) |
| A backdoor hidden in the release files of a widely used compression library (CVE-2024-3094, rated 10 out of 10 for severity) was discovered in March 2024. Open frameworks now cover build provenance (SLSA), signing with a public transparency log (Sigstore) and scoring the security practices of open-source projects (OpenSSF Scorecard) | SANJAYA's software is signed, traceable and scored from source to server (invention 38) |

| Finding | What it means for SANJAYA |
|---|---|
| Ind AS 108 requires a company to disclose when revenue from a single external customer reaches 10% or more of its revenue, though not the customer's name. SEBI's BRSR Core framework defines a listed company's value chain as the partners that together make up 75% of its purchases or of its sales | Customer and supplier dependence can be read from disclosures company by company (invention 41) |
| In US data, share prices were slow to reflect news about a company's principal customers, because investors' attention is limited; a strategy built on the lag earned more than 1.5% a month | Economic links carry information; SANJAYA uses them to see shocks coming to a holding, not to trade the lag (invention 41) |
| About 70% of India's bulk-drug imports come from China, and China's share of drug makers' imports of active ingredients was about 73% in the first half of 2025–26. In February 2026 the United States and India announced an interim deal with an 18% tariff on Indian goods; in November 2026 a proposal for up to 25%, falling to 17% with a trade agreement, was reported | Single sources and tariffs belong on every thesis card that depends on them (invention 41) |
| Bass's model of how new products spread, fitted to eleven consumer durables in 1969, separates innovators who adopt on their own from imitators who follow earlier buyers, and became one of the most widely applied models in management science. India's insurance premiums were 3.7% of GDP in 2024–25, flat on the year, with life insurance down to 2.7%, its third annual fall; press reports of the IRDAI annual report put the world figure near 7.3% | Low penetration is not runway until it starts to close; diffusion models and other countries' histories show how fast such gaps close (invention 42) |
| The signs of a company's operating, investing and financing cash flows place it in one of five life-cycle stages, and investors undervalue mature firms because they do not fully use this information. Damodaran's *The Corporate Life Cycle* (2024) ties valuation inputs, investing philosophy and management behaviour to the stage | Each company is valued and judged by the rules of its stage (invention 43) |
| The definitive period of the EU's Carbon Border Adjustment Mechanism began on 1 January 2026: importers of covered goods such as iron and steel, aluminium, cement and fertilisers must now buy certificates for the emissions embedded in them. The EU imported €3.9 billion of iron and steel from India in 2024, more than from any other country | Carbon is a cost line for Indian exporters of heavy goods, and it reaches them through prices and orders (invention 44) |
| India's Carbon Credit Trading Scheme set emission-intensity targets in October 2025 for aluminium, cement, chlor-alkali and pulp and paper plants, and in January 2026 for refining, petrochemicals, textiles and secondary aluminium, covering around 490 obligated entities; plants that beat their targets earn tradable certificates | Each plant's target and its gap to the target can be priced (invention 44) |
| SEBI's 2023 framework brings a core set of sustainability figures, including greenhouse-gas emissions, under reasonable assurance in steps by company size, reaching the top 1,000 listed companies in 2026–27 on the original path; a 2025 revision relaxed parts of it | Emissions data for listed companies are becoming auditable (invention 44) |
| WRI's Aqueduct 4.0 publishes baseline water stress (withdrawals as a share of renewable supply) and other water-risk indicators for river basins worldwide, with projections to 2030, 2050 and 2080 | Every plant can be given a water and flood score from its location (invention 44) |
| The state has reset whole industries: in October 2019 the Supreme Court upheld a wide definition of telecom revenue, leaving operators with dues reported at over ₹1.56 lakh crore; in September 2014 it cancelled 214 of 218 coal block allocations; a 2012 law taxed indirect transfers retrospectively until Parliament withdrew it in August 2021; and a windfall tax on crude producers and fuel exporters, imposed on 1 July 2022, was scrapped on 2 December 2024 | Exposure to the state's levers must be measured and priced (invention 45) |
| Ceiling prices applied to 935 scheduled drug formulations on 1 December 2025 under the Drugs (Prices Control) Order, 2013. Since November 2024, central public sector enterprises are expected to pay an annual dividend of at least 30% of profit after tax or 4% of net worth, whichever is higher | Administered prices and a majority owner's dividend policy are part of the investment case (invention 45) |
| A bank must disclose divergence when the RBI finds more bad loans or provisions than the bank reported, beyond set thresholds, tightened for commercial banks from 2023–24 to 5% of reported profit before provisions or 5% of reported incremental gross NPAs. In November 2023 the RBI raised risk weights on most unsecured consumer credit from 100% to 125%, and on bank lending to NBFCs rated A or better by 25 percentage points. From 1 April 2027 commercial banks move to expected-credit-loss provisioning | Lenders need tests of their own, and the regulator's actions are signals (invention 46) |
| The US FDA's Data Dashboard publishes final inspection classifications (NAI, VAI and OAI), inspection citations, warning letters, seizures and injunctions, with programmatic access; import alerts for foreign firms appear on its firm profile pages. The FDA warns that the database is not a complete list of inspections | Plant-level regulatory findings for every Indian exporter to the US can be followed week by week (invention 47) |
| In November 2019 SEBI found that Karvy Stock Broking had pledged clients' securities and moved them using the power of attorney clients had given it; in April 2023 it barred Karvy and its promoter from the market for seven years | A broker's statement is not proof of what you own (invention 48) |
| Since August 2022 depositories can act as Financial Information Providers in the Account Aggregator framework, so demat holdings can be shared with the owner's explicit consent. Since 1 February 2025 qualified stock brokers must offer trading with funds blocked in the client's bank account through UPI, or a three-in-one account. Brokers return clients' unused funds on the first Friday or Saturday of each month or quarter, at the client's choice | Holdings can be checked against an independent record, and idle cash at the broker can be kept small (invention 48) |
| In April and again in June 2024 the NSE warned investors about deepfake videos of its MD and CEO recommending stocks. Since 2022 Indian operators must bar SMS on a replacement SIM for 24 hours, to blunt fraud that captures one-time passwords after a SIM swap | Faces, voices and SMS codes no longer prove who is giving an instruction (invention 49) |
| Web Authentication Level 3, the W3C standard behind passkeys, became a W3C Recommendation in August 2026. NIST published FIPS 204 (ML-DSA), a signature standard designed to stay secure against large quantum computers, in August 2024 | Owner instructions can be signed in a way that cannot be phished, and the ledger's signatures can be made to last (invention 49) |
| Cedar, an open-source authorisation language used in AWS products, was designed so that its policies translate soundly and completely into logic for automated analysis; its implementation is checked against formal models, a process that found and fixed bugs before release | A constitution written as analysable policy can be proved to have the properties you signed for (invention 50) |

| Finding | What it means for SANJAYA |
|---|---|
| In April 2026 the US banking agencies replaced their 2011 model-risk guidance (SR 11-7) with SR 26-2, a more principles-based and materiality-driven framework. Effective challenge stays at its centre: critical review by people with the competence, incentives and influence to force a change | Every model SANJAYA runs gets the governance that the best-run banks apply to theirs (invention 51) |
| ISO/IEC 42001, published in December 2023, is the first management-system standard for AI. NIST's AI Risk Management Framework (January 2023) organises the work into four functions: govern, map, measure and manage | AI governance can follow recognised standards instead of invented ones (invention 51) |
| SEBI consulted in June 2025 on principles for responsible use of AI and machine learning, with model governance the first of five pillars. Reports in August and November 2026 said final guidelines would follow, with human oversight, kill switches and data controls among the expected requirements | SANJAYA already has all three by design, and maps itself to the final text when it appears (invention 51) |
| METR found that the length of tasks frontier AI agents complete with 50% success has doubled about every seven months since 2019. If the trend held, which its authors caution it may not, agents would succeed half the time at tasks that take a person a working month somewhere between mid-2028 and mid-2031 | Capability will arrive faster than any fixed plan can predict, so SANJAYA needs a way to absorb it safely, task by task (invention 53) |
| Models are retired to make room for new ones: Anthropic committed in November 2025 to preserving the weights of its publicly released models, while noting that retiring them is still needed to serve new ones. Models built under India's IndiaAI Mission, from Sarvam AI, BharatGen and Gnani.ai, were unveiled in February 2026; BharatGen's is designed for 22 Indian languages | No system meant to last decades should depend on one model's lifetime, and Indian models may win on Indian-language work (invention 52) |
| In Buffett's ten-year bet (2008–2017), an S&P 500 index fund compounded at about 7.1% a year against about 2.2% for a basket of funds of hedge funds. His 2013 letter told the trustee of money left for his wife to put 90% of it in a very low-cost S&P 500 index fund | A Buffett-style system must beat a cheap index fund after all its own costs, or give way to it (invention 54) |
| The 2020 GIPS standards require time-weighted returns, which remove the effect of a client's deposits and withdrawals, and allow money-weighted returns only in narrow cases, such as closed-end funds whose manager controls the cash flows | Time-weighted returns judge SANJAYA's skill; money-weighted returns, reported beside them, show how you actually fared (invention 55) |
| Indian courts had more than five crore cases pending in 2026, about 96,000 of them in the Supreme Court, where more than 10,000 have waited over ten years. Under the insolvency code, creditors have realised about a third of admitted claims through approved resolution plans, and resolution has averaged around 740 days against a statutory limit of 330 | Litigation is a large, slow and under-disclosed risk that must be tracked case by case (invention 56) |
| The best-known withdrawal rule, a first-year withdrawal of 4% then adjusted for inflation, came from US data on a portfolio of half stocks and half bonds (Bengen, 1994), and its author later described it as a worst case for the United States | Indian withdrawal rates must come from Indian data, inflation and taxes (invention 57) |

### AI. Pre-mortem: 46 ways it could fail (Chapter 23)

| Failure mode | Early warning | Safeguard |
|---|---|---|
| **Scope explosion** (the most likely failure) | Many half-built engines, nothing end to end | Strict phase gates; the minimum viable path in 21.3; finish before widening |
| Data licensing breach | Using scraped exchange data | Licensed sources only; source registry with terms recorded |
| Look-ahead leakage | Backtests that look too good | Time Machine, time-travel tests, code checks |
| Overfitting | Big gap between replay and paper results | The gauntlet, trial registry, deflated statistics, consistency across sub-periods |
| LLM hallucination or injection | Uncited claims, odd sentiment spikes | Schemas, citations, quarantine, no trading tools for readers, a deterministic decision engine |
| Value traps | Cheap companies that stay cheap or get cheaper | Moat and management grades; the balance-sheet test; baskets for bargains; the three-year time limit on value positions |
| Overpaying for quality | Buying great companies at any price | The buy-below rule in the kernel; the froth brake (M4); patience backed by the reserve |
| Runaway buying in a crash | Dry powder gone in the first days of a long fall | Stages tied to drawdown and valuation; the 5% daily cap; checks for company-specific news; buy-below prices that do not fall with prices |
| Thesis drift and anchoring | Holding on after the facts changed | Falsifiers on every thesis card; quarterly thesis checks; the inversion lens; post-mortems |
| Concentration blow-up | One holding or group dominates the result | The 15% cost cap, the 25% trim rule, sector and group limits, the forensic radar |
| A standing order fills into bad news | A fill just after a company-specific shock | Cancellation within seconds of a red flag; first tranche only; a freeze after any fill until the cause is checked |
| Autonomy without attention | You stop reading letters and notices | Quarterly ramp steps need your signature; brakes drop autonomy and ask for a review; the daily login keeps you in the loop |
| Missed logins or broker session failures | Days in standing-orders-only mode | Reminders; standing orders that work without a session; logged and reviewed monthly |
| Execution errors | Duplicate or oversized orders | Idempotency keys, Risk Kernel limits, notices, kill switch, reconciliation twice a day |
| Broker or regulatory changes | API notices, new circulars | Broker abstraction layer, compliance tests, quarterly review |
| Costs run away | LLM or data bills rising | Budgets, routing with evals, caching, Batch API |
| Emotional override or over-trust | Frequent vetoes, or none ever | Vetoes scored against the system's decision; the owner's letter shows both |
| Credential theft | Unusual logins | Vault, IP allowlisting, a human two-factor login every day, least privilege |
| A single person holds all knowledge | Undocumented decisions | Decision records, runbooks, data dictionary, model cards |
| Integrating hyped projects | Components adopted for their stars or their buzz | Law 13: challengers first, influence only from the ledger |
| A malicious, buggy, abandoned or relicensed upstream project | Unexpected network calls, failed builds, a changed licence | The policy in 13.6: pinning, reading, sandboxing, no secrets, no order tools, a yearly licence audit |
| Order tools reaching an agent | An agent connected to an order-capable broker MCP server | No broker MCP server in any agent; a hook that denies order tools; orders only through the execution service |
| A market-structure change breaks a playbook | Live results drift after a rule change | Session rules as code (6.7); playbooks revalidated on post-change data |
| Overfitting to the Proving Ground | SANJAYA tuned to beat its challengers rather than the market | Pre-registered seasons, frozen versions, the index and simple rules as permanent contestants; live results, not replays, decide the Crown |
| Frontier sprawl | Version 4 to 7 inventions started before the core works | Waves behind the phase gates (26.8, 27.6, 28.5, 29.9); version 4's wave 1 protected first; nothing in a later wave before its gate; at most three frontier inventions under construction at once |
| A data source used against its terms | Triangulation or people data gathered by scraping a portal | Licensed or official feeds only (26.2, ADR-041); every source's terms recorded in the source registry |
| False accusations | The people graph or the candour meter flags an honest company or person | Scores raise questions, never decide; every flag shows its evidence; bias by language and accent measured |
| The invention engine overfits | Many evolved variants that fail out-of-sample | Every candidate a counted trial; deflated statistics; the locked holdout; new hypotheses restart at G0 |
| The owner cannot respond | Missed logins, unanswered notices for days | The owner continuity protocol: safe mode, then a sealed letter to your nominee (26.5) |
| Limits creep upward | Expansion steps taken on thin evidence | The Earned Expansion Charter: pre-registered evidence for every step, your signature for the large ones, invariants that never move |
| Alternative data seduces | Satellite or complaint signals start driving decisions on thin evidence | Corroboration only, never a sole trigger (27.2); scored on the ledger like any other signal; satellite work held to wave 3 |
| A wrong verdict | The claims court clears a company that proves fraudulent, or condemns an honest one | Unresolved fraud claims send a company to the too-hard pile; verdicts private and scored against outcomes; the M6 playbook capped and gated |
| Insider information | A field visit or conversation brings in unpublished price-sensitive information | The UPSI firewall: restricted list at once, standing orders cancelled, notes sealed until the information is public (27.4) |
| A poisoned dependency | An upstream package or build step is tampered with | The supply-chain fortress: hash-pinned dependencies, signed provenance, reproducible kernel builds and Scorecard gates (27.5) |
| Loosening under pressure | A limit loosened after a winning streak or during a drawdown | The owner's board: a 30-day cooling-off period and an independent reader's acknowledgement for every loosening (27.5) |
| A hidden dependency | One customer, supplier or country turns out to carry the thesis | The dependency map: links read from disclosures, and a shock propagated to every linked holding (28.2) |
| A policy shock | A ruling, levy or price control resets an industry's economics | The state exposure engine: exposure measured and priced as tail risk before buying (28.3) |
| A custody failure | Holdings at the depository differ from the broker's statement or the ledger | The custody sentinel: three-way reconciliation after every settlement day, no pledges and little idle cash at the broker (28.4) |
| An impersonated owner | A call, video or message that seems to come from you asks for a change | The owner's shield: only passkey-signed instructions change anything, and a duress PIN freezes trading (28.4) |
| Rules drift from code | The constitution says one thing and the kernel enforces another | The constitution compiler: one analysable policy, proofs of its key properties, and a ledger replay before any amendment (28.4) |
| A silent model failure | A model drifts, decays or is quietly changed by its provider, and its errors reach decisions | The model risk office: an inventory, independent validation, monitoring and automatic demotion (29.3) |
| A provider disappears | A model is retired, repriced or withdrawn, or its terms change | Model independence: two hosted providers and an open-weight model behind one interface, with a quarterly fallback day (29.3) |
| Activity without value | Years of work and cost that do not beat a cheap index fund | The index twin: the gap shown in every report, and a constitutional fallback to the index (29.4) |
| Flattering numbers | Returns reported in a way that hides costs, taxes or the timing of deposits | The performance standard: GIPS methods, after costs and taxes, reproducible from the ledger and checked each year (29.4) |
| A case nobody saw | A court or tribunal case changes a holding's value before the company discloses it | The litigation radar: cases matched to companies from official cause lists, orders and licensed data (29.5) |
| A forced sale | Money is needed in a crash and holdings are sold below their value | The life ledger: needs scheduled, and a reserve sized to them and tested on Indian crisis paths (29.5) |

### AJ. Decision log: ADR-001 to ADR-068 (Appendix B)

| ID | Decision | Reason |
|---|---|---|
| ADR-001 | Python 3.12 with `uv` | Widest ML library support; fast, reproducible environments |
| ADR-002 | PostgreSQL with pgvector, plus a Parquet and DuckDB lake; no separate graph database at first | Fewer moving parts; graph tables in Postgres are enough until traversal needs grow |
| ADR-003 | Dagster for orchestration | Date-partitioned assets, lineage and backfills suit point-in-time pipelines |
| ADR-004 | Gradient-boosted rankers as the primary model family; deep models must earn their place | Best evidence-to-effort ratio in equity cross-sections |
| ADR-005 | Cross-sectional 1–12 month targets instead of next-day prices | Where predictability, capacity and tax efficiency meet |
| ADR-006 | No speculative derivatives; hedges only, from Phase 6, opt-in. *The hedging part is superseded by ADR-021: no derivatives at all.* | SEBI loss data, higher STT from April 2026, tail risk |
| ADR-007 | Claude Opus 5.5 as the default LLM on every route; Batch API for bulk work; route changes only after evals and only by your decision | Quality first, with a measured path to lower cost |
| ADR-008 | A deterministic Risk Kernel, separate from all AI | Safety, auditability, resistance to prompt injection |
| ADR-009 | Licensed and official data only; no scraping of exchange websites | Legal durability |
| ADR-010 | Streamlit first, Next.js later | Speed of iteration now, polish once the core is proven |
| ADR-011 | Six desks with charters, limits and earned capital replace static sleeves. *Superseded by ADR-020.* | Accountability for every strategy; capital follows the forward record |
| ADR-012 | Swing and intraday desks only behind the strictest gates; intraday fully cash-funded and flat by 15:15. *Superseded by ADR-021.* | SEBI's intraday loss data, Indian costs, and the real chance that no edge survives |
| ADR-013 | A Claude skill pack and MCP server as the human interface, with no order tool for any language model | Usability without giving text a path to orders |
| ADR-014 | Third-party skills and MCP servers only under the policy in 13.6 | Supply-chain risk near money |
| ADR-015 | OpenAlgo only as an optional, separate, unmodified adapter | Broker breadth without AGPL entanglement |
| ADR-016 | Arena first: no rival idea is adopted until it beats the incumbent in the Bharat Arena. *Superseded by ADR-025 and ADR-026.* | Popularity is not evidence |
| ADR-017 | Session calendar and cost tables as dated code; execution aware of the auctions | Market structure changed several times in 2026 |
| ADR-018 | The Crown Standard, reviewed quarterly, defines "best" | Supremacy must be measured, and re-earned |
| ADR-019 | The Buffett Constitution in code: a signed mandate and twelve articles enforced as kernel checks and engine rules, changed only by the amendment process in 4.5 | A philosophy that runs as rules cannot drift the way a persona in a prompt can |
| ADR-020 | Five divisions (compounders, value, workouts, the Buffett factor and the reserve) replace the six desks | One philosophy expressed in several ways, each with its own charter, limits and record |
| ADR-021 | Swing, intraday, short-horizon event trades, derivatives and hedging are excluded; they return only by constitutional amendment | SEBI's loss data, Indian costs and Article 9 (no leverage, derivatives or shorts) |
| ADR-022 | Autonomy levels R and A0–A3; at A3, capital ramps 25%, 50% and 100%, one step per clean quarter; there is no A4 | Autonomy earned on a forward record, reversible by brakes and by you |
| ADR-023 | A daily human login with two-factor authentication on the broker's own page; never automated; if it is missed, only standing orders work that day | SEBI's two-factor and daily logout rules; credentials never stored |
| ADR-024 | Standing GTT buy-below orders for the first tranche of each wish-list company; no price-triggered sells for compounders | Patience executed at the broker; sales follow Article 11's five reasons |
| ADR-025 | Open-source projects are integrated as libraries, vendored code, services, patterns or contestants under the licence and sandbox rules of 3.2 | Build on the best available work without licence or supply-chain risk |
| ADR-026 | The Proving Ground replaces the Bharat Arena; integrated pipelines are challengers whose influence follows the ledger | Popularity is not evidence |
| ADR-027 | E12, the Intrinsic Value and Moat Engine; buy-below price = conservative value × (1 − margin of safety) | The margin of safety as a rule in code, not a feeling |
| ADR-028 | A pre-committed panic protocol for dry powder; brakes lower autonomy but never force a sale | Buy when others are fearful, by rule; never sell at the bottom because of a brake |
| ADR-029 | `request_review` replaces `propose_ticket`: a language model can ask the engine to review a company, never propose an order | Autonomy with no path from text to orders |
| ADR-030 | A quarterly and annual owner's letter, drafted from the ledger, mistakes included | Candour (Article 12) keeps you informed as autonomy grows |
| ADR-031 | Version 4 inventions enter as hypotheses at G0 and arrive in three waves behind the phase gates (26.8) | Ambition without scope explosion |
| ADR-032 | Proof-carrying research: no number reaches a decision without a proof re-executed by an independent verifier | A hallucinated figure can never reach a decision |
| ADR-033 | A provenance-typed agent runtime in which untrusted text cannot change control flow, in the style of CaMeL | Resistance to prompt injection by design, not by filters |
| ADR-034 | The two-key kernel: formal specification, model checking, two independent implementations that must agree, and run-time checks against the specification | The most important code is the most verified |
| ADR-035 | Risk is measured as the probability of permanent loss of capital, within a portfolio budget set in the mandate | Volatility is not the risk an owner cares about |
| ADR-036 | The circle of competence is a measured map, and position caps scale with SANJAYA's record in each type of business | Competence is proven, not declared |
| ADR-037 | Look-through owner earnings are the primary measure of progress | Progress is measured in businesses, not prices |
| ADR-038 | The owner continuity protocol is live before A2 | An autonomous system must be safe without its owner |
| ADR-039 | The Earned Expansion Charter: prudence limits grow only with pre-registered evidence and, for large steps, your signature; legal and safety invariants never move | No fixed ceilings, and no unsafe ones |
| ADR-040 | Evolutionary and self-improving research runs only in the sandbox, never on the kernel, the execution service, the constitution or its own evaluators | Search power without self-modification near money |
| ADR-041 | Triangulation and people data come only from licensed or official feeds, never from scraping portals | Legal durability; extends ADR-009 |
| ADR-042 | Version 5 inventions enter at G0 and arrive in waves behind the phase gates (27.6), with at most three frontier inventions under construction at once | More ideas without more scope at once |
| ADR-043 | Satellite, complaint and other alternative data corroborate or question a thesis; they never trigger an order alone | Coarse data, used honestly |
| ADR-044 | Contested allegations are judged by the claims court on primary evidence; verdicts are private, and an unresolved fraud claim sends a company to the too-hard pile | Neither the accuser nor the accused is right by default |
| ADR-045 | The UPSI firewall: possible unpublished price-sensitive information puts a company on a restricted list at once, and designated-person rules are written into the mandate | Compliance with SEBI's insider-trading regulations by design |
| ADR-046 | Intangible-adjusted figures are shown beside reported ones, and the margin of safety uses whichever basis gives the lower value | Better economics without extra optimism |
| ADR-047 | Incentive alignment and priced contingent liabilities are inputs to the management grade and to intrinsic value | Munger's incentives and India's disputes, made measurable |
| ADR-048 | Supply-chain integrity: hash-pinned dependencies, SLSA provenance, signed releases with software bills of materials, reproducible builds of the kernel and execution service, and Scorecard gates | The build chain is part of the attack surface |
| ADR-049 | Licence-typed data: every dataset carries its licence as a type, and the policy checker refuses any flow the licence does not allow | Extends ADR-041 from sourcing to use |
| ADR-050 | The owner's board: every loosening amendment waits 30 days and needs an independent reader's written acknowledgement; tightening applies at once | Protection from decisions made in euphoria or fear |
| ADR-051 | SANJAYA recommends votes on shareholder resolutions; only you cast them | Owners vote, and the vote stays yours |
| ADR-052 | Customer, supplier and country links are mapped only from disclosed or licensed data, and used for risk and thesis checks, never to trade the lag in customer news | An owner's view of dependencies, without short-term trading |
| ADR-053 | Every valuation states its runway and life-cycle stage; a price that implies faster or deeper adoption than any comparable country has seen is flagged | Growth assumptions made explicit and checked |
| ADR-054 | Climate enters valuations only as physical risk and legal cost (CBAM, CCTS), never as an ESG score | Costs, not labels |
| ADR-055 | Exposure to the state is measured and priced as tail risk; SANJAYA forecasts neither elections nor verdicts | Policy risk is real in India; prophecy is not |
| ADR-056 | A bank or NBFC becomes a candidate only after it passes the Lender X-ray | Leverage magnifies errors in reported profit |
| ADR-057 | Regulators' findings are evidence on the thesis card, never an order trigger | Official findings, used honestly |
| ADR-058 | The depository's record is the source of truth for holdings: three-way reconciliation after every settlement day, no pledges, and as little idle cash at the broker as the rules allow | A broker's statement is not proof of ownership |
| ADR-059 | Only passkey-signed instructions change anything; a duress PIN freezes trading; ledger signatures are crypto-agile, with a post-quantum scheme planned | Identity that a deepfake cannot fake |
| ADR-060 | The constitution is compiled into an analysable policy; its key properties are proved, and every amendment is replayed against the ledger before you sign it | The rules you read are the rules that run |
| ADR-061 | Every model, prompt and agent is inventoried and graded by materiality; a material one is validated independently before use and monitored after, and a breach demotes it automatically | Effective challenge, as the best-run banks practise it |
| ADR-062 | Every language-model call goes through one interface backed by at least two hosted providers and an open-weight model you control, with a quarterly fallback day | No dependence on one model's lifetime or one company's terms |
| ADR-063 | Tasks pass from you to agents only on benchmark reliability on the capability ladder, and never across an invariant | Capability absorbed as it is proved |
| ADR-064 | Every rupee has an index twin; from the fifth year of live operation, trailing it after all costs over a rolling five-year window steps autonomy down and sends new money to a real index fund | A Buffett-style system must beat a cheap index fund or give way to it |
| ADR-065 | Performance follows the GIPS methods: time-weighted for SANJAYA and money-weighted for you, after costs and taxes, nominal and real, reproducible from the ledger | Honest, comparable numbers |
| ADR-066 | Litigation data comes only from official publications and licensed providers, never through a CAPTCHA or against a site's terms | Lawful data only |
| ADR-067 | The life ledger of your needs sets the reserve and the selling order; withdrawal rates come from Indian data, and a large new need goes through the Owner's Board | Never a forced seller |
| ADR-068 | Version 7.0 closes the plan: from here it changes only through decision records backed by the ledger, the Proving Ground or a change in the law | The next version is code |

### AK. What changed from version 6.0 to 7.0 (Appendix A)

| Area | Version 6.0 (4 December 2026) | Version 7.0 (4 December 2026) |
|---|---|---|
| Structure | 28 chapters in seven parts, and 4 appendices | 29 chapters in seven parts, adding the final form (Chapter 29), and 4 appendices |
| Models | Every new model enters the Proving Ground as a contestant | Plus a model risk office on the pattern of SR 26-2, ISO/IEC 42001 and NIST's AI framework; independence from any one model or provider; and a capability ladder |
| Results | Results against the index and the Buffett-factor portfolio in the owner's letter | Plus an index twin with a constitutional fallback to the index, and performance measured to the GIPS standards |
| Risk | Priced contingent liabilities, regulators' findings and exposure to the state | Plus a litigation radar across the courts and tribunals |
| The owner | Passkey-signed instructions, a duress PIN and the Owner's Board | Plus a life ledger of needs, so that SANJAYA is never a forced seller |
| Limits | Prudence limits under the Earned Expansion Charter; invariants that never move | Every limit in the system named, with who can change it and how |
| Completeness | Three frontier rounds, each a set of hypotheses | A world-class standard, the whole system on one page, and the plan closed: from here it changes only on evidence |

### AL. Glossary: 120 terms (Appendix C)

| Term | Meaning |
|---|---|
| A0–A3 | SANJAYA's autonomy levels: shadow decisions (A0), autonomous paper (A1), live with a veto window (A2), autonomous live (A3); R is research only (8.6) |
| Account Aggregator | An RBI-regulated intermediary that passes your financial data from a provider, such as a depository, to a user you choose, only with your consent |
| AGR | Adjusted gross revenue: the revenue on which Indian telecom licence fees and spectrum charges are calculated |
| Anti-portfolio | The record of companies SANJAYA declined or failed to buy, and what each decision cost |
| ASM / GSM | Additional and Graded Surveillance Measures: exchange restrictions on stocks with unusual price or volume behaviour |
| BAB | Betting against beta: the finding that low-beta stocks have earned higher risk-adjusted returns than high-beta stocks |
| Bass model | A model of how a new product spreads, driven by innovators who adopt on their own and imitators who follow earlier buyers |
| Bitemporal | Storing both when a fact was true and when it became known |
| Buy-below price | Conservative value less the required margin of safety; the highest price at which SANJAYA may buy |
| Capital cycle | The pattern in which high returns attract capital and new capacity, which then lowers returns, while poor returns repel capital and set up a recovery |
| CAR | Cumulative abnormal return: a stock's return around an event minus its expected return |
| CAS | Closing auction session: the call auction after continuous trading that sets the official close for covered stocks |
| CBAM | The EU's Carbon Border Adjustment Mechanism: a charge on the carbon embedded in imports such as steel, aluminium, cement and fertilisers, payable since 2026 |
| CCTS | India's Carbon Credit Trading Scheme: emission-intensity targets for plants in heavy industry, with tradable certificates for those that beat them |
| Circle of competence | The businesses SANJAYA can understand and value with evidence; everything outside it is ineligible (Article 2) |
| CNC / MIS | Broker product codes for delivery positions and for intraday positions; SANJAYA uses CNC only |
| Coffee Can screen | Revenue growth of at least 10% and ROCE of at least 15% in each of the last ten years; the starting universe for compounders |
| Competence Map | For each type of business, the record of SANJAYA's own forecasts; it sets where SANJAYA may invest and how much |
| Conservative value | The 25th percentile of a company's intrinsic value range from E12 |
| Contingent liability | A possible obligation that depends on an uncertain future event, such as a disputed tax demand or a guarantee; disclosed in the notes rather than on the balance sheet |
| Cost curve | An industry's producers ranked by cash cost per unit; the highest-cost producer still needed tends to set the price floor |
| CPCV | Combinatorial purged cross-validation: many train and test splits with leakage removed |
| CRPS | Continuous ranked probability score: a score for forecasts of whole distributions |
| Crypto-agility | Being able to replace a cryptographic algorithm without redesigning the system that uses it |
| DDPI | Demat Debit and Pledge Instruction: lets the broker debit shares for sales without a separate authorisation each time |
| Diebold–Mariano test | A test of whether two forecasters' accuracy differs significantly |
| Divergence | The gap between the bad loans and provisions a bank reports and those the RBI assesses; above set thresholds it must be disclosed |
| Division | A unit of the portfolio with a charter, limits, a ledger record and earned capital: compounders, value, workouts, the Buffett factor and the reserve |
| DPCO | The Drugs (Prices Control) Order, 2013, under which ceiling prices are fixed for scheduled medicines |
| Dry powder | Cash-like reserve, held in liquid ETFs, waiting for opportunities |
| DSR | Deflated Sharpe Ratio: a Sharpe ratio corrected for the number of strategies tried |
| Duress PIN | A second PIN that appears to work normally but freezes trading and raises an alarm |
| Earned Expansion Charter | The rules by which prudence limits can grow with evidence while legal and safety invariants never change (26.6) |
| ECL | Expected credit loss: provisions for the loan losses expected in future, not only those already incurred; required of Indian commercial banks from April 2027 |
| Effective challenge | Critical review of a model by people with the competence, incentives and influence to force a change; the core of model-risk management |
| EPV | Earnings power value: the value of current sustainable earnings with no growth |
| Float | Money a business holds for a time that belongs to others, such as customer advances, deposits or insurance premiums held before claims are paid |
| GIPS | The Global Investment Performance Standards: the CFA Institute's voluntary standards for calculating and presenting investment performance |
| Golden day | A recorded market day replayed as a regression test for every change |
| GTT | Good-till-triggered: an order held by the broker until a price condition is met |
| IC, rank IC, ICIR | Correlation between forecasts and outcomes; its rank version; its average divided by its volatility |
| Import alert | A US FDA measure that lets products from a named firm or plant be detained at the border without physical examination |
| Index parking | Holding an index fund while waiting for wish-list prices, so idle money still earns the market's return |
| Index twin | A notional portfolio that puts the same cash flows, on the same days, into a low-cost index fund, as a yardstick |
| Intangible capital | Accumulated investment in research, brands, software, training and organisation, which accounting mostly expenses |
| Intrinsic value | The discounted value of the cash a business will produce for its owners over its remaining life |
| IPS / mandate | Investment policy statement: your signed goals, limits and permissions, which the constitution cannot loosen |
| Known-at | The moment information first became public |
| KPI | Key performance indicator: an operating metric, such as earnings per tonne or customer retention, that describes a business's economics |
| Life ledger | The record of what your money is for and when it will be needed, which sets the reserve and the selling order |
| Life-cycle stage | Where a company stands between start-up and decline, read here from the signs of its operating, investing and financing cash flows |
| LMSR | Logarithmic market scoring rule: an automated market maker for prediction markets whose prices are probabilities |
| Look-through earnings | The portfolio's share of the owner earnings of every company it holds; Buffett's measure of progress |
| LRS | Liberalised Remittance Scheme: the RBI scheme under which resident individuals may invest abroad, up to USD 250,000 a financial year |
| Majority of minority | Approval by shareholders who are not related parties, as required for material related-party transactions in India |
| Margin of safety | The discount to conservative value that a purchase requires: 25%–40% depending on moat and management grades (Article 6) |
| MCP | Model Context Protocol: a standard way to give AI assistants tools and data |
| Meta-labelling | A secondary model that decides whether to act on a primary signal, and at what size |
| ML-DSA | Module-Lattice-Based Digital Signature Algorithm: a post-quantum signature standard published by NIST as FIPS 204 in 2024 |
| Moat | A durable competitive advantage that keeps returns on capital above the cost of capital; forecast as the probability that ROCE stays above the hurdle for five years |
| Model checking | Exhaustively checking a formal specification for any violation of stated properties |
| Model risk | The risk of loss from decisions based on a model that is wrong or misused |
| Money-weighted return | A return that counts the timing and size of deposits and withdrawals, so it shows what the investor actually earned; XIRR is one way to compute it |
| Mr. Market | Benjamin Graham's image of a moody partner who quotes prices every day; SANJAYA uses his prices and ignores his moods (Article 7) |
| N-version programming | Building the same critical component twice, independently, and requiring the two versions to agree |
| Night-time lights | Satellite measurements of light at night, such as NASA's Black Marble product, used as a proxy for activity |
| OAI | Official Action Indicated: the US FDA's most serious inspection classification, above Voluntary Action Indicated (VAI) and No Action Indicated (NAI) |
| Odds card | The Odds Engine's estimate of a decision's odds and expected value after costs and tax, with a verdict |
| One-rupee test | Whether each rupee of retained earnings created at least a rupee of market value over time; Buffett's one-dollar test in rupees |
| Open-weight model | An AI model whose trained weights are published, so that it can run on hardware of your choosing, under its licence |
| OPS | Orders per second; SEBI's retail algo framework uses a threshold of 10 per exchange |
| Owner earnings | Reported earnings plus depreciation and other non-cash charges, less the capital spending needed to maintain the business's position |
| Owner's letter | SANJAYA's quarterly and annual letter to you, drafted from the ledger, mistakes included |
| PaRRVA | SEBI's Past Risk and Return Verification Agency framework |
| Passkey | A sign-in credential based on public-key cryptography (WebAuthn) and bound to one site, so it cannot be phished |
| PBO | Probability of backtest overfitting |
| PEAD | Post-earnings-announcement drift |
| Penetration | How widely a product is used relative to its possible market, for example insurance premiums as a share of GDP |
| Permanent loss | A fall in intrinsic value, not only in price, from which an investment does not recover |
| PIT | Point-in-time; also SEBI's Prohibition of Insider Trading regulations, depending on context |
| Pledge cliff | The share price at which lenders' margin calls on pledged promoter shares would force selling |
| Pre-open call auction | The 09:00–09:15 session that sets the opening price |
| Proof-carrying research | Research in which every number carries its query and a hash of its data, which an independent verifier re-executes |
| Provenance tracking | Labelling every value with where it came from, so that untrusted text cannot change what the system does |
| Proving Ground | The head-to-head evaluation of SANJAYA, indices, the Buffett-factor portfolio, integrated open-source pipelines, simple rules and you on identical Indian data (Chapter 18) |
| QMJ | Quality minus junk: the return of profitable, growing, safe, well-paid-out companies over their opposites |
| RAASB | Research Analyst Administration and Supervisory Body |
| Reproducible build | A build that produces bit-for-bit identical output from the same source, so anyone can check that a binary matches its code |
| Restricted list | Companies SANJAYA may not trade, for example because unpublished price-sensitive information may have been received |
| Reverse DCF | Working back from today's price to the growth it implies |
| Risk weight | The share of an exposure counted against a bank's capital; a higher weight makes a loan more expensive in capital |
| ROCE | Return on capital employed |
| Running-account settlement | The periodic return to clients of funds left with their broker, monthly or quarterly at the client's choice |
| SAR | Synthetic aperture radar: satellite radar imaging, such as Sentinel-1's, that works through cloud, by day and night |
| SAST | SEBI's takeover code (Substantial Acquisition of Shares and Takeovers) |
| SBOM | Software bill of materials: a machine-readable list of every component in a piece of software |
| Sequence risk | The danger that poor returns arrive just when money must be withdrawn, which can do lasting harm even when long-run returns are good |
| Sigstore | An open-source project for signing software and recording signatures in a public transparency log |
| Skill | A packaged set of instructions, scripts and resources that Claude loads for a task |
| SLSA | Supply-chain Levels for Software Artifacts: a framework of levels for build integrity and provenance |
| SPA test | Hansen's test for superior predictive ability, which corrects for comparing many forecasters |
| SR 26-2 | Guidance on model risk management issued by the US banking agencies in April 2026, replacing SR 11-7 of 2011 |
| STT | Securities transaction tax |
| Supplier squeeze | Funding a business by paying suppliers late; visible in rising payables days and overdue dues to small suppliers |
| Thesis card | The written case for a holding: why it is owned, what it is worth, and the falsifiers that would make SANJAYA sell |
| Time-weighted return | A return that removes the effect of deposits and withdrawals, so that it measures the manager's skill alone |
| TLA+ | A formal specification language for modelling and checking concurrent and distributed systems |
| TRI | Total-return index (includes dividends) |
| Triangulation | Checking a company's reported figures against independent traces it does not control |
| Triple-barrier method | Labelling a trade by whichever comes first: its target, its stop or its time limit |
| UPI block | Trading in which the money for a purchase stays in your bank account, blocked through UPI, until the trade settles |
| UPSI | Unpublished price-sensitive information, on which SEBI's insider-trading regulations prohibit trading |
| Value card | E12's output for a company: owner earnings, value range, conservative value, buy-below price, moat and management grades |
| Value of information | The expected improvement in a decision from knowing an answer before deciding |
| Veto window | The time between a notice of a coming order and its execution, during which you can veto or delay it |
| VWAP | Volume-weighted average price |
| Water stress | The ratio of water withdrawals to the renewable supply in a river basin, as measured by WRI's Aqueduct |
| Wish list | Companies that have passed every quality test and wait for their buy-below price |
| Workout | A special situation with a defined outcome and date, such as a buyback, open offer, delisting or merger arbitrage |
| XIRR | The internal rate of return of a series of dated cash flows, named after the spreadsheet function that computes it |

---

Sources: the plan cites 283 external sources, listed in Appendix D of MASTER_PLAN.md. This briefing reduces links to their names.
