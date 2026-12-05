# Arelle 2.48.0 — review only, separate service

Purpose: future XBRL validation/extraction. Package `arelle-release==2.48.0` declares
Apache-2.0; the pinned source `LICENSE.md` states that licence and lists third-party
notices. Copies are retained as `upstream-LICENSE.md` and `licenses__LICENSE.md`.
This establishes the top-level declaration, not the terms of every bundled plugin,
taxonomy or library. The existing **separate, unmodified service** boundary remains;
there is no proposal to import it into SANJAYA or amend the plan.

Reviewed [WebCache.py](https://github.com/Arelle/Arelle/blob/3364310f3e50f629c3819bb25cc56658cbdb0715/arelle/WebCache.py),
[CLI](https://github.com/Arelle/Arelle/blob/3364310f3e50f629c3819bb25cc56658cbdb0715/arelle/CntlrCmdLine.py)
and [package declaration](https://github.com/Arelle/Arelle/blob/3364310f3e50f629c3819bb25cc56658cbdb0715/pyproject.toml).
WebCache defaults to online operation; CLI exposes offline mode, taxonomy packages,
plugins and an optional webserver. Filing/taxonomy references can trigger downloads
when online. The planned service must deny outbound networking, load only approved
local taxonomy bundles, disable arbitrary plugins and never hold broker/provider
credentials. No Arelle process or HTTP service was started in this review.

The default wheel-only Linux closure resolves 22 packages. Full declared licence
metadata is retained; certifi MPL and bundled/native lxml/Pillow/NumPy components
still need exact notice/compatibility decisions. Optional GUI, database, viewer,
webserver and jurisdiction/plugin extras are excluded from this resolution.
The original licence's third-party list is not proof that those extras are installed.

Fixture results: primary wheel digest verified; commit/notice identity recorded;
metadata resolution passed; outbound/cache/configuration surfaces inspected.
Runtime XBRL replay has not run. Before admission: select lawful Indian taxonomy
bundles with digests and dates, bind the unmodified executable/service image and
configuration, then test offline success, missing-bundle failure, unknown external
references, dimensions/units, nil versus zero, duplicate facts and filing revisions
(T1.2, 30.4). Model/taxonomy/document identities must enter output provenance.

Upgrade owner: current shared-checkout maintainer. Rollback: keep the candidate
uninstalled until service admission; later revert image, config and taxonomy set as
one reviewed unit. No previous admitted service image exists.
