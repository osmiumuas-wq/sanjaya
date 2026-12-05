# ADR-023 A daily human login to the broker, never automated

## Status

Accepted in MASTER_PLAN.md Appendix B.

## Context

SEBI requires two-factor authentication and a daily logout, and the credentials and authenticator secret must never be stored by the system. Automating the login would mean holding exactly the secrets the rules forbid.

## Decision

The owner logs in each day with two-factor authentication on the broker's own page, and the system never automates, stores or proxies that login. If the login is missed, only standing orders work that day.

## Consequences

The system is unavailable for new discretionary action on any day the owner cannot log in, so the owner's availability is a real dependency. The broker remains the only holder of the credential, and any proposal to schedule or automate the login is a hard-rule violation rather than a design choice.
