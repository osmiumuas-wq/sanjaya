# Broker EOD alternatives — T0.10 implementation plan

The owner selected Upstox, Angel One and FYERS for evaluation. Use the existing T0.10 query and immutable receipts from plan 9.2. Start with an owner-run Upstox fetch for one completed cash-equity window because Upstox documents a read-only token and private use. Add offline planning and replay for the comparator feeds while their usage and identities are checked. Keep provider histories separate for reconciliation.

1. Write failing contract tests for fixed daily request routes, provider symbol binding, response validation and receipt replay. Extend the existing pure adapters and fresh database schema to support both comparator formats. Preserve receipt bytes for existing queries without a vendor identifier.
2. Write failing transport tests for the fixed Upstox HTTPS route, redirects, bad responses and missing credentials. Add the owner-run command, using a manually generated Analytics Token from the explicit local settings file.
3. Verify synthetic fetch-to-receipt and comparator replay, run the repository checks, document commands and remaining account/rights/coverage work, then update the handoff and commit.

The adoption tests exercise FYERS snapshot replay with the dated listing series. Angel One's historical endpoint does not echo the token in the candle rows and the security master cannot currently verify the numeric token. Keep it at receipt replay until a dated mapping is available.
