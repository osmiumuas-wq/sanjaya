# ADR-059 Only passkey-signed instructions change anything

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

A voice or a face can now be synthesised convincingly, so any instruction accepted on the strength of a call or a message is forgeable. A person under coercion also needs a way to appear compliant while stopping the system.

## Decision

Only passkey-signed instructions change anything, a duress PIN freezes trading, and ledger signatures are crypto-agile with a post-quantum scheme planned.

## Consequences

The owner needs a passkey and a recovery path for losing it, and every instruction carries a signature that the audit trail can verify. The duress PIN must freeze without revealing itself, and crypto-agility means storing the algorithm with each signature so it can be replaced without rewriting history.
