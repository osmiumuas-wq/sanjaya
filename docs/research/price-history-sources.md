# O1: licensed end-of-day price-history sources

Researched 5 December 2026. Procurement evidence for the owner, not a source admission or an amendment to MASTER_PLAN.md. Public product and policy documents were inspected; no paid dataset, trial account, contract or vendor sample was obtained. No enquiry has been sent.

## Recommendation

**Free-source follow-up, 5 December 2026:** for the owner's zero-API-fee request, investigate **Upstox Analytics Token** first. Its published policy expressly permits private research, storage and paper trading, and its token is read-only. This is a bootstrap candidate, not evidence of the complete historical universe. The paid archive shortlist below remains relevant to gaps that free feeds cannot demonstrably fill. See the free-source comparison below.

Request matching coverage statements, permitted-use terms, sample licences and itemised quotes from **NSE Data & Analytics** and **LSEG** first. NSE is the direct exchange route; LSEG has a documented historical ordinary-share product with raw/adjusted prices and identifiers. Neither public description proves the complete SANJAYA requirement. Obtain BSE coverage separately where a proposed package covers only NSE. This is a procurement shortlist, not a claim that either supplier has passed admission.

Keep **TrueData** and **Global Datafeeds** as conditional alternatives. Both publish restrictions affecting simulation; TrueData explicitly includes paper trading. Their ordinary API subscriptions cannot currently be treated as suitable for A1. Ask whether a separately licensed private, historical, end-of-day research and paper-accounting use is available, including any required exchange permission. Do not assume that calling the product “research” resolves the restriction.

**Kite Connect** is a possible low-cost operational supplement, subject to the owner's broker choice and permitted use. It is not an evidenced replacement for the complete historical archive. The plan's bootstrap budget already assumes a separately purchased survivorship-free history (9.8).

## What the existing plan requires

[MASTER_PLAN.md, 9.2](../../MASTER_PLAN.md#92-market-data) requires 20+ years of daily prices and volumes for all NSE and BSE equities, including delisted securities and exit prices; both raw and adjusted series; corporate actions; and historical security identity. Section 9.1 requires licensed routes. T0.14 also needs an independent comparison source. Current constituents or a list of securities still trading today cannot define the historical universe.

Admission must establish these separately:

| Requirement | Evidence to obtain |
|---|---|
| Historical coverage | First/last date and missing intervals by exchange, security and series; inactive, suspended, merged, renamed and delisted securities retained |
| Prices and exits | Unadjusted OHLCV, currency, volume units, official-close definition, zero-volume/no-trade handling, terminal cash/exit events and unresolved exits |
| Corporate actions | Event dates, announcement/dissemination timestamps where available, ratios, cash amounts, correction history and adjustment conventions; merger/demerger treatment |
| Identity | Dated ISIN/symbol/series mappings, exchange identifiers, listing/delisting dates and identifier changes |
| Knowledge time | Publication provenance and vendor revision/vintage history; explicit unknowns where historical availability cannot be established |
| Usage rights | Personal automated analysis, A0 shadow decisions, A1 private paper accounting, bulk backfill, local storage, backups, retention after termination and permitted derived outputs |
| Delivery and cost | Licensed bulk/API/SFTP route, quotas, backfill charges, recurring updates, corrections, exchange fees, taxes, cancellation and support |

## Source comparison

| Candidate | Verified public evidence | Gaps and suitability | Price evidence |
|---|---|---|---|
| **NSE Data & Analytics** | Offers EOD and historical products through subscribed delivery routes; describes bhavcopy/security/trade information. [Product page](https://www.nseindia.com/static/market-data/eod-historical-data-subscription) | First direct-source enquiry for NSE. Need exact daily-equity backfill product, 20+ years including inactive names, actions, retention and private A0/A1 rights. Does not establish BSE coverage. | The domestic schedule is effective 1 April 2026, but has distinct product and usage categories. Obtain a matching quote; neither a redistribution fee nor an old EOD tariff is a SANJAYA price. [Current schedule](https://nsearchives.nseindia.com/web/mediaattachment/2026-03/NSE_Pricing_file_-_Domestic_clients_20260309171343.pdf) |
| **LSEG ordinary-share EOD history / Datastream Data Loader** | Documents OHLCV, raw versus split/dividend-adjusted history, ticker/ISIN and exchange metadata; offers batch SFTP delivery and API access. [Dataset](https://www.lseg.com/en/data-catalogue/equities/pricing/equities-ordinary-shares-eod-historical-data) | Strong product fit to investigate. Global history advertised from 1980 does **not** prove Indian coverage from that date. Need NSE/BSE inactive-name inventory, historical identity/action vintages, exit events, permitted use and retention. | Package-specific quote. No applicable public numeric price established. Ask for EOD history, not an unnecessary tick-data package. |
| **TrueData EOD API** | Documents daily OHLCV and reference/corporate-data APIs. Its usage page expressly lists virtual and paper trading among prohibited activities. [Product and restrictions](https://www.truedata.in/market-data-apis) | Conditional only: require a written permitted route for the exact A0/A1 use. No current complete 20-year/delisted-equity guarantee was established. Separately establish action/identity history and storage rights. | Quote depends on exchange, instrument count and data type; exchange fees can be additional. Workspace/Velocity desktop subscription prices are not an API quote. |
| **Global Datafeeds API** | Advertises daily/weekly/monthly history since **2010**, REST/WebSocket delivery and NSE/BSE support. Published terms restrict virtual-trading/simulation applications. [Product and terms](https://globaldatafeeds.in/apis/) | Published depth is shorter than the required 20+ years as of this review. Potential overlap comparison source only if usage rights, inactive coverage and source lineage are established. A longer separately licensed archive would need evidence. | Flexible API quotation; no applicable complete-archive numeric price established. [API pricing](https://globaldatafeeds.in/global-datafeeds-apis/global-datafeeds-apis/pricing-sales/api-pricing/) |
| **Zerodha Kite Connect** | Paid Connect includes historical candles; free Personal excludes historical and real-time data. [Official pricing](https://support.zerodha.com/category/trading-and-markets/general-kite/kite-api/articles/what-are-the-charges-for-kite-apis) Daily candles expose timestamps and OHLCV. [Historical API](https://www.kite.trade/docs/connect/v3/historical/) | Possible supplement after O2 and rights checks. Complete 20+ year inactive-name coverage, historical master and revision archive were not established. Broker authentication remains manual; no order-capable tools for agents. | **₹500 per app per month**, as published on the reviewed page. This is not a quote for a complete survivorship-free archive or additional usage rights. |

The [NSE authorised real-time vendor list](https://nsearchives.nseindia.com/web/sites/default/files/inline-files/Authorized_Realtime_Data_Vendors.pdf) names TrueData, Global Financial Datafeeds and Refinitiv. That verifies names on that list, not historical-package coverage or permission for this application's use. The [NSE data policy](https://www.nseindia.com/static/market-data/nse-data-policy) and [non-display policy](https://nsearchives.nseindia.com/web/sites/default/files/inline-files/Non_Display_Policy.pdf) are relevant to the agreement review. Vendor policy summaries are not an independent determination of the law; the procurement question is which contract actually permits the proposed use.

## Free-source comparison and TrueData login follow-up

Reviewed 5 December 2026. “Free” below means the published API/data fee, not a promise that account ownership or every associated service has no charges. These are account-based services, not anonymous downloads. No new account, token, subscription or live integration was created.

| Candidate | Official evidence | SANJAYA assessment |
|---|---|---|
| **Upstox — first free candidate** | The free [Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/) lasts one year, supports historical data without a static IP and cannot perform trading operations. [Historical V3](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/) advertises daily history from January 2000, with at most one decade per daily request. | Strongest documented fit found for private EOD research. An Upstox account is required. Earliest advertised date does not prove coverage for every NSE/BSE security, especially inactive or delisted names. Historical identifiers, corporate actions, exit values, adjustment basis and revision vintages remain unverified. No entitled sample was tested. |
| **Angel One SmartAPI — conditional fallback** | Its [official indexed FAQ](https://smartapi.angelone.in/faq) says API use, including historical data, is free. Direct retrieval of that FAQ returned an authorisation error, so this price finding is indexed primary evidence, not an authenticated entitlement check. | Investigate daily cash-equity coverage and exact storage/private-paper terms before admission. Complete 20+ year inactive-name coverage was not established. No assumption that a free API licence grants every downstream use. |
| **FYERS Standard — recent-history supplement** | [Official fee FAQ](https://support.fyers.in/portal/en/kb/articles/does-fyers-charge-any-subscription-fees-for-trading-api) includes historical data at no API fee. Current [historical documentation](https://fyers.in/api-docs/v3/api/market-data/historical-data) limits Standard daily candles to a rolling five years and daily requests to 366 days; extended history belongs to Prime. | Useful candidate for recent same-venue overlap, subject to storage/private-paper rights and lineage checks. Not a sole 20-year archive. Older announcements of free 25-year history must not override the current Standard/Prime distinction. |

Upstox's [usage policy](https://upstox.com/developer/api-documentation/api-usage-policy/) explicitly permits own-use analysis, local storage, indefinite retention of raw/normalised data, backtesting/ML research and private paper trading. It states that private use through its APIs needs no separate exchange data licence. It prohibits redistribution and displaying data to other users, including educational/paper-trading platforms. These are the provider's published terms, not blanket permission for external model processing, public dashboards or third-party access. Account-specific terms and the actual data flow still need review.

For any eventual Upstox integration, restrict the adapter to NSE/BSE cash-equity daily history and use the read-only token. Do not install an order-capable broker MCP or expose a generic trading SDK to an agent. Manual broker login remains mandatory; credentials belong only in ignored `.env` or the OS keychain. Fetch time is the observation time, even for a candle dated decades earlier. An offline V3 request plan, JSON decoder and immutable receipt dispatch now exist in `ingest/exchange/upstox.py` and `receipts.py` (`docs/vendor-eod-adapters.md`), while HTTP transport, account entitlement and live sample verification remain absent.

**TrueData access status:** the owner now reports being signed in to TrueData in the Codex in-app browser. This supersedes the earlier statement that no TrueData account exists. Direct in-app tab discovery failed with “Local browser access is unavailable for this chat”; the accessible Edge window did not contain that session. Consequently, subscription, EOD API entitlement, expiry and permitted use remain unverified. A website login is not proof of API access. No credential, account payload or private traffic was captured. Global Datafeeds access remains unconfirmed; the last owner report was no account or permissions.

**Next evidence:** inspect the TrueData subscription/product details once the browser connection is accessible, then check its exact private A0/A1 permission. For the free route, establish whether the owner has or chooses an Upstox account, review applicable terms and obtain a small entitled daily sample. Use a historical security master to choose active and inactive securities across both venues and multiple eras. Validate the data contract and same-venue comparison before admitting any source. No free candidate was established to satisfy the entire 20+ year survivorship-free archive requirement; O1, T0.10 and the real T0.14 gate remain open.

## How to compare two sources honestly

This section applies existing plan requirements to procurement; it does not change the 99.5% gate.

1. Freeze the intended universe, dates and expected sessions from a historical security master before calculating coverage. Count securities wholly missing from both vendors; an inner join cannot detect them.
2. Match **exchange, security, series, session and adjustment basis**. NSE and BSE prices for the same ISIN are different venue observations, not interchangeable corroboration. Record official close versus last-traded-price conventions and volume units.
3. Compare raw prices first. Assess adjusted prices separately against documented corporate-action factors and event cutoffs. A vendor's latest adjusted history can incorporate events unavailable at an earlier replay date.
4. Obtain lineage: independently sourced/processed vendor records can detect different errors, but two distributors of the same cleaned upstream file are not two independent checks. Record shared dependencies and the scope of the independence claim.
5. Report primary denominator, reconciled rows, missing rows, extra secondary rows, invalid/duplicate records and mismatches. Also report gaps by era, exchange, inactive status and action type. A high aggregate ratio cannot clear a critical invariant failure.
6. Preserve licensed raw bytes, content digests, retrieval timestamps, source/product identifiers and correction versions. A history fetched today was **observed today**. Do not invent an old local acceptance timestamp. Public-history replay needs evidence of historical public availability, or an explicit unknown.

The existing T0.14 core compares supplied bar batches. It does not yet establish a complete security universe, source independence, historical knowledge time, adjustment correctness or a restore result. Procurement samples are diagnostic evidence, not the full exit-gate measurement.

## Enquiry draft — prepared, not sent

Subject: Licensed NSE/BSE daily equity history for private automated research

We are evaluating a licensed dataset for a single-owner Indian equity research system. Please quote a historical bulk backfill and ongoing end-of-day updates separately. Our requirement is at least 20 years of all NSE/BSE cash-equity history, retaining inactive, suspended, renamed, merged and delisted securities, with unadjusted OHLCV, documented adjusted series, terminal/exit events, historical identifiers and corporate actions. Please distinguish supported coverage from unavailable fields and dates.

Please answer:

- What are the earliest available dates by venue, and how can we enumerate all historical securities, including those no longer in the current master? Can you provide a coverage/missingness manifest?
- Which prices are official closes? How are no-trade sessions, volume units, series changes, delistings, mergers and demergers represented? Which exit values are unavailable?
- Are announcement/publication timestamps, revision dates, adjustment factors and historical correction vintages available, or only the latest corrected history?
- Does the proposed agreement expressly permit private automated analysis, retrospective backtesting, A0 shadow decisions and A1 simulated accounting without real orders? Your answer should address any published simulation restrictions and identify required exchange approvals. We will not assume that general charting permission covers these uses.
- May licensed raw data and derived records be stored locally, backed up and retained after subscription termination? What restrictions apply to cloud processors or any future external model processing? No third-party disclosure is assumed authorised.
- What are the separate backfill, update, corporate-action, historical-master, exchange and tax charges? What limits apply to bulk retrieval, quotas, machines, concurrent connections and retries? What correction/support service is included?
- Can you supply a licensed evaluation sample spanning old and recent periods, multiple venues, inactive securities, symbol/series changes, a split/bonus, cash dividend and merger/demerger? What upstream providers or processing chains are shared with other vendors?

The initial implementation will use data access only. Broker login and two-factor authentication remain manual. No order placement capability is exposed to an AI agent.

## Decision and implementation sequence

1. Owner sets the one-off archive and recurring budget, and obtains the matching quotes/licence answers above. NSE's published product enquiry contact is `marketdata@nse.co.in`; use LSEG's dataset enquiry route for the second quotation. Vendor contact is not authorised merely by this research request.
2. Review written usage terms and sample rights before ingesting any real sample. If A0/A1 use is disallowed, reject that package or obtain the provider/exchange's permitted alternative; do not route around a restriction.
3. Compare the licensed sample against a separately licensed same-venue source, documenting lineage and missingness. Obtain BSE coverage explicitly. Price, a product demo and a marketing depth claim cannot substitute for these checks.
4. Record the owner's O1 selection with product, agreement, scope, retention rules and comparison source. Then implement T0.10's read-only adapter under the dependency and secret-handling gates. Credentials belong only in ignored `.env` or the OS keychain.
5. Run full-history ingestion and the T0.14 reconciliation, point-in-time and restore checks. T0.10, T0.13 and the real T0.14 exit gate remain open until their own evidence exists.

No source is admitted by this document. No budget, purchase, trial signup, external message, broker choice or change to the closed plan has been made.
