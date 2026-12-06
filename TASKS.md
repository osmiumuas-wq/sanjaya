# TASKS: one shared list for every agent

Work top to bottom. Tick a box only when the task's tests pass and it is committed. Plan references are to `MASTER_PLAN.md`. If time is short, follow the minimum viable SANJAYA (plan 21.3).

## Plan review

- [x] P6 Evaluation research through ADR-074 and Chapter 35: five papers, four project references, six contracts and eleven executable synthetic checks. Production statistical methods and empirical validation remain open.

- [x] P5 Investment literature integration through ADR-073 and Chapter 34: 33 books, five Berkshire primary writings, evidence-depth register and 18 acceptance contracts. Plan integration only; implementation tasks below remain open.

- [x] P4 Research upgrade through ADR-072 and Chapter 33, capabilities 86–93, with three executable numerical counterexamples.

- [x] P3 Owner-requested autonomous operation design through ADR-071 and Chapter 32, capabilities 74–85.

- [x] P2 Owner-requested frontier expansion through ADR-070 and Chapter 31, capabilities 58–73.

- [x] P1 Owner-requested research upgrade through ADR-069 and Chapter 30. Implementation gates below remain pending.

## Owner tasks (only you can do these)

- [ ] O1 Choose the licensed price-history source (plan 9.2, 9.8).
  - 6 December 2026: owner selected Upstox, Angel One and FYERS as alternatives. Upstox is the first live sample candidate. The workspace has no Analytics Token configured. Angel One and FYERS need account access, explicit permitted use and sample verification. Full 20+ year inactive and delisted coverage and an independent comparison feed remain open.
  - Research updated 5 December 2026: [source comparison and unsent enquiry](docs/research/price-history-sources.md). Owner selected **LSEG**, **TrueData**, and **NSE Data & Analytics** on 5 December 2026. Browser inspection confirmed the owner's TrueData Workspace account (`HEMANTH PRASANTH`) holds `Free` (`Personal`, `15-min delayed` UI feed) with **zero API access** (separate `/products/marketdataapi` application + OTP + exchange approvals required, and `/market-data-apis` still bars virtual/paper trading). Official NSE PDFs (tariffs effective `1 April 2026`, `Non-Display Policy`, `NSE Data Sharing and Usage Policy`, Historical CM `late 1995+`, EOD CM v1.2, Masters Data v1.10) established NSE-only scope, SFTP `ports 7010/6010` + static IP + SSH RSA key requirements, and licensing clauses (`§§1.2–1.3`, `§7.4`) needing written confirmation for automated A0 research and A1 paper accounting. LSEG `Equities - Ordinary Shares EoD Historical Data` / `Datastream Data Loader` (`764,724 RICs`, from `1980` globally) requires owner contact/entity details and budget via its "Request details" form. The Upstox sample route is described above. Full archive procurement remains open.
- [ ] O2 Choose the brokers; set up DDPI and a static IP (plan 16.6, 16.7).
- [ ] O3 Draft your mandate (plan 4.1).
- [x] O4 Set your Git name and email: done for this repository only, using the same identity as the astracad project.

- [ ] O5 Identify/configure the GitHub repository, push the committed CI workflow and confirm both hosted matrix jobs pass before relying on CI. No remote is configured at T0.3; branch protection is also unverified.

## Phase 0: Foundation (weeks 1 to 3; plan 21 and 21.1)

Exit gate: at least 99.5% reconciliation with a second source, and point-in-time tests pass.

- [x] T0.1 Repository skeleton: `pyproject.toml` (uv, Python 3.12), `src/sanjaya/` packages, `tests/`, `config/`, `docs/decisions/`, ruff, pyright and pytest settings, `.env.example` (plan 19.2, 19.11).
- [x] T0.2 Development environment: WSL2 and Docker; `docker-compose.yml` with Postgres 17 and pgvector, Valkey and Dagster, with local content-addressed raw storage (plan 19.1, 19.6, amended by 30.2). Verify health checks, restart persistence and atomic object publication.
- [x] T0.3 Continuous integration: GitHub Actions workflow for ruff, formatting, pyright and pytest (plan 19.1, 19.7). Locally validated on Windows/Linux; first hosted run remains O5.
- [x] T0.4 Secrets handling: explicit settings loader, `.env` ignored by git, application-owned log redaction and safe failures (plan 19.9). Synthetic leakage tests pass; independent third-party handlers and wider infrastructure controls require later admission.
- [x] T0.5 Pin the first upstream projects under `third_party/` with review notes: pykiteconnect, docling, Arelle, Qlib (plan 3.2, 19.11, 30.2). Record exact pins, licences, transitive dependencies, external calls, tests and rollback. All four remain unadmitted: three review-only, Qlib blocked on its `gym` resolution. The offline verifier and its 13 fail-closed tests pass.
- [x] T0.6 Decision records ADR-001 to ADR-068 as files in `docs/decisions/` (plan Appendix B). All 68 are written with status, context, decision and consequences, marked superseded only where the plan marks them; ADR-069 to ADR-074 are indexed beside them. A fail-closed test keeps the plan's register, the files and the index in agreement.
- [x] T0.7 First TLA+ specification of the order state machine (plan 26.5, invention 19). `formal/OrderStateMachine.tla` models the six decision states from new to fill with the veto window, standing orders and the kill switch; TLC checks six invariants over 182,684 states, and four mutants prove each guard load-bearing. The tools are pinned by SHA-256 and not committed; the checker runs the same in CI.
- [x] T0.8 Security master, trading calendar and corporate actions (engine E1; plan 21.1, week 2). `src/sanjaya/secmaster/` refuses contradictory identity records, resolves dated symbols, names and listing state, knows only declared holidays and special sessions, and adjusts past closes backward without look-ahead. 31 new tests; synthetic fixtures only; mergers/demergers refused because their cost split belongs to the tax ledger.
- [x] T0.9 Session calendar and cost tables covering every change in plan 6.7, each with its primary source link, effective date, review date and unresolved status where applicable (plan 6.4, 6.7, 30.7).
  - Completed 5 December 2026: `config/market_structure.json` and `src/sanjaya/execution/market_structure.py` register all nine 6.7 breaks and nine cost components, with 20 tests. All breaks and all seven market charges are verified against primary NSE, SEBI and BSE documents; brokerage and the depository charge are contractual parameters. The block date is the circular's 8 December 2025, not the plan's 7 December. The baseline and live timetables remain empty placeholders.
- [ ] T0.10 Load end-of-day price history from the source chosen in O1 (plan 9.2).
  - 6 December 2026: added the [owner-run Upstox V3 sample fetch](docs/vendor-eod-adapters.md#fetch-an-upstox-sample) and offline Angel One and FYERS request planning, decoding and receipt replay. FYERS also supports snapshot replay with a dated series check. Angel One snapshot admission requires independently verified dated token mappings. The live sample remains pending on an Analytics Token and a dated identity. Fresh PostgreSQL schema supports comparator receipt registration. Existing volumes need a migration before registration.
  - Offline preparation completed 5 December 2026: TrueData, GDFL and Upstox V3 EOD request plans and response codecs, 58 synthetic tests; see [adapter contracts](docs/vendor-eod-adapters.md). Immutable raw/receipt storage and verified replay support all three providers with 23 synthetic tests. Historical security-master binding (`plan_queries`, `verify_batch_identity`), atomic Time Machine receipt acceptance (`accept_eod_receipt`) and `ObjectStore`-verified snapshot-index replay (`export_time_machine`, `replay_time_machine`) added in `ingest/exchange/acceptance.py` with 9 synthetic tests. PostgreSQL 17 DDL (`config/postgres-init.sql`) and repository helpers (`src/sanjaya/ingest/exchange/pg_store.py` + `src/sanjaya/ledger/audit.py`) added for `raw.eod_receipts`, `timemachine.snapshots`, `timemachine.source_versions`, `market.*` cash-equity tables, and `ledger.audit_log`/`restore_reports`. Browser and primary-PDF verification on 5 December 2026 confirmed the TrueData Workspace `Free` account has zero API access and neither NSE Data & Analytics nor LSEG has an active contract/onboarding or sample dataset yet, so real archive ingestion remains blocked on O1 procurement.
- [x] T0.11 Time Machine API with explicit public-history and observed-history modes, immutable snapshot manifests and the late-arrival/revision fixtures (plan 8.3, 30.3).
  - Completed 5 December 2026: `src/sanjaya/time_machine.py` and 19 tests implement the 30.3 fixture, manifest pinning, transitive supersession, equal-time conflicts and backfill. In-memory only; no parser, database or HTTP API.
- [x] T0.12 Data-quality dashboard and `sanjaya-doctor` v0 (plan 13.2).
  - Completed 5 December 2026: `src/sanjaya/quality.py` scans bar batches for schema, ISIN, finite/positive prices, OHLC order, duplicates, future dates, freshness and calendar gaps. `src/sanjaya/doctor.py` adds the honest status model, JSON output, exit codes and an escaped static HTML dashboard; it can consume a T0.14 reconciliation report and refuses a different cutoff. 29 tests across quality and doctor. Unavailable ledger, hash-chain, Risk Kernel and standing-order checks stay `unavailable`, never `pass`.
- [ ] T0.13 First golden day recorded; first Streamlit pages (plan 21.1, week 3).
- [ ] T0.14 Exit-gate check: reconciliation with a second source of at least 99.5%; point-in-time tests pass. Report denominators, missingness and critical invariant results, and measure a restore against the RPO/RTO (plan 30.6, 30.8).
  - Core started 5 December 2026: `src/sanjaya/reconciliation.py` computes an explicit primary denominator, missing/mismatched coverage, extra-secondary warnings and a fail-closed 99.5% status, with a JSON/text CLI, 21 core tests and 6 doctor integration tests. Follow-up correction: error findings now fail CLI/doctor acceptance even when numeric coverage passes, with ten new synthetic consumer cases.
  - Restore-drill core added 5 December 2026: `src/sanjaya/restore.py` (`capture_restore_manifest`, `verify_restore`, `run_restore_drill`, `RestoreReport`, `sanjaya-restore` CLI) verifies `ObjectStore` manifest completeness, full `replay_time_machine` commit/fact reconciliation, and 15-minute RPO (`900s`) / 1-hour RTO (`3600s`) limits, with `--restore` wired into `src/sanjaya/doctor.py` (10 restore tests + 3 doctor tests). The real 99.5% measurement, independent second source, live Postgres WAL/base-backup drill and point-in-time exit gate remain open awaiting O1.

## Phase 1 start (week 4; plan 21.1)

- [ ] T1.1 Filings pipeline v0.
  - Core v0 implemented 5 December 2026: `src/sanjaya/ingest/exchange/filings.py` (`FilingMetadata`, `archive_filing`, `restore_filing`, `accept_filing`, `is_red_flag_category`, `detect_filing_discrepancy`, `check_filing_discrepancies`) with immutable raw+receipt `ObjectStore` archival, `SecurityMaster` binding, bitemporal `TimeMachine` acceptance/quarantine (`mode="public"` vs `mode="observed"`), Chapter 30.4 Carraro cross-format audit-status conflict detection, and `5` synthetic tests (`tests/unit/test_filings.py`). Live exchange announcement feed transport awaits vendor/official connector wiring.
- [ ] T1.2 XBRL results parser v0 for the Nifty 500. Pin taxonomy bundles, replay offline and test dimensions, units, nil/zero, duplicates and PDF/XBRL corrections (plan 30.4).
  - Offline parser core implemented 5 December 2026: `src/sanjaya/ingest/exchange/xbrl.py` (`TaxonomyBundle`, `DEFAULT_IND_AS_BUNDLE`, `parse_xbrl_results`, `check_income_consistency`, `reconcile_xbrl_and_pdf_assertions`, `accept_xbrl_results`, `PdfAssertion`) with XML DTD/entity rejection, explicit/typed dimensions, divide units, scale/decimals rounding arithmetic, `zero` vs `xsi:nil="true"` separation, conflicting-duplicate quarantine, Chapter 30.4 Carraro XBRL-vs-PDF mismatch handling, and `5` synthetic tests (`tests/unit/test_xbrl.py`). Live Nifty 500 gold-set XBRL filings await exchange dataset procurement (`O1`).
- [ ] T1.3 The first annual reports parsed.
  - Offline extraction core implemented 5 December 2026: `src/sanjaya/ingest/exchange/annual_report.py` (`PageText`, `segment_annual_report`, `parse_annual_report`, `diff_risk_sections`, `score_gold_annotation`, `accept_annual_report`) with E6 section localisation (MD&A, Auditor's Report/CARO, RPT, Contingent Liabilities, Risk Factors), OCR-scan tracking, cross-year unit normalisation (`units`/`thousands`/`lakhs`/`crores` -> INR), YoY risk diff, Chapter 30.4 gold scoring, and `3` synthetic tests (`tests/unit/test_annual_report.py`). Live PDF/OCR extraction awaits `docling` admission (`T0.5`) and real annual report corpora.
- [ ] T1.4 The first point-in-time fundamentals and the Coffee Can screen. Apply Chapter 34 L13: annual-condition, missing-filing and delisted-cohort fixtures; an average cannot substitute for each required year.
  - Core engine implemented 5 December 2026: `src/sanjaya/engines/fundamentals.py` (`AnnualFundamental`, `select_point_in_time_fundamentals`, `compute_roce`, `compute_roe`, `cash_conversion`, `evaluate_coffee_can`, `run_coffee_can_cohort`) enforcing dissemination-time cutoffs, consolidated preference, lender `ROE` vs general `ROCE`, separate per-year evaluation without averaging, missing/quarantined insufficient-evidence tracking and delisted-cohort preservation (`4` tests in `tests/unit/test_fundamentals.py`). Live Nifty 500 empirical data awaits `O1`/`T1.2` vendor datasets (`L13` full empirical baseline comparisons remain open).
- [x] T1.5 Plugin skeleton with `sanjaya-stock360` v0.
  - Completed 5 December 2026: `skills/plugin.json` (`read_only: true`, `order_tools_allowed: false`), `skills/sanjaya-stock360/SKILL.md`, `skills/sanjaya-stock360/schemas/stock360-v0.schema.json`, `src/sanjaya/mcp/registry.py` (`ReadOnlyMcpRegistry`, `ForbiddenToolError`, Chapter 13.3 `SkillStateEnvelope`, `verify_state_envelope`, `load_plugin_manifest`), and `src/sanjaya/mcp/stock360.py` (`Stock360Dossier`, `build_stock360`, `build_stock360_state_envelope`, `register_stock360_tool`) with `4` tests (`tests/unit/test_stock360.py`). Keeps unprocured `price_history`, `knowledge_graph` and `valuation_card` explicitly `unavailable` until O1 and later engines.

Phase 3 must include sealed experiment cohorts, holdout exposure tracking and maturity/coverage scoring (30.5). Phase 4 must include the balanced paper journal, transactional outbox and crash/recovery matrix (30.6). Promotion gates are cumulative as specified in 30.8.

Later phases: add the next phase's tasks from plan Chapter 21 when this list is nearly done.

## Autonomous operation delivery queue

Schedule these tasks after their Chapter 32.7 prerequisites and before unattended A0/A1 admission. Early synthetic contracts may precede base-system delivery. Required base work from the frontier queue takes precedence over a blocked integration. Keep one active task and the global three-invention work-in-progress limit. O1–O3, configured delegation and budgets are required for external operation.

- [ ] A74 Autonomous obligation planner (Chapter 32, capability 74).
- [ ] A75 Durable workflow supervisor (Chapter 32, capability 75).
- [ ] A76 Scoped authority leases (Chapter 32, capability 76).
- [ ] A77 Continuous prerequisite assessment (Chapter 32, capability 77).
- [ ] A79 Concurrent resource governor (Chapter 32, capability 79).
- [ ] A82 Outcome reconciliation (Chapter 32, capability 82).
- [ ] A78 Verified recovery catalogue (Chapter 32, capability 78).
- [ ] A80 Evaluated continuity routing (Chapter 32, capability 80).
- [ ] A85 State explanation and owner handover (Chapter 32, capability 85).
- [ ] A83 Incident learning with release control (Chapter 32, capability 83).
- [ ] A81 Autonomous research lifecycle (Chapter 32, capability 81).
- [ ] A84 Autonomous operations scorecard (Chapter 32, capability 84).

A84 requires integration fixtures, independent expected-work accounting, registered SLO and coverage floors, and 30 consecutive days of operational observation. All longer strategy and promotion gates continue to apply.

## Frontier delivery queue

Start after the prerequisites in Chapter 31.7. The global limit is three frontier inventions under construction across all chapters, with one task actively edited at a time. F68's dependency and invalidation foundation precedes admission of F58–F61. Early experiments remain synthetic and offline until their named base inventions pass acceptance, including Phase 6 dependencies. Each item requires its registered comparison and rollback conditions before admission.

- [ ] F68 Evidence correction propagation (Chapter 31, capability 68).
  - Offline dependency DAG, stale-generation guard and atomic generation store added 5 December 2026: `src/sanjaya/ledger/propagation.py` (`ArtifactNode`, `EvidenceCorrection`, `GenerationSnapshot`, `PropagationReport`, `InFlightDossierHandle`, `EvidencePropagationGraph`) with `3` tests (`tests/unit/test_propagation_f68.py`) covering mid-dossier correction blocking stale commits, transitive stale marking, simultaneous corrections with topological recomputation and cost reporting, historical generation replay preservation when restoring a superseded source, missing dependency refusal, and cyclic lineage rejection. PostgreSQL persistence and orchestration runtime wiring remain open.
- [ ] F58 Entity identity with uncertainty (Chapter 31, capability 58).
  - 6 December 2026: added the [synthetic offline contract](docs/superpowers/plans/2026-12-06-f58-entity-links.md) for dated candidates, reviewed links, labelled error counts and F68 correction replay. E1 and People Graph integration, typed resolver merge/split events, the registered real-data comparison and admission remain open.
- [ ] F59 Evidence independence analysis (Chapter 31, capability 59).
  - 6 December 2026: added the [synthetic offline provenance contract](docs/superpowers/plans/2026-12-06-f59-evidence-origins.md). Reports documents, canonical origins, evidenced groups, conflicts and unresolved lineage as of a cut-off. Real source lineage review, the registered comparison and Claims Court integration remain open.
- [ ] F60 Semantic disclosure changes (Chapter 31, capability 60).
- [ ] F61 Disclosure coverage and missingness (Chapter 31, capability 61).
- [ ] F62 Causal assumption dossiers (Chapter 31, capability 62).
- [ ] F63 Uncertainty decomposition (Chapter 31, capability 63).
- [ ] F64 Reverse stress search (Chapter 31, capability 64).
- [ ] F65 Decision stability analysis (Chapter 31, capability 65).
- [ ] F66 Disagreement attribution (Chapter 31, capability 66).
- [ ] F67 Prospective decision alternatives (Chapter 31, capability 67).
- [ ] F70 Change-impact experiments (Chapter 31, capability 70).
- [ ] F71 Adversarial scenario generation (Chapter 31, capability 71).
- [ ] F72 Reproducible research capsules (Chapter 31, capability 72).
- [ ] F73 Operator attention and degraded operation (Chapter 31, capability 73).
- [ ] F69 Research budget allocation (Chapter 31, capability 69).

## Issuer economics and validation queue

Use the prerequisite order in Chapter 33.6. Independent labels and the minimal synthetic reference checks precede empirical model admission. Existing foundation and autonomy prerequisites govern scheduling.

- [ ] M86 Financial statement reconciliation (Chapter 33, capability 86).
  - Offline arithmetic core added 5 December 2026: `src/sanjaya/engines/accounting.py` adds `AccountingScopeMeta` (entity, basis, currency, scale, period, `known_at`, source vintage and framework), cash, equity, retained-earnings, PP&E and debt bridges, declared rounding tolerance, and the four statuses. `tests/unit/test_accounting.py` has 31 tests covering M86/L02/L05, including missing terms, non-finite amounts and the 2 residual from an omitted exchange effect. Actual-versus-forecast provenance, E2/E12 integration, bank/insurer-specific equations and real filings remain open.
- [ ] M87 Consolidation and ownership attribution (Chapter 33, capability 87).
  - 6 December 2026: added the [offline group-income and equity-method bridges](docs/superpowers/plans/2026-12-06-m87-consolidation.md) with independently declared perimeter windows, sourced eliminations and reconciliation of direct member and associate contributions. Nested ownership, acquisition/disposal accounting, real inputs and admission remain open.
- [ ] M88 Per-share earnings reconstruction (Chapter 33, capability 88).
  - 6 December 2026: added the [offline EPS ledger](docs/superpowers/plans/2026-12-06-m88-per-share.md) with sourced day weights, treasury shares, separate split and bonus vintages and sequential dilution. Filing and corporate-action ingestion, E12 integration and validation against real disclosures remain open.
- [ ] M91 Independent outcome adjudication (Chapter 33, capability 91).
  - 6 December 2026: added the [offline reference-freeze and comparison contract](docs/superpowers/plans/2026-12-06-m91-independent-labels.md). Records the blinded reference declarations and source lineage, blocks shared processing and keeps disputed or missing endpoints in the denominator. The licensed gold set, external custody, registry integration and admission remain open.
- [ ] M92 Blinded synthetic issuer histories (Chapter 33, capability 92).
  - Offline blinded generator and commitment ledger added 6 December 2026: `src/sanjaya/research/synthetic_histories.py` (`CandidateVisibleBundle`, `SealedTruthBundle`, `FrozenCandidateOutput`, `BlindedCohortRegistry`, `generate_blinded_issuer_history`, `compute_salted_commitment`, `inject_named_fault`, `evaluate_fault_detection`, `verify_no_production_engine_imports`) with `6` tests (`tests/unit/test_synthetic_histories_m92.py`) verifying salted SHA-256 commitment separation, freeze-before-reveal, fresh-seed enforcement for adaptive descendants, 2-for-1 split invariance, independent detection of all four named fault mutations (`unit_scaling_fault`, `closing_shares_fault`, `lookahead_time_fault`, `unpropagated_correction_fault`), and zero imports of production calculation engines. Separate access-controlled evaluation storage and full pipeline integration remain open.
- [ ] M89 Frozen reference classes (Chapter 33, capability 89).
  - Offline frozen cohort contract and Beta-Binomial pooling evaluator added 6 December 2026: `src/sanjaya/odds/reference_classes.py` (`CohortMemberRecord`, `ReferenceClassCohort`, `GroupPoolingEstimate`, `PoolingComparisonReport`, `GroupQueryResult`, `SplitOverlapReport`, `compare_pooling_estimators`, `reclassify_member_new_version`, `query_reference_group`, `check_group_split_overlap`) with `2` tests (`tests/unit/test_reference_classes_m89.py`) covering 1-of-1 sparse uncertainty retention and shrinkage, non-destructive versioned reclassification, unseen-group abstain/fallback policies that never bypass maturity gates, and issuer + business-group split-overlap detection. Life-Cycle Classifier/Competence Map integration and Stan/PyMC empirical runs remain open.
- [ ] M90 Competing outcomes and missing-outcome sensitivity (Chapter 33, capability 90).
  - Offline competing-incidence and assumption-free missingness bounds added 6 December 2026: `src/sanjaya/research/competing_outcomes.py` (`CompetingOutcomeContract`, `CaseFollowUp`, `SensitivityScenario`, `CompetingIncidenceReport`, `SensitivityEvaluation`, `MissingOutcomeBoundsReport`, `compute_competing_incidence`, `compute_missing_outcome_bounds`) with `2` tests (`tests/unit/test_competing_outcomes_m90.py`) verifying the 10-entered / 6-withdrawn / 4-completed (`0.4`, never `1.0`) competing-incidence oracle, sum-of-causes `<= 1`, exact `[0.2, 0.6]` assumption-free bounds for 2-success / 4-failure / 4-missing-mature keeping threshold `0.5` `unresolved`, sensitivity-scenario flip detection, and strict separation between `still_open` pending targets and `unknown_ascertainment` missing mature outcomes. Live outcome-ledger and event-tracker integration remain open.
- [ ] M93 Simulator suitability by intended use (Chapter 33, capability 93).
  - Offline validity contract, negative-control verifier and intended-use gate added 6 December 2026: `src/sanjaya/backtest/simulator_suitability.py` (`SimulatorValidityContract`, `PanelObservation`, `IssuerHistoryPanel`, `PanelStatistics`, `NegativeControlResult`, `SimulatorSuitabilityReport`, `compute_panel_statistics`, `build_circular_shift_negative_control`, `build_iid_shuffle_negative_control`, `evaluate_negative_control`, `build_block_bootstrap_challenger`, `evaluate_simulator_suitability`) with `3` tests (`tests/unit/test_simulator_suitability_m93.py`) verifying that marginal-only models fail `joint_risk_probability` while still supporting `hypothetical_stress_scenario`, within-regime circular-shift negative controls preserve persistence and reduce cross-issuer shock clustering whereas destructive i.i.d. shuffles are rejected and block joint-risk admission, common-time block-bootstrap challengers pass all checks, and extra synthetic paths never inflate `historical_sample_size` past `min_historical_periods`. Licensed Indian multi-issuer panels and flight-simulator runtime wiring remain open.

## Literature integration checks

These checks extend existing tasks and capabilities under Chapter 34; they do not create a parallel build or increase the 93-capability inventory. Use the existing phase prerequisites and one active task. L01 comes first. Numerical methods need directly inspected lawful method text or a separately documented derivation, then an independent oracle. Completing a synthetic example alone does not complete the integration task. All empirical trials remain registered.

- [ ] L01 Versioned LiteratureClaim, rights, provenance and source-depth checks; MethodDisagreement records; author/editor, unsupported-claim and untrusted-instruction fixtures (13, 25, 30.7, 34.1, 34.5).
  - Offline contract and fixtures implemented 5 December 2026: `src/sanjaya/research/literature.py` (`SourceRights`, `LiteratureClaim`, `MethodDisagreement`, `evaluate_excerpt_and_claim_usage`, `detect_untrusted_instructions`, `check_author_attribution`, `advance_claim_stage`, `CANONICAL_WORK_AUTHORS`) with `3` tests (`tests/unit/test_literature_l01.py`) covering misattributed authorship, discovery-only `B09`/`B16` refusal, prompt-injection detection, missing model permissions and revoked licences preserving bibliographic metadata. Full runtime retrieval-pipeline integration remains open per Chapter 34.6.
- [ ] L02 Owner-earnings interval and unavailable-maintenance fixtures, integrated with M86/E12 (34.2).
  - Offline interval added 5 December 2026 in `src/sanjaya/engines/accounting.py`: earnings 100, addbacks 20, maintenance 25–40 and working capital 5 returns 75–90; unknown maintenance returns `insufficient_evidence` rather than substituting depreciation; banks, NBFCs and insurers are `inapplicable`. The E12 integration, evidence-backed maintenance estimates and real filings remain open.
- [ ] L03 Growth/reinvestment/cash consistency, with explicit sector and timing assumptions (34.2).
  - 6 December 2026: [offline industrial steady-state check](docs/superpowers/plans/2026-12-06-l03-growth-funding.md) reconciles required reinvestment and operating cash flow, compares source amounts and surfaces any additional funding need. Real forecast and E12 integration remain open.
- [ ] L04 Cash-flow and discount-rate basis checks, enterprise/equity bridge and inflation handling (34.2).
  - 6 December 2026: [offline annual cash-flow contract](docs/superpowers/plans/2026-12-06-l04-valuation-basis.md) covers matching valuation rate, claimant, unit, currency and real price base, one sourced inflation conversion, explicit dated tax assumptions and the enterprise-to-equity bridge. E12 and real forecasts remain open.
- [ ] L05 Equity, cash-classification and diluted per-share reconciliations with clean controls; extends M86–M88 (34.2).
  - Offline checks added 5 December 2026 in `src/sanjaya/engines/accounting.py`: the 100 + 12 − 4 = 108 equity bridge, EPS falling from 1 to 0.88 when diluted shares rise from 100 to 125, and a 12 operating-to-investing reclassification that leaves total cash fixed. Clean controls pass, the result records supplied `classification_evidence`, and missing evidence is stated. Weighted-average shares for unequal issue dates, splits, bonus issues, treasury shares, losses and compound instruments remain open, as do M86–M88 integration, real disclosures and independent reference calculations.
- [ ] L06 Relevant-market boundaries and group exposure; unknown-denominator fixture (34.2).
- [ ] L07 Thesis-driver-horizon trace, repricing invariance and adverse-evidence revision; extends F60/F65/F68 (34.2).
- [ ] L08 Source/incentive dependence and authorised field-evidence tests; extends F59 and UPSI controls (34.2).
- [ ] L09 Separate reported, intangible-adjusted, going-concern and liquidation scenarios (34.2).
- [ ] L10 Multiple inverse-valuation solutions and observed-consensus provenance (34.2).
- [ ] L11 Masked economic-equivalence, repeatability and independent accuracy checks; extends M91/M92 (34.3).
- [ ] L12 Outcome-blinded process grades and common-deadline forecast revision scoring (34.3).
- [ ] L13 Annual-screen, frozen-cohort, missingness and survivorship checks; T1.4/M89/M90 (34.3).
- [ ] L14 Label-interval purge, embargo-boundary and training-only preprocessing fixtures (17, 30.5, 34.3).
- [ ] L15 Rolling-origin forecasts with fixed simple baselines, matching horizons and maturity masks (34.3).
- [ ] L16 Gross/net/index-twin reconciliation, attribution and separate impairment labels (34.3).
- [ ] L17 Out-of-support stress with unestimated probability; extends F64/M93 (34.3).
- [ ] L18 Verified-outcome/freshness indicators, ambiguous-effect recovery and bounded model learning; extends the autonomy queue (34.4).

## Evaluation integration checks

Chapter 35 extends the existing evaluation and autonomy work. Q01 comes first; Q05 must precede any confirmatory comparison or repeated-look admission claim. Keep one active task. The synthetic SQL examples are design evidence, not completion of these integration checks.

- [ ] Q01 Observable OutcomeContract, horizon/source/vintage typing and independent label checks; integrates M90/M91 and L12/L15 (35.1).
  - Offline contract and append-only scoring ledger added 5 December 2026: `src/sanjaya/research/outcomes.py` (`OutcomeContract`, `ForecastRecord`, `OutcomeObservation`, `AdjudicationRecord`, `ScoreRecord`, `evaluate_outcome`, `OutcomeScoreLedger`) with `5` tests (`tests/unit/test_outcomes_q01.py`) covering 3-year forecast pending in a 12-month scorer, share-price and peer-model rejection for latent intrinsic value, append-only restatement vintage preservation, independent adjudication requirement for qualitative impairment labels, look-ahead protection, competing-event preservation and proxy interpretation/limit validation. Full E11/E12/M90/M91 integration remains open.
- [ ] Q02 Raw interval scoring with both tails, units, weighting, empty/point/unbounded sets and ranking eligibility; extends capability 63 and L15 (35.2).
  - Offline unweighted scorer and aggregate ranking gate added 5 December 2026: `src/sanjaya/research/interval_scoring.py` (`IntervalPrediction`, `IntervalScoreResult`, `IntervalScoreAggregate`, `score_interval`, `aggregate_interval_scores`) with `3` tests (`tests/unit/test_interval_scoring_q02.py`) verifying the documented oracles (`2`, `20`, upper/lower tail `42`), point `[a, a]`, empty set (undefined loss), whole-line set (`+Infinity`), percentage-confidence rejection, unit-comparability checks and ranking eligibility preconditions. Integration with capability 63/L15 pipelines remains open.
- [ ] Q03 Issuance, inclusion and selective-risk denominators, matched issuance and full fallback-policy evaluation; includes empty slices and invalid attempts (35.3).
  - Offline selective-evaluation core added 5 December 2026: `src/sanjaya/research/selective_eval.py` (`OpportunityRecord`, `SliceSelectiveReport`, `SelectiveEvaluationReport`, `MatchedCandidateComparison`, `evaluate_selective_predictions`, `compare_selective_candidates`) with `3` tests (`tests/unit/test_selective_eval_q03.py`) verifying calm/stress two-denominator separation, undefined unissued-slice inclusion (`None`, never `0%`/`100%`), mixed 5-case special-set issuance `3/5` and inclusion `2/3` with blocked ranking, all-abstaining leaderboard block, missing fallback-loss refusal, and matched-issuance common-target comparison. Runtime workflow integration remains open.
- [ ] Q04 GuaranteeCard, delayed-feedback replay, horizon-specific calibration and transformation limits; extends F63/M93 (35.4).
  - Offline GuaranteeCard and causal delayed-feedback ACI replay added 5 December 2026: `src/sanjaya/research/conformal_guarantee.py` (`GuaranteeCard`, `CalibrationForecastEvent`, `ConformalReplayStep`, `ConformalReplayReport`, `run_delayed_feedback_aci_replay`) with `3` tests (`tests/unit/test_conformal_guarantee_q04.py`) verifying strict `revealed_at <= frozen_at` exclusion of delayed labels across three subsequent forecasts, unbounded `whole_line` preservation separating formal inclusion from operational usability, rolling and subgroup reporting without resetting failed history, and automatic downgrade to `empirical` when delayed feedback or width clipping exceeds theorem scope. Runtime F63/M93 integration remains open.
- [ ] Q05 Frozen claim families, full-vector Holm oracle, exposure ledger, prospective readouts and atomic budget receipts; test concurrent/retried/restarted disclosure before confirmatory use (35.5).
  - Offline ClaimFamily, Holm oracle and durable atomic budget ledger added 5 December 2026: `src/sanjaya/research/claim_budget.py` (`ClaimFamily`, `PlannedReadout`, `HolmClaimOutcome`, `BudgetReceipt`, `ExposureRecord`, `SafetySuspensionEvent`, `holm_adjust`, `independent_null_fwer`, `ClaimBudgetLedger`) with `2` tests (`tests/unit/test_claim_budget_q05.py`) verifying the `(0.01, 0.03, 0.04) -> (0.03, 0.06, 0.06)` permuted Holm oracle, missing-endpoint `p=1` retention, `0.0975` independent-null FWER, persistent restart-safe idempotent receipts, manifest-conflict refusal, ancestry budget continuity across renamed descendants, passive-dashboard adaptation downgrade, and immediate safety suspension. Multi-process DB-backed locking and runtime workflow integration remain open.
- [ ] Q06 Paired targets, preserved dependence, duplicate/overlap tests, meaningful-effect uncertainty bounds and resource/non-inferiority gates; extends F70/M89–M93 (35.6).
  - Offline ComparisonContract and cluster-paired bootstrap evaluator added 5 December 2026: `src/sanjaya/research/comparison.py` (`ComparisonContract`, `PairedObservation`, `ResourceUsage`, `ComparisonResult`, `evaluate_comparison`) with `2` tests (`tests/unit/test_comparison_q06.py`) verifying 100x exact-key deduplication invariance, 10-deadline single-outcome clustering, target-date mismatch refusal, materiality floor (`lower_bound > delta`), non-inferiority margin, and separate INR/latency resource gates. Full F70/M89–M93 runtime integration remains open.
