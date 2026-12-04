# ADR-071 Autonomous operation with verifiable control

## Status

Accepted for planning on 4 December 2026 under the owner's explicit request for further autonomous operation, research and new capabilities. Version 9.0 adds Chapter 32 and capabilities 74–85.

## Context

The plan already specifies autonomous portfolio modes, a perpetual research engine and recovery runbooks. Unattended operation also needs durable work obligations, concurrent resource reservations, scoped service authority, effect reconciliation and measurable completion. Workflow frameworks supply portions of this behaviour, with application-specific correctness still requiring explicit contracts.

Primary references reviewed include Dagster, LangGraph, Temporal, Restate, PostgreSQL, OPA, Cedar, Prometheus and Google SRE documentation. Chapter 32 links the evidence. Capability combinations are engineering proposals requiring local evaluation.

## Decision

Add twelve operational capabilities under a deterministic supervisor. Keep the Phase 0 stack and assign a single lifecycle owner to each workflow. Use Postgres for obligations, reservations and publication consistency, with the existing outbox and immutable generations. Evaluate additional durable runtimes only through measured acceptance and a migration decision.

Define operational, research and portfolio permissions separately. Normal delegated work proceeds autonomously. Agents retain the read-only research interface, and all order operations remain behind the existing decision engine, Risk Kernel, veto and execution controls. Owner login, signatures, licensed data and the A0/A1 deployment scope remain explicit prerequisites under AGENTS.md.

Set an initial 30-day unattended operational observation campaign after integration fixtures pass. This is an engineering target selected for this amendment. All longer validation and promotion gates also apply. Each required SLO is registered before observing the campaign.

## Consequences

Routine operation can become resilient to missed triggers, restarts and known failures. The design adds a journal, verifier, policy and recovery workload that needs tests and operator maintenance. Faults outside delegated recovery produce a scoped suspension and a precise pending action. Framework installation alone cannot establish autonomous correctness.

TASKS.md carries the prerequisite order. This decision authorises the design revision, with implementation, dependency pins and operational evidence still pending.
