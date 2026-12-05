# Local development foundation

T0.2 implements the stack selected by ADR-069: Python 3.12, PostgreSQL 17 with pgvector, Valkey, Dagster and local content-addressed files. This is a trusted single-owner development environment with synthetic data. There are no market feeds, broker credentials, orders or strategy models.

## Start and check

From `C:\Medal`, with Docker Desktop's Linux engine running on WSL2:

```powershell
uv sync --frozen
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest
docker compose config --quiet
docker compose up -d --build --wait --wait-timeout 180
```

Create `.env` from `.env.example` if absent and set a random `POSTGRES_PASSWORD` locally. Never display or commit that file. The current checkout already has a generated local development credential. Do not run plain `docker compose config` in shared output: expanded configuration contains credentials. Only the required database settings are passed to service containers; broker and provider keys are not passed or copied into the image. `.dockerignore` excludes secrets, data and Git history.

Dagster is at <http://localhost:3000>. PostgreSQL binds to `127.0.0.1:5432`. Both host ports can be changed in `.env` before startup. Valkey has no published host port and is used only by this Compose network. Its append-only log fsyncs each write. PostgreSQL, Valkey, raw files and Dagster artifacts have separate named volumes. Dagster run/event/schedule history is in PostgreSQL. Dagster telemetry is disabled; no Docker socket is mounted into the application. The application image runs as UID 10001. The development PostgreSQL role is an initialisation administrator; production least-privilege roles are later work.

## Repeatable persistence acceptance

Use a new unique check ID for each seed. The seed creates only a synthetic object, a manifest/probe row, a Valkey marker and a real Dagster run. It never changes other probe rows. Verification reads all existing raw manifests and validates their checksum and size.

```powershell
docker compose exec -T dagster-webserver python scripts/check_stack.py seed my_unique_check
docker compose restart
docker compose up -d --wait --wait-timeout 180
docker compose exec -T dagster-webserver python scripts/check_stack.py verify my_unique_check
```

To test container replacement while keeping volumes, use `docker compose up -d --force-recreate --wait --wait-timeout 180`, then verify the same ID. `docker compose stop` stops this project; `docker compose down` removes its containers/network while retaining named volumes. Do not add `--volumes`/`-v` unless deliberately discarding all local data. The bootstrap SQL runs only for an empty PostgreSQL volume; never delete an existing volume to apply a schema change. Later schema changes require migrations.

Health checks verify PostgreSQL readiness, Valkey PING, the Dagster web endpoint and daemon liveness. The smoke probe additionally verifies the PostgreSQL major, pgvector presence, real job execution, manifest checksums and persisted run state. Service health alone is not the acceptance result.

## Object-store contract

`sanjaya.core.object_store.ObjectStore(root).put(iterable_of_bytes)` returns a SHA-256 digest and byte length. The temporary file is created on the same filesystem, flushed and fsynced before an atomic hard link publishes it under `sha256/<first-two-characters>/<digest>`. Existing objects are never replaced. Concurrent identical writers converge; an existing corrupt object fails verification. `get(digest)` validates the identifier and rehashes the entire content before returning bytes. Source/publication times are not inferred from storage timestamps.

Create database manifests only after `put` succeeds. A process failure may leave a temporary file or unreferenced complete object; neither is a committed manifest. Staging files are never served. Retention/garbage collection and licence deletion need their own later workflow, so this implementation does not automatically delete stale staging files or orphan objects.

The storage root must already exist durably and be private and trusted, on a filesystem supporting atomic hard links. The mounted Docker volume supplies this root. Do not place attacker-controlled symlinks or mounts inside it. Linux publication fsyncs the file and relevant directories. Windows lacks this directory-fsync implementation: atomic visibility/process interruption are tested, but physical power-loss durability is not claimed. A Windows reader can temporarily prevent staging-link deletion; that specific sharing violation leaves an orphan without turning successful publication into failure. Reads currently buffer a complete object in memory; size quotas/streamed consumers belong to ingestion. These checks do not establish the full RPO/RTO or disaster-recovery gate.

## Settings and application logs

`sanjaya.core.settings.load_settings()` reads recognised process-environment fields only.
To opt into a file, call `load_settings(env_file=Path(".env"))` explicitly. Environment
values, including empty strings, take precedence. There is no parent-directory search,
variable interpolation, environment mutation or credential persistence. A requested
missing file, malformed/duplicate/unknown file key, invalid port or broker login secret
raises a value-free `SettingsError`. Unrelated operating-system environment keys are
ignored. Broker passwords, PINs, TOTP and authenticator settings are rejected rather
than supported. Empty API credentials are allowed while integrations are absent;
the database probe requires its password before connecting.

Settings are frozen. API keys, tokens, database passwords, the cache URL and chat ID
use Pydantic `SecretStr`: ordinary representations and JSON dumps mask them. Retrieve
plaintext only at the authorised client boundary with `get_secret_value()`. This is
representation protection, not encryption or a sandbox. Keep secrets in ignored `.env`
or the OS keychain; no keychain adapter or broker login is added here.

Application entry points call `configure_logging(settings)` before constructing clients.
Its root output emits JSON and masks registered credential literals, their standard
URL/JSON encodings, URL user-info, and sensitive keys in nested fields, dictionary
messages and arguments. Exception chains, cached exception text and stack information
pass through the same formatter, without capturing local variables. Formatting errors
emit a fixed suppression message; a failed output sink drops the event without Python's
unsafe raw-record diagnostic. Operational sink monitoring remains later work.

The persistence probe now uses this settings/logging boundary and the configured
PostgreSQL port. These protections cover application-owned handlers only. Direct
prints, independent third-party/Dagster handlers, external service logs, traceback
tools capturing locals, unregistered secrets in free text and arbitrary transformations
of secrets require separate controls. Do not send credentials to those paths. Adapters
must test their actual outputs before receiving credentials; T0.4 does not certify
all future dependencies or a running Dagster server's separate logs.

Dependencies were already present in `uv.lock`; Pydantic and python-dotenv are now
declared directly. Strict dotenv parsing uses the locked parser's binding-error flag;
quoted/multiline and malformed input tests guard that internal API on upgrades.

References: [Pydantic secret types](https://pydantic.dev/docs/validation/latest/api/pydantic/types/)
and [python-dotenv parsing](https://bbc2.github.io/python-dotenv/reference/).

## Continuous integration

`.github/workflows/ci.yml` runs Ruff, formatting, Pyright (including `scripts`) and pytest on Ubuntu 24.04 and Windows Server 2025 using Python 3.12 from `.python-version`. It runs on pushes, pull requests and manual dispatch. Actions are pinned to verified release commits, uv is pinned to 0.12.17 with required checksum verification, and the token has read-only content access. No repository secrets or local `.env` are needed. The workflow tests the synthetic in-process Dagster job; it does not start the Compose stack or certify persistence.

`uv sync --locked` fails on dependency metadata drift instead of silently rewriting the lock. Each subsequent check uses `uv run --no-sync`, so it runs against exactly that installation. Local equivalent:

```powershell
uv python install
uv sync --locked
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync pyright
uv run --no-sync pytest
```

This checkout has no GitHub remote at the time of T0.3. After the owner configures the intended repository and pushes, confirm both hosted matrix jobs pass before relying on CI or making them required branch checks. Local validation is not a hosted Actions run.

Sources: [uv's GitHub Actions guide](https://docs.astral.sh/uv/guides/integration/github/) and [GitHub's action-security reference](https://docs.github.com/en/actions/reference/security/secure-use).

## Versions and upstream sources

`uv.lock` pins package artifacts for Python 3.12. The development machine uses 3.12.14; the pinned container currently supplies 3.12.16. Both meet the plan's Python 3.12 requirement. `docker-compose.yml` pins pgvector/PostgreSQL and Valkey by repository digest; `Dockerfile` pins the Python base digest and uv 0.12.17. Upgrade through a reviewed lock/image change with the same acceptance checks.

- [Dagster instance configuration](https://docs.dagster.io/deployment/oss/oss-instance-configuration) and [source/licence](https://github.com/dagster-io/dagster): locked Dagster 1.13.32, dagster-postgres 0.29.32, Apache-2.0 project.
- [pgvector container instructions](https://github.com/pgvector/pgvector): pgvector 0.8.7 on PostgreSQL 17, PostgreSQL-style permissive licence. Notices remain in the upstream image.
- [Valkey image](https://hub.docker.com/r/valkey/valkey): 8.1.12-trixie; BSD project. Redis-compatible Python client is only a client; no Redis server is introduced.
- [Python filesystem APIs](https://docs.python.org/3.12/library/os.html) inform the original publication implementation; no upstream object-store source was copied.
- [Compose health dependencies](https://docs.docker.com/compose/how-tos/startup-order/) govern startup ordering.

Packages are installed unmodified, with their notices. The stack includes psycopg/psycopg2 database adapters (LGPL-family licences); no adapter code is copied into SANJAYA. This is local development installation, not approval to redistribute a bundled application. T0.5 still requires the full exact-release/transitive licence, notices, external-call and vulnerability admission record before wider use or distribution. Local setup does not establish production security or regulatory readiness.
