# Qlib 0.9.7 — blocked

Purpose: future isolated research contestant using SANJAYA point-in-time data and
registered trials. Package `pyqlib==0.9.7` has a Python 3.12 Linux wheel; its hash was
verified. The exact source commit and original MIT copyright/licence are retained
in `pin.json` and `upstream-LICENSE`. PyPI's empty free-text licence field does not
erase the source licence. No standalone source-root NOTICE was present.

Wheel-only Linux/Python 3.12 dependency resolution **failed**: the package requires
`gym`, whose available releases have no usable wheel under this policy. Exact
resolver output is in `resolution.json`; there is no complete transitive lock or
licence inventory for this candidate. Root `Requires-Dist` is retained, but is not
represented as the transitive closure. No source build or upstream import ran.
Before reconsideration, review a reproducible isolated build of the required source
dependency, including build tools/inputs/digests, or a supported upstream change;
then resolve and review the entire closure. Do not drop a required dependency or
use `--no-deps` to make this look admitted.

Reviewed [configuration](https://github.com/microsoft/qlib/blob/da920b7f954f48ab1bb64117c976710de198373e/qlib/config.py),
[experiment manager](https://github.com/microsoft/qlib/blob/da920b7f954f48ab1bb64117c976710de198373e/qlib/workflow/expm.py)
and [example data helper](https://github.com/microsoft/qlib/blob/da920b7f954f48ab1bb64117c976710de198373e/qlib/tests/data.py).
Configuration includes Redis and serialisation settings; experiment management uses
MLflow tracking URIs. Example data helpers fetch external archives, including a
separate GitHub dataset repository. These are not approved data sources. The planned
research worker has no broker credentials, accepts only SANJAYA snapshot manifests,
uses a local approved experiment store and denies outbound network access. Never
load untrusted pickled models/cache artifacts or enable arbitrary config imports.

Fixture results: primary wheel digest and source licence verified; source surfaces
reviewed; metadata resolution failed as recorded. No backtest, model trial, sample
dataset or strategy was run. After closure admission, require cut-off/leakage tests,
survivorship/delisting/cost parity, immutable snapshot/experiment identities and
registered trial accounting before research use (30.2, 30.5, 34, 35).

Upgrade owner: current shared-checkout maintainer. Rollback: candidate stays absent
from SANJAYA's lock/image. A future admitted research image must be reversible with
its exact data/configuration manifests; none is claimed here.
