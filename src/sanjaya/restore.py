"""Offline restore-drill verification and RPO/RTO recovery report (T0.14 core)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)

from sanjaya.core.object_store import IntegrityError, ObjectStore
from sanjaya.ingest.exchange.acceptance import (
    BAR_FACT_FORMAT,
    INDEX_FORMAT,
    MAX_INDEX_BYTES,
    AcceptanceError,
    export_time_machine,
    replay_time_machine,
)
from sanjaya.ingest.exchange.eod import loads_strict_json
from sanjaya.ingest.exchange.filings import FILING_FACT_FORMAT
from sanjaya.quality import Issue
from sanjaya.time_machine import TimeMachine

DEFAULT_RPO_LIMIT_SECONDS = 900
DEFAULT_RTO_LIMIT_SECONDS = 3600
MAX_MANIFEST_BYTES = 20_000_000
RestoreStatus = Literal["passed", "failed", "empty"]
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_LINKED_FACT_FORMATS = frozenset({BAR_FACT_FORMAT, FILING_FACT_FORMAT})


def _check_digest(value: str) -> str:
    if _DIGEST_RE.fullmatch(value) is None:
        raise ValueError("must be a lowercase 64-character hex SHA-256 digest")
    return value


def _require_aware(dt: datetime, label: str) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"{label} must be timezone-aware")
    return dt


def _elapsed_seconds(start: datetime, end: datetime) -> Decimal:
    _require_aware(start, "start timestamp")
    _require_aware(end, "end timestamp")
    if end < start:
        raise ValueError("end timestamp cannot precede start timestamp")
    delta = end.astimezone(UTC) - start.astimezone(UTC)
    total_micros = (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds
    whole, frac = divmod(total_micros, 1_000_000)
    if frac == 0:
        return Decimal(whole)
    return Decimal(f"{whole}.{frac:06d}".rstrip("0"))


def _issue(code: str, severity: Literal["error", "warning"], subject: str, message: str) -> Issue:
    return Issue(code=code, severity=severity, subject=subject, message=message)


class ExpectedCommit(BaseModel):
    """Pre-failure committed snapshot record from the durable ledger."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    sequence: StrictInt = Field(ge=1)
    snapshot_digest: str
    committed_at: AwareDatetime

    @field_validator("snapshot_digest")
    @classmethod
    def _validate_digest(cls, value: str) -> str:
        return _check_digest(value)


class ManifestObject(BaseModel):
    """Immutable object entry expected to exist in the restored ObjectStore."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    digest: str
    byte_size: StrictInt = Field(ge=0)

    @field_validator("digest")
    @classmethod
    def _validate_digest(cls, value: str) -> str:
        return _check_digest(value)


class RestoreManifest(BaseModel):
    """Pre-failure commit and object manifest against which recovery is audited."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    as_of: date
    commits: tuple[ExpectedCommit, ...] = ()
    objects: tuple[ManifestObject, ...] = ()
    expected_facts: StrictInt | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _consistent_manifest(self) -> Self:
        previous_seq = 0
        previous_time: datetime | None = None
        for commit in self.commits:
            if commit.sequence <= previous_seq:
                raise ValueError("commit sequences must be strictly increasing")
            if previous_time is not None and commit.committed_at < previous_time:
                raise ValueError("commit timestamps must be monotonically non-decreasing")
            previous_seq = commit.sequence
            previous_time = commit.committed_at
        digests = [item.digest for item in self.objects]
        if len(set(digests)) != len(digests):
            raise ValueError("manifest objects must have unique digests")
        if not self.commits and self.expected_facts not in (None, 0):
            raise ValueError("expected_facts must be zero or omitted when commits are empty")
        return self


class RestoreReport(BaseModel):
    """Audited recovery report: recovered commit, RPO/RTO, object completeness and ledger."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    as_of: date
    rpo_limit_seconds: StrictInt = Field(default=DEFAULT_RPO_LIMIT_SECONDS, ge=0)
    rto_limit_seconds: StrictInt = Field(default=DEFAULT_RTO_LIMIT_SECONDS, ge=0)
    target_commit: StrictInt | None = Field(default=None, ge=1)
    target_committed_at: AwareDatetime | None = None
    latest_recovered_commit: StrictInt | None = Field(default=None, ge=1)
    latest_recovered_at: AwareDatetime | None = None
    rpo_loss_seconds: Decimal | None = Field(default=None, ge=0)
    rpo_within_limit: bool
    restore_started_at: AwareDatetime
    restore_completed_at: AwareDatetime
    rto_elapsed_seconds: Decimal = Field(ge=0)
    rto_within_limit: bool
    expected_snapshots: StrictInt = Field(ge=0)
    recovered_snapshots: StrictInt = Field(ge=0)
    missing_commits: StrictInt = Field(ge=0)
    mismatched_commits: StrictInt = Field(ge=0)
    expected_facts: StrictInt | None = Field(default=None, ge=0)
    replayed_facts: StrictInt = Field(ge=0)
    expected_objects: StrictInt = Field(ge=0)
    verified_objects: StrictInt = Field(ge=0)
    missing_objects: StrictInt = Field(ge=0)
    corrupt_objects: StrictInt = Field(ge=0)
    extra_objects: StrictInt = Field(default=0, ge=0)
    ledger_reconciled: bool
    status: RestoreStatus
    issues: tuple[Issue, ...] = ()

    @model_validator(mode="after")
    def _report_is_consistent(self) -> Self:
        if (
            self.verified_objects + self.missing_objects + self.corrupt_objects
            != self.expected_objects
        ):
            raise ValueError("object counts do not add up to expected_objects")
        if self.restore_completed_at < self.restore_started_at:
            raise ValueError("restore_completed_at cannot precede restore_started_at")
        expected_rto = _elapsed_seconds(self.restore_started_at, self.restore_completed_at)
        if self.rto_elapsed_seconds != expected_rto:
            raise ValueError("rto_elapsed_seconds must match restore start/completion timestamps")
        if self.rto_within_limit != (self.rto_elapsed_seconds <= Decimal(self.rto_limit_seconds)):
            raise ValueError("rto_within_limit disagrees with elapsed seconds and limit")

        if self.recovered_snapshots == 0 and (
            self.latest_recovered_commit is not None or self.latest_recovered_at is not None
        ):
            raise ValueError("zero recovered snapshots cannot report latest_recovered metadata")
        if self.recovered_snapshots > 0 and (
            self.latest_recovered_commit is None or self.latest_recovered_at is None
        ):
            raise ValueError("non-zero recovered snapshots require latest_recovered metadata")

        if self.expected_snapshots == 0:
            if (
                self.target_commit is not None
                or self.target_committed_at is not None
                or self.rpo_loss_seconds is not None
                or not self.rpo_within_limit
            ):
                raise ValueError("empty expectation must not report target commit or RPO loss")
        else:
            if self.target_commit is None or self.target_committed_at is None:
                raise ValueError("non-empty expectation requires target commit metadata")
            if (
                self.latest_recovered_at is None
                or self.latest_recovered_at > self.target_committed_at
            ):
                if self.rpo_loss_seconds is not None or self.rpo_within_limit:
                    raise ValueError("unbounded/inverted recovery must fail RPO")
            else:
                expected_loss = _elapsed_seconds(self.latest_recovered_at, self.target_committed_at)
                if self.rpo_loss_seconds != expected_loss:
                    raise ValueError("rpo_loss_seconds disagrees with recovered/target timestamps")
                if self.rpo_within_limit != (expected_loss <= Decimal(self.rpo_limit_seconds)):
                    raise ValueError("rpo_within_limit disagrees with loss seconds and limit")

        has_error = any(issue.severity == "error" for issue in self.issues)
        facts_match = self.expected_facts is None or self.replayed_facts == self.expected_facts
        commit_boundary_exact = (
            self.latest_recovered_commit is not None
            and self.target_commit is not None
            and self.latest_recovered_commit == self.target_commit
        )
        if (
            self.expected_snapshots == 0
            and self.recovered_snapshots == 0
            and self.expected_objects == 0
            and self.extra_objects == 0
            and not has_error
        ):
            expected_status: RestoreStatus = "empty"
        elif (
            self.recovered_snapshots > 0
            and self.recovered_snapshots == self.expected_snapshots
            and commit_boundary_exact
            and self.missing_commits == 0
            and self.mismatched_commits == 0
            and self.missing_objects == 0
            and self.corrupt_objects == 0
            and self.rpo_within_limit
            and self.rto_within_limit
            and self.ledger_reconciled
            and facts_match
            and not has_error
        ):
            expected_status = "passed"
        else:
            expected_status = "failed"

        if self.status != expected_status:
            raise ValueError(f"status must be {expected_status} for this report")
        return self


def _record_digest(store: ObjectStore, digests: dict[str, int], digest: str) -> None:
    if digest in digests:
        return
    digests[digest] = len(store.get(digest))


def capture_restore_manifest(
    store: ObjectStore,
    machine: TimeMachine,
    *,
    as_of: date,
) -> tuple[RestoreManifest, bytes]:
    """Export a Time Machine index and capture exact pre-failure commits and object sizes."""
    index_payload = export_time_machine(machine)
    replay_time_machine(store, index_payload)

    commits: list[ExpectedCommit] = []
    object_sizes: dict[str, int] = {}
    fact_count = 0
    for snapshot in machine.snapshots:
        commits.append(
            ExpectedCommit(
                sequence=snapshot.sequence,
                snapshot_digest=snapshot.digest(),
                committed_at=snapshot.committed_at,
            )
        )
        for version in snapshot.accepted:
            fact_count += 1
            _record_digest(store, object_sizes, version.content_digest)
            fact_obj = loads_strict_json(store.get(version.content_digest))
            if isinstance(fact_obj, dict) and fact_obj.get("format") in _LINKED_FACT_FORMATS:
                receipt_digest = fact_obj.get("receipt_digest")
                raw_sha256 = fact_obj.get("raw_sha256")
                if isinstance(receipt_digest, str):
                    _record_digest(store, object_sizes, receipt_digest)
                if isinstance(raw_sha256, str):
                    _record_digest(store, object_sizes, raw_sha256)

    manifest = RestoreManifest(
        as_of=as_of,
        commits=tuple(commits),
        objects=tuple(
            ManifestObject(digest=digest, byte_size=object_sizes[digest])
            for digest in sorted(object_sizes)
        ),
        expected_facts=fact_count,
    )
    return manifest, index_payload


def _audit_objects(
    store: ObjectStore,
    objects: Sequence[ManifestObject],
    issues: list[Issue],
) -> tuple[int, int, int, int]:
    verified = 0
    missing = 0
    corrupt = 0
    expected_digests = {entry.digest for entry in objects}
    for entry in objects:
        subject = entry.digest[:12]
        try:
            content = store.get(entry.digest)
        except FileNotFoundError:
            missing += 1
            issues.append(
                _issue("missing-object", "error", subject, "expected manifest object is missing")
            )
            continue
        except (IntegrityError, OSError, ValueError) as error:
            corrupt += 1
            issues.append(
                _issue(
                    "corrupt-object",
                    "error",
                    subject,
                    f"stored object failed verification: {type(error).__name__}",
                )
            )
            continue
        if len(content) != entry.byte_size:
            corrupt += 1
            issues.append(
                _issue(
                    "corrupt-object",
                    "error",
                    subject,
                    f"expected {entry.byte_size} bytes, observed {len(content)}",
                )
            )
            continue
        verified += 1

    extra = 0
    if store.objects.is_dir():
        for bucket in sorted(store.objects.iterdir()):
            if not bucket.is_dir():
                continue
            for obj_path in sorted(bucket.iterdir()):
                if not obj_path.is_file():
                    continue
                digest = obj_path.name
                if digest not in expected_digests:
                    extra += 1
                    issues.append(
                        _issue(
                            "extra-object",
                            "warning",
                            digest[:12],
                            "unexpected object exists in restored ObjectStore outside manifest",
                        )
                    )
    return verified, missing, corrupt, extra


def _split_contiguous_prefix(index_payload: bytes) -> tuple[bytes, tuple[int, ...]] | None:
    """Detect non-contiguous WAL sequence gaps and extract the contiguous prefix payload."""
    if not isinstance(index_payload, bytes) or not 0 < len(index_payload) <= MAX_INDEX_BYTES:
        return None
    try:
        data = loads_strict_json(index_payload)
    except (ValueError, ArithmeticError, UnicodeError, RecursionError):
        return None
    if (
        not isinstance(data, dict)
        or data.get("format") != INDEX_FORMAT
        or not isinstance(data.get("snapshots"), list)
        or not isinstance(data.get("snapshot_digests"), list)
        or len(data["snapshots"]) != len(data["snapshot_digests"])
    ):
        return None
    raw_snaps: list[object] = data["snapshots"]
    raw_digests: list[object] = data["snapshot_digests"]
    gap_seqs: list[int] = []
    prefix_snaps: list[object] = []
    prefix_digests: list[object] = []
    expected_seq = 1
    found_gap = False
    for snap, digest in zip(raw_snaps, raw_digests, strict=True):
        seq = snap.get("sequence") if isinstance(snap, dict) else None
        if isinstance(seq, bool) or not isinstance(seq, int):
            return None
        if seq != expected_seq:
            found_gap = True
            if seq > expected_seq:
                gap_seqs.extend(range(expected_seq, seq))
            break
        prefix_snaps.append(snap)
        prefix_digests.append(digest)
        expected_seq += 1
    if not found_gap:
        return None
    prefix_bytes = json.dumps(
        {
            "format": INDEX_FORMAT,
            "snapshots": prefix_snaps,
            "snapshot_digests": prefix_digests,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return prefix_bytes, tuple(gap_seqs)


def verify_restore(
    store: ObjectStore,
    index_payload: bytes,
    manifest: RestoreManifest,
    *,
    restore_started_at: AwareDatetime,
    restore_completed_at: AwareDatetime,
    rpo_limit_seconds: int = DEFAULT_RPO_LIMIT_SECONDS,
    rto_limit_seconds: int = DEFAULT_RTO_LIMIT_SECONDS,
) -> RestoreReport:
    """Audit a restored ObjectStore and Time Machine index against a pre-failure manifest."""
    if isinstance(rpo_limit_seconds, bool) or rpo_limit_seconds < 0:
        raise ValueError("rpo_limit_seconds cannot be negative")
    if isinstance(rto_limit_seconds, bool) or rto_limit_seconds < 0:
        raise ValueError("rto_limit_seconds cannot be negative")
    _require_aware(restore_started_at, "restore_started_at")
    _require_aware(restore_completed_at, "restore_completed_at")
    rto_elapsed = _elapsed_seconds(restore_started_at, restore_completed_at)
    rto_ok = rto_elapsed <= Decimal(rto_limit_seconds)

    issues: list[Issue] = []
    if not rto_ok:
        issues.append(
            _issue(
                "rto-exceeded",
                "error",
                "rto",
                f"elapsed recovery {rto_elapsed}s exceeds limit {rto_limit_seconds}s",
            )
        )

    verified_objects, missing_objects, corrupt_objects, extra_objects = _audit_objects(
        store, manifest.objects, issues
    )
    expected_by_seq = {commit.sequence: commit for commit in manifest.commits}
    expected_snapshots = len(manifest.commits)
    target_commit = manifest.commits[-1].sequence if manifest.commits else None
    target_committed_at = manifest.commits[-1].committed_at if manifest.commits else None

    if expected_snapshots == 0 and len(manifest.objects) > 0:
        issues.append(
            _issue(
                "uncommitted-objects",
                "error",
                "manifest",
                "manifest lists raw objects with zero committed snapshots",
            )
        )

    recovered_snapshots = 0
    replayed_facts = 0
    missing_commits = expected_snapshots
    mismatched_commits = 0
    latest_recovered_commit: int | None = None
    latest_recovered_at: AwareDatetime | None = None
    ledger_reconciled = False

    replay_target = index_payload
    wal_gap_seqs: tuple[int, ...] = ()
    gap_split = _split_contiguous_prefix(index_payload)
    if gap_split is not None:
        replay_target, wal_gap_seqs = gap_split
        for seq in wal_gap_seqs:
            issues.append(
                _issue(
                    "wal-gap",
                    "error",
                    f"seq-{seq}",
                    "non-contiguous commit sequence stopped recovery at consistent prefix",
                )
            )

    try:
        rebuilt = replay_time_machine(store, replay_target)
    except (AcceptanceError, IntegrityError, FileNotFoundError, OSError, ValueError) as error:
        issues.append(
            _issue(
                "replay-failed",
                "error",
                "time-machine-index",
                f"acceptance replay failed: {error}",
            )
        )
        if expected_snapshots > 0:
            issues.append(
                _issue(
                    "missing-commit",
                    "error",
                    f"seq-1..{target_commit}",
                    "no consistent Time Machine commit recovered",
                )
            )
    else:
        recovered_snapshots = len(rebuilt.snapshots)
        replayed_facts = sum(len(snapshot.accepted) for snapshot in rebuilt.snapshots)
        recovered_by_seq = {snapshot.sequence: snapshot for snapshot in rebuilt.snapshots}

        for snapshot in rebuilt.snapshots:
            expected = expected_by_seq.get(snapshot.sequence)
            if expected is None:
                mismatched_commits += 1
                issues.append(
                    _issue(
                        "snapshot-mismatch",
                        "error",
                        f"seq-{snapshot.sequence}",
                        "recovered snapshot is absent from pre-failure manifest",
                    )
                )
                continue
            if snapshot.digest() != expected.snapshot_digest or snapshot.committed_at.astimezone(
                UTC
            ) != expected.committed_at.astimezone(UTC):
                mismatched_commits += 1
                issues.append(
                    _issue(
                        "snapshot-mismatch",
                        "error",
                        f"seq-{snapshot.sequence}",
                        "recovered snapshot digest or committed_at disagrees with manifest",
                    )
                )

        missing_seqs = [seq for seq in expected_by_seq if seq not in recovered_by_seq]
        missing_commits = len(missing_seqs)
        for seq in missing_seqs:
            if seq in wal_gap_seqs:
                continue
            issues.append(
                _issue(
                    "missing-commit",
                    "error",
                    f"seq-{seq}",
                    "committed snapshot missing from recovery boundary",
                )
            )

        if rebuilt.snapshots:
            latest = rebuilt.snapshots[-1]
            latest_recovered_commit = latest.sequence
            latest_recovered_at = latest.committed_at

        facts_match = manifest.expected_facts is None or replayed_facts == manifest.expected_facts
        if not facts_match and missing_commits == 0 and mismatched_commits == 0:
            issues.append(
                _issue(
                    "fact-count-mismatch",
                    "error",
                    "time-machine-facts",
                    f"expected {manifest.expected_facts} facts, replayed {replayed_facts}",
                )
            )

        ledger_reconciled = (
            not wal_gap_seqs
            and missing_commits == 0
            and mismatched_commits == 0
            and missing_objects == 0
            and corrupt_objects == 0
            and facts_match
            and not (expected_snapshots == 0 and len(manifest.objects) > 0)
        )

    rpo_loss_seconds: Decimal | None = None
    if expected_snapshots == 0:
        rpo_within_limit = True
    elif target_committed_at is None or latest_recovered_at is None:
        rpo_within_limit = False
    elif latest_recovered_at > target_committed_at:
        rpo_within_limit = False
        issues.append(
            _issue(
                "inverted-commit-time",
                "error",
                f"seq-{latest_recovered_commit}",
                "recovered commit timestamp is newer than pre-failure target commit",
            )
        )
    else:
        rpo_loss_seconds = _elapsed_seconds(latest_recovered_at, target_committed_at)
        rpo_within_limit = rpo_loss_seconds <= Decimal(rpo_limit_seconds)
        if not rpo_within_limit:
            issues.append(
                _issue(
                    "rpo-exceeded",
                    "error",
                    "rpo",
                    f"measured data loss {rpo_loss_seconds}s exceeds limit {rpo_limit_seconds}s",
                )
            )

    ordered = tuple(sorted(issues, key=lambda item: (item.severity, item.code, item.subject)))
    has_error = any(item.severity == "error" for item in ordered)
    facts_match_final = manifest.expected_facts is None or replayed_facts == manifest.expected_facts
    commit_boundary_exact = (
        latest_recovered_commit is not None
        and target_commit is not None
        and latest_recovered_commit == target_commit
    )
    if (
        expected_snapshots == 0
        and recovered_snapshots == 0
        and len(manifest.objects) == 0
        and extra_objects == 0
        and not has_error
    ):
        status: RestoreStatus = "empty"
    elif (
        recovered_snapshots > 0
        and recovered_snapshots == expected_snapshots
        and commit_boundary_exact
        and missing_commits == 0
        and mismatched_commits == 0
        and missing_objects == 0
        and corrupt_objects == 0
        and rpo_within_limit
        and rto_ok
        and ledger_reconciled
        and facts_match_final
        and not has_error
    ):
        status = "passed"
    else:
        status = "failed"

    return RestoreReport(
        as_of=manifest.as_of,
        rpo_limit_seconds=rpo_limit_seconds,
        rto_limit_seconds=rto_limit_seconds,
        target_commit=target_commit,
        target_committed_at=target_committed_at,
        latest_recovered_commit=latest_recovered_commit,
        latest_recovered_at=latest_recovered_at,
        rpo_loss_seconds=rpo_loss_seconds,
        rpo_within_limit=rpo_within_limit,
        restore_started_at=restore_started_at,
        restore_completed_at=restore_completed_at,
        rto_elapsed_seconds=rto_elapsed,
        rto_within_limit=rto_ok,
        expected_snapshots=expected_snapshots,
        recovered_snapshots=recovered_snapshots,
        missing_commits=missing_commits,
        mismatched_commits=mismatched_commits,
        expected_facts=manifest.expected_facts,
        replayed_facts=replayed_facts,
        expected_objects=len(manifest.objects),
        verified_objects=verified_objects,
        missing_objects=missing_objects,
        corrupt_objects=corrupt_objects,
        extra_objects=extra_objects,
        ledger_reconciled=ledger_reconciled,
        status=status,
        issues=ordered,
    )


def run_restore_drill(
    source_store: ObjectStore,
    machine: TimeMachine,
    restored_root: Path,
    *,
    as_of: date,
    rpo_limit_seconds: int = DEFAULT_RPO_LIMIT_SECONDS,
    rto_limit_seconds: int = DEFAULT_RTO_LIMIT_SECONDS,
) -> RestoreReport:
    """Copy a live Time Machine store into a clean isolated root and verify full recovery."""
    resolved_target = restored_root.resolve()
    if resolved_target == source_store.root:
        raise ValueError("restored_root must be isolated from source_store.root")
    if resolved_target.exists() and any(resolved_target.iterdir()):
        raise ValueError("restored_root must be an empty directory for a clean drill")

    manifest, index_payload = capture_restore_manifest(source_store, machine, as_of=as_of)
    resolved_target.mkdir(parents=True, exist_ok=True)
    restored_store = ObjectStore(resolved_target)
    started_at = datetime.now(UTC)
    for entry in manifest.objects:
        restored_store.put([source_store.get(entry.digest)])
    replay_time_machine(restored_store, index_payload)
    completed_at = datetime.now(UTC)
    return verify_restore(
        restored_store,
        index_payload,
        manifest,
        restore_started_at=started_at,
        restore_completed_at=completed_at,
        rpo_limit_seconds=rpo_limit_seconds,
        rto_limit_seconds=rto_limit_seconds,
    )


def render_text(report: RestoreReport) -> str:
    """A compact summary of recovery boundaries, RPO/RTO and completeness."""
    lines = [
        f"restore status={report.status} as_of={report.as_of.isoformat()} "
        f"ledger_reconciled={report.ledger_reconciled}",
        f"commits={report.recovered_snapshots}/{report.expected_snapshots} "
        f"latest={report.latest_recovered_commit} target={report.target_commit} "
        f"missing={report.missing_commits} mismatched={report.mismatched_commits}",
        f"rpo_loss_s={report.rpo_loss_seconds} (limit={report.rpo_limit_seconds}s, "
        f"ok={report.rpo_within_limit}) rto_elapsed_s={report.rto_elapsed_seconds} "
        f"(limit={report.rto_limit_seconds}s, ok={report.rto_within_limit})",
        f"objects verified={report.verified_objects}/{report.expected_objects} "
        f"missing={report.missing_objects} corrupt={report.corrupt_objects} "
        f"extra={report.extra_objects} facts={report.replayed_facts}",
    ]
    for issue in report.issues[:20]:
        lines.append(f"{issue.severity:<7} {issue.code:<18} {issue.subject}: {issue.message}")
    if len(report.issues) > 20:
        lines.append(f"... {len(report.issues) - 20} more issues")
    return "\n".join(lines)


def _parse_nonnegative_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be non-negative")
    return parsed


def _parse_aware_datetime(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise argparse.ArgumentTypeError("timestamp must include timezone offset")
    return parsed


def _read_bounded(path: Path, limit: int, label: str) -> bytes:
    size = path.stat().st_size
    if size <= 0 or size > limit:
        raise ValueError(f"{label} size out of bounds ({size} bytes)")
    return path.read_bytes()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="sanjaya-restore",
        description="Verify restored ObjectStore and Time Machine index against RPO/RTO limits",
    )
    parser.add_argument("--store-root", type=Path, required=True, help="restored ObjectStore root")
    parser.add_argument("--index", type=Path, required=True, help="Time Machine acceptance index")
    parser.add_argument("--manifest", type=Path, required=True, help="pre-failure manifest JSON")
    parser.add_argument(
        "--started-at",
        type=_parse_aware_datetime,
        required=True,
        help="restore start ISO-8601 with timezone",
    )
    parser.add_argument(
        "--completed-at",
        type=_parse_aware_datetime,
        required=True,
        help="restore completion ISO-8601 with timezone",
    )
    parser.add_argument(
        "--rpo-seconds",
        type=_parse_nonnegative_int,
        default=DEFAULT_RPO_LIMIT_SECONDS,
        help="maximum RPO loss in seconds (default: 900)",
    )
    parser.add_argument(
        "--rto-seconds",
        type=_parse_nonnegative_int,
        default=DEFAULT_RTO_LIMIT_SECONDS,
        help="maximum RTO elapsed seconds (default: 3600)",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)
    try:
        manifest_bytes = _read_bounded(args.manifest, MAX_MANIFEST_BYTES, "manifest")
        if manifest_bytes.startswith(b"\xef\xbb\xbf"):
            manifest_bytes = manifest_bytes[3:]
        manifest = RestoreManifest.model_validate(loads_strict_json(manifest_bytes))
        store = ObjectStore(args.store_root)
        index_payload = _read_bounded(args.index, MAX_INDEX_BYTES, "index")
        report = verify_restore(
            store,
            index_payload,
            manifest,
            restore_started_at=args.started_at,
            restore_completed_at=args.completed_at,
            rpo_limit_seconds=args.rpo_seconds,
            rto_limit_seconds=args.rto_seconds,
        )
    except (OSError, ValueError, TypeError, ArithmeticError, RecursionError) as error:
        print(f"restore verification failed: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True))
    else:
        print(render_text(report))
    return 0 if report.status == "passed" and not report.issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
