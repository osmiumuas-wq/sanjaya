# Third-party admission records

T0.5 records exact candidate packages and source commits under the existing plan
(3.2, 13.6, 19.11, 30.2). **None of these four candidates is admitted to runtime.**
Their packages are not in the application lock or image. `requirements.in` is a
review pin, not an instruction to install it into SANJAYA.

| Project | Package pin | Linux/Python 3.12 resolution | Decision |
|---|---|---|---|
| [pykiteconnect](pykiteconnect/REVIEW.md) | kiteconnect 5.2.2 | 25 packages | Review only; credential/output and execution-boundary fixtures pending |
| [Docling](docling/REVIEW.md) | docling 2.156.0 | 127 packages | Review only; proprietary/native dependencies and model artifacts unresolved |
| [Arelle](arelle/REVIEW.md) | arelle-release 2.48.0 | 22 packages | Review only; separate unmodified service, taxonomy/offline fixtures pending |
| [Qlib](qlib/REVIEW.md) | pyqlib 0.9.7 | Failed: gym has no usable wheel | Blocked; no partial closure is presented as complete |

Each directory preserves an exact `pin.json`, selected official release metadata,
wheel metadata headers, original licence files, review findings and resolver
results. Primary wheels were downloaded to temporary storage and SHA-256 checked
against PyPI. Source archives were fetched at verified upstream Git commits and
hashed; inspected source remained outside the repository and was never imported.
Git tag/source identity does not establish bit-for-bit wheel/source equivalence.
There were no standalone root NOTICE files in these four source archives; the
original licence files, including Arelle's composite notices, are retained without
inventing upstream notices. The MIT files retain their copyright notices.

Successful `requirements-linux.txt` files pin the resolved versions and distribution
hashes. They use default extras and Linux x86_64/Python 3.12; they are not Windows
locks. `dependency-inventory.json` records every resolved package's declared licence
metadata and dependency declarations. This does **not** certify bundled native
libraries, optional extras, licence compatibility, vulnerabilities or provenance.
The generated hash sets can include other platform distributions and sdists from
the same release; any later install must retain `--only-binary :all:` and the
reviewed platform. Resolution never executed source builds or installed candidates.

[The current application inventory](FOUNDATION_REVIEW.md) covers all 83 registry
releases in `uv.lock`, separately from these candidate closures. Its unresolved
licences are not approved by the candidate review.

Run the offline integrity and non-admission guard:

```powershell
uv run --no-sync python scripts/check_dependencies.py
```

`catalogue.json` binds the review evidence and application lock by SHA-256. Changes
require review and regenerated evidence hashes, not simply accepting an old
catalogue. This is a Git-reviewed integrity record, not a cryptographic signature
or security sandbox. The verifier never installs/imports candidates or contacts
the network. To repeat resolution, use the exact argument list in each
`resolution.json`; resolving again may choose newer transitive versions and hence
requires a new review. Root/package metadata URLs are recorded alongside evidence.

Upgrade owner: the current shared-checkout maintainer, with owner decisions for
policy changes and signed live promotion. Keep OpenAlgo separate and unmodified,
OpenBB/Arelle behind their specified service boundaries, and AI-Trader ideas-only.
No language-model/agent tool receives a broker client or an order capability.

Rollback for this initial review is to keep all candidates uninstalled and revert
the relevant review-record commit if its evidence is wrong. Future runtime releases
must pin a previously admitted image/lock and retain compatible data snapshots;
there is no previously admitted candidate runtime to roll back to yet.
