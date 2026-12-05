# T0.4 Settings and secret-safe application logs

Scope: implement TASKS.md T0.4 and plan 19.9 under the existing shared-checkout authorisation. No master-plan amendment, broker authentication, orders or external credential access.

Approach: use the already locked Pydantic SecretStr and python-dotenv parser as direct dependencies. A frozen Settings model loads only recognised fields, with explicit file selection and environment precedence. No parent-directory discovery, interpolation or environment mutation. Reject malformed/duplicate/unknown file entries and broker login secrets. Convert failures to value-free SettingsError outside the original exception context. A missing explicitly requested file fails; no file is required for environment-only loading.

Logging: a JSON formatter at each application-owned output handler redacts registered credential literals and URL/JSON encodings, masks sensitive structured keys, and formats exceptions without locals. Fail closed on formatting errors. Do not mutate shared LogRecords. The process entry point configures its root handler once; libraries do not configure logging on import. Independent third-party handlers, direct print, arbitrary transformations and external service logs are outside this boundary and require adapter admission before credentials are supplied.

Alternatives: a custom dotenv grammar duplicates established parsing; a global environment loader mutates process state and discovers unintended files. A new settings framework is unnecessary for this foundation. The selected parser API is internal to python-dotenv and therefore covered by malformed/quoted/multiline fixtures against the lockfile.

## Steps

- [x] RED: synthetic settings tests for precedence, explicit loading, no interpolation/mutation, masked representations, malformed/unknown/forbidden configuration and safe failure text.
- [x] GREEN: core/settings.py Settings and load_settings(*, env_file: Path | None = None, environ: Mapping[str, str] | None = None) -> Settings; promote existing dependencies and lock.
- [x] RED/GREEN: core/logging.py SecretSafeFormatter and configure_logging(settings, *, stream=None), testing emitted messages, arguments, nested fields, exceptions, URLs, repeated configuration and formatting failure.
- [x] Integrate check_stack.py with the settings/logging boundary and test its failure output with synthetic inputs.
- [x] Run locked Ruff, formatting, Pyright and full pytest; independently review; update docs, HANDOFF and TASKS; commit.

Review focus: exception context leakage; raw message/argument/cached exception leakage; credential-bearing URLs; environment/file ambiguity; unrelated handlers and scope claims.

Verification: uv sync --locked; uv run --no-sync ruff check .; uv run --no-sync ruff format --check .; uv run --no-sync pyright; uv run --no-sync pytest. Success requires every command to exit zero. All fixtures use invented credentials and temporary files; never load the checkout .env during tests.

## Progress

Base f1f180f. Existing dependencies already contain Pydantic 2.14.4 and python-dotenv 1.2.4 through the service group. Explicitly declaring them prevents reliance on transitive imports. Review upstream references: https://pydantic.dev/docs/validation/latest/api/pydantic/types/ and https://bbc2.github.io/python-dotenv/reference/ .

- Settings and logging tests first failed because the new modules were absent. After implementation, 23 cases passed. Additional counterexamples then reproduced raw dictionary-message leakage, unsafe logging sink diagnostics, and missing CLI settings integration; all three failed before fixes and passed afterwards.
- Windows: locked sync, Ruff, 80 formatted files, zero Pyright errors, 93 tests passed. No locked package version changed; only root direct-dependency metadata changed.
- Existing synthetic persistence probe t02_20261205_a passed using the new source mounted read-only into a disposable Compose container. Existing services and volumes were not replaced. The ordinary running service image still contains T0.3 code until rebuilt.

- Final review: one Important finding, no Critical or Minor findings. Numeric structured values could expose a registered identifier. Integer and float fixtures failed before the fix; scalar JSON representations now pass through secret matching while ordinary numbers retain their type. Both regression cases passed, followed by 95/95 Windows tests, Ruff, formatting and Pyright.
- Final: Ruling: independent third-party/Dagster handlers, direct print and external logs remain outside the application-owned boundary — adapters must demonstrate their output controls before receiving credentials — bypasses can leak if callers disregard that boundary.
- Final: Ruling: unknown free-text secrets and arbitrary transformations cannot be reliably discovered by literal redaction — register credentials and use structured sensitive fields — unregistered/transformed free text can leak.
- Final: Ruling: vault/keychain adapters, broker authentication and broader infrastructure security remain outside this foundation step — the owner's .env/keychain storage rule still applies and broker login automation stays forbidden — T0.4 is not production security admission.
- Final: Ruling: licence admission remains T0.5 — only already locked dependencies were declared directly, with no version changes — exact-release/transitive approval is still outstanding.
- Final: Ruling: Linux and service validation are primary-agent evidence, not independently rerun by the reviewer — record actual checks separately — hosted-runner behaviour remains unverified under O5.
- Final: Ruling: real .env content was not inspected for this review — regression tests use invented values; the operational probe uses the existing service environment without displaying credentials — no audit of the owner's actual secret quality is claimed.

- Final verification: Linux locked sync, Ruff, 80 formatted files, Pyright and 95/95 tests passed on Python 3.12.14. Rebuilt sanjaya-dev:local with the final source, recreated only Dagster webserver/daemon, waited for health, then verified t02_20261205_a through the updated running container. All four services healthy; database/cache containers and all volumes retained. Earlier mounted-source evidence above preceded this image update. HANDOFF releases the checkout and points to T0.5.
