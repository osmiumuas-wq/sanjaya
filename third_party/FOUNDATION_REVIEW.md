# Existing application lock — metadata inventory, admission incomplete

`application-lock-inventory.json` inventories all 83 registry packages in `uv.lock`
at T0.5, including development groups and platform branches. The application itself
is excluded. Each row records exact version, official PyPI metadata URL/response
digest, declared licence fields and dependencies. The lock SHA-256 binds the snapshot;
it is not a claim that every package is installed on every platform.

Material declarations needing disposition include certifi 2026.11.20 (MPL-2.0),
psycopg and psycopg-binary 3.3.9 (LGPL-3.0-only), psycopg2-binary 2.9.13 (LGPL-family
classifier), and tqdm 4.70.1 (MPL-2.0 AND MIT). Other packages use PSF/ISC or compound
terms; a blanket MIT/Apache/BSD-only approval would be inaccurate. Bundled libpq,
OpenSSL and other native components need their own exact notice review.

This review neither changes the established local development stack nor approves
redistribution. The earlier T0.2 limitation remains: these database adapters were
installed unmodified for development. The owner must obtain an appropriate licence
disposition before a distributed/bundled release; a maintainer can first evaluate
permissive alternatives or a separately deployed boundary. A service boundary alone
does not resolve licensing obligations.

Container bases, PostgreSQL/pgvector, Valkey, Python/uv executables, system packages,
OCR/model weights, taxonomy bundles and datasets are outside a Python lock's closure.
The existing Docker source pins remain in Dockerfile/docker-compose.yml, but their
complete SBOMs, bundled notices, vulnerability/provenance review and distribution
decisions are **not completed by this inventory**. No model, taxonomy or dataset is
admitted by T0.5. These remain prerequisites for the relevant runtime/release gate.

Metadata was fetched from the official version-specific PyPI endpoints, not inferred
from project popularity or classifiers alone. Licence declarations are evidence to
review, not legal conclusions. The offline verifier checks freshness, coverage and
integrity; it cannot certify compatibility or detect a malicious upstream artifact.
