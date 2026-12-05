# ADR-045 The UPSI firewall

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

SEBI's insider-trading regulations restrict trading while unpublished price-sensitive information is held. Conversation, correspondence and research can create that state without anyone intending it.

## Decision

A company goes on a restricted list at once when unpublished price-sensitive information is possible, and designated-person rules are written into the mandate.

## Consequences

The system will restrict companies it did not need to, since the test is possibility rather than proof, and a false positive costs opportunity while a false negative is a regulatory breach. Restricted status must be enforced in the kernel and checked by a test that no order or research action crosses it, and the restricted list becomes sensitive data in its own right.
