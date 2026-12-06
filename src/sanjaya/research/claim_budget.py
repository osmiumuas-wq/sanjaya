"""Frozen ClaimFamily, full-vector Holm oracle and atomic budget receipts (Chapter 35.5 / Q05).

Implements ADR-074 / Q05 (Holm 1979; Howard et al. 2021):
- Registers a finite ``ClaimFamily`` before any score exposure, preserving candidate
  ancestry so renamed descendants or restarted monitors cannot reset a shared budget.
- Computes the exact step-down Holm adjusted p-value vector across the full frozen family
  (retaining missing/uninformative endpoints conservatively as ``p = 1``, never shrinking
  the family denominator or admitting post hoc exploratory claims).
- Persists durable idempotent ``BudgetReceipt`` records atomically (temp file + fsync +
  ``os.replace``) BEFORE mutating in-memory state, keyed by
  ``(family_id, look_id, claim_manifest_sha256)`` so retried or restarted disclosures
  return the exact committed receipt without double-charging or restoring budget.
- Tracks descriptive/passive dashboard exposures, carries uncertain exposure status
  across subsequent looks until reconciled, persists safety suspensions across restarts,
  and leaves safety suspension immediate.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from sanjaya.ingest.exchange.eod import loads_strict_json
from sanjaya.research.interval_scoring import ONE, ZERO

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
ExposureKind = Literal["confirmatory_readout", "descriptive_look", "passive_dashboard"]
ReadoutValidity = Literal["confirmatory", "exploratory_only", "uncertain_exposed"]
MAX_STATE_BYTES = 10 * 1024 * 1024
MAX_FWER_TESTS = 1_000_000


class ClaimBudgetError(ValueError):
    """Base error for Q05 claim-family, Holm, exposure or budget-receipt violations."""


class BudgetExhaustedError(ClaimBudgetError):
    """Raised when a requested inferential look exceeds remaining registered alpha budget."""


def _clean_text(name: str, value: str) -> str:
    if _CONTROL_CHAR_RE.search(value):
        raise ClaimBudgetError(f"{name} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ClaimBudgetError(f"{name} must not be empty")
    return cleaned


def _require_aware(name: str, value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ClaimBudgetError(f"{name} must be timezone-aware")
    return value


def _canonical_decimal_str(value: Decimal) -> str:
    if value == ZERO:
        return "0"
    return format(value.normalize(), "f")


class PlannedReadout(BaseModel):
    """One pre-registered inferential look inside a ``ClaimFamily`` alpha-spending schedule."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    look_id: str = Field(min_length=1)
    alpha_allocation: Decimal = Field(gt=ZERO, lt=ONE)
    description: str = Field(min_length=1)

    @field_validator("look_id", "description")
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @model_validator(mode="after")
    def _finite_alpha(self) -> Self:
        if not self.alpha_allocation.is_finite():
            raise ValueError("alpha_allocation must be finite")
        return self


class ClaimFamily(BaseModel):
    """Chapter 35.5 frozen finite family of confirmatory claims registered before exposure."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    family_id: str = Field(min_length=1)
    root_ancestry_id: str = Field(min_length=1)
    candidate_ids: tuple[str, ...] = Field(min_length=1)
    claims: tuple[str, ...] = Field(min_length=1)
    endpoints: tuple[str, ...] = Field(min_length=1)
    horizons: tuple[str, ...] = Field(min_length=1)
    slices: tuple[str, ...] = Field(min_length=1)
    exclusions: tuple[str, ...] = ()
    error_target: Decimal = Field(gt=ZERO, lt=ONE)
    minimum_meaningful_effect: Decimal = Field(ge=ZERO)
    planned_readouts: tuple[PlannedReadout, ...] = Field(min_length=1)
    stopping_rule: str = Field(min_length=1)
    multiple_testing_method: Literal["holm"] = "holm"

    @field_validator("family_id", "root_ancestry_id", "stopping_rule")
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @field_validator("candidate_ids", "claims", "endpoints", "horizons", "slices", "exclusions")
    @classmethod
    def _clean_unique_tuples(cls, values: tuple[str, ...], info: object) -> tuple[str, ...]:
        field_name = str(getattr(info, "field_name", "field"))
        cleaned = tuple(_clean_text(field_name, item) for item in values)
        if len(set(cleaned)) != len(cleaned):
            raise ValueError(f"{field_name} cannot contain duplicate entries")
        return cleaned

    @model_validator(mode="after")
    def _validate_budget_schedule(self) -> Self:
        if not self.error_target.is_finite() or not self.minimum_meaningful_effect.is_finite():
            raise ValueError("error_target and minimum_meaningful_effect must be finite")
        look_ids = [r.look_id for r in self.planned_readouts]
        if len(set(look_ids)) != len(look_ids):
            raise ValueError("planned_readouts cannot contain duplicate look_id values")
        total_alloc = sum((r.alpha_allocation for r in self.planned_readouts), ZERO)
        if total_alloc > self.error_target:
            raise ValueError(
                f"total alpha_allocation ({total_alloc}) exceeds error_target ({self.error_target})"
            )
        return self


@dataclass(frozen=True)
class HolmClaimOutcome:
    """One claim's raw and step-down Holm adjusted p-value inside a frozen family."""

    claim_id: str
    raw_p_value: Decimal
    was_missing_conservative: bool
    adjusted_p_value: Decimal
    rejected: bool

    def __post_init__(self) -> None:
        _clean_text("claim_id", self.claim_id)
        for attr in ("raw_p_value", "adjusted_p_value"):
            val = getattr(self, attr)
            if not val.is_finite() or val < ZERO or val > ONE:
                raise ClaimBudgetError(f"{attr} must be finite and in [0, 1]")
        if self.adjusted_p_value < self.raw_p_value:
            raise ClaimBudgetError("adjusted_p_value cannot be less than raw_p_value")
        if self.was_missing_conservative and (
            self.raw_p_value != ONE or self.adjusted_p_value != ONE or self.rejected
        ):
            raise ClaimBudgetError(
                "missing conservative claim must retain raw_p=1, adjusted_p=1, rejected=False"
            )


def independent_null_fwer(alpha: Decimal, num_tests: int) -> Decimal:
    """Illustrative FWER ``1 - (1 - alpha)^k`` for independent true-null tests only."""
    if not alpha.is_finite() or alpha <= ZERO or alpha >= ONE:
        raise ClaimBudgetError("alpha must lie strictly in (0, 1)")
    if (
        isinstance(num_tests, bool)
        or not isinstance(num_tests, int)
        or num_tests < 1
        or num_tests > MAX_FWER_TESTS
    ):
        raise ClaimBudgetError(f"num_tests must be an integer in [1, {MAX_FWER_TESTS}]")
    return ONE - (ONE - alpha) ** num_tests


def _validate_family_p_values(
    family: ClaimFamily,
    raw_p_values: Mapping[str, Decimal | None],
) -> None:
    family_set = set(family.claims)
    unknown = sorted(set(raw_p_values) - family_set)
    if unknown:
        raise ClaimBudgetError(
            f"exploratory/unregistered claim(s) cannot enter frozen family: {unknown}"
        )
    for cid in family.claims:
        val = raw_p_values.get(cid)
        if val is not None and (not val.is_finite() or val < ZERO or val > ONE):
            raise ClaimBudgetError(f"p-value for {cid!r} must be finite and in [0, 1]")


def holm_adjust(
    family: ClaimFamily,
    raw_p_values: Mapping[str, Decimal | None],
    *,
    alpha: Decimal | None = None,
) -> tuple[HolmClaimOutcome, ...]:
    """Compute exact full-vector Holm step-down adjusted p-values for ``family.claims``.

    Missing or uninformative endpoints stay inside the frozen family with conservative
    ``p = 1`` so the family size ``m`` never shrinks. Unknown exploratory claim IDs are
    refused.
    """
    threshold = family.error_target if alpha is None else alpha
    if not threshold.is_finite() or threshold <= ZERO or threshold >= ONE:
        raise ClaimBudgetError("alpha threshold must lie strictly in (0, 1)")

    _validate_family_p_values(family, raw_p_values)

    entries: list[tuple[Decimal, str, bool]] = []
    for cid in family.claims:
        val = raw_p_values.get(cid)
        if val is None:
            entries.append((ONE, cid, True))
        else:
            entries.append((val, cid, False))

    entries.sort(key=lambda item: (item[0], item[1]))
    m = len(entries)
    adjusted_map: dict[str, HolmClaimOutcome] = {}
    running_max = ZERO
    for idx, (p_val, cid, is_missing) in enumerate(entries):
        mult = Decimal(m - idx)
        candidate = min(ONE, mult * p_val)
        running_max = max(running_max, candidate)
        adjusted_map[cid] = HolmClaimOutcome(
            claim_id=cid,
            raw_p_value=p_val,
            was_missing_conservative=is_missing,
            adjusted_p_value=running_max,
            rejected=running_max <= threshold,
        )

    return tuple(adjusted_map[cid] for cid in family.claims)


class BudgetReceipt(BaseModel):
    """Immutable durable receipt keyed by ``(family_id, look_id, claim_manifest_sha256)``."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    receipt_id: str = Field(min_length=1)
    family_id: str = Field(min_length=1)
    root_ancestry_id: str = Field(min_length=1)
    look_id: str = Field(min_length=1)
    claim_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    disclosed_at: AwareDatetime
    alpha_charged: Decimal = Field(gt=ZERO, lt=ONE)
    validity: ReadoutValidity
    adjusted_p_values: tuple[tuple[str, Decimal, bool], ...] = Field(min_length=1)

    @field_validator("receipt_id", "family_id", "root_ancestry_id", "look_id")
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)

    @model_validator(mode="after")
    def _validate_receipt_values(self) -> Self:
        if not self.alpha_charged.is_finite():
            raise ValueError("alpha_charged must be finite")
        seen_claims: set[str] = set()
        for cid, p_val, rejected in self.adjusted_p_values:
            cleaned = _clean_text("adjusted_p_values.claim_id", cid)
            if cleaned != cid or cleaned in seen_claims:
                raise ValueError("adjusted_p_values must contain unique cleaned claim IDs")
            seen_claims.add(cleaned)
            if not p_val.is_finite() or p_val < ZERO or p_val > ONE:
                raise ValueError("adjusted p-value must be finite and in [0, 1]")
            if rejected != (p_val <= self.alpha_charged):
                raise ValueError("rejected flag inconsistent with adjusted p-value and alpha")
        return self


class ExposureRecord(BaseModel):
    """Audit record of any descriptive look, passive dashboard view or readout exposure."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    family_id: str = Field(min_length=1)
    root_ancestry_id: str = Field(min_length=1)
    kind: ExposureKind
    recorded_at: AwareDatetime
    influenced_adaptation: bool
    note: str = Field(min_length=1)

    @field_validator("family_id", "root_ancestry_id", "note")
    @classmethod
    def _clean_required(cls, value: str, info: object) -> str:
        return _clean_text(str(getattr(info, "field_name", "field")), value)


@dataclass(frozen=True)
class SafetySuspensionEvent:
    """Immediate operational safety suspension requiring zero inferential waiting."""

    target_id: str
    suspended_at: datetime
    reason: str
    waited_for_inference: Literal[False] = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "target_id", _clean_text("target_id", self.target_id))
        object.__setattr__(self, "reason", _clean_text("reason", self.reason))
        _require_aware("suspended_at", self.suspended_at)
        if self.waited_for_inference is not False:
            raise ClaimBudgetError("waited_for_inference must remain False")


def _manifest_digest(family: ClaimFamily, raw_p_values: Mapping[str, Decimal | None]) -> str:
    canonical = {
        "family_id": family.family_id,
        "claims": list(family.claims),
        "p_values": {
            cid: (
                None if raw_p_values.get(cid) is None else _canonical_decimal_str(raw_p_values[cid])  # type: ignore[arg-type]
            )
            for cid in family.claims
        },
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256(encoded).hexdigest()


def _write_atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    encoded = (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".claim-budget-", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


class ClaimBudgetLedger:
    """Durable Q05 exposure and alpha-budget ledger resistant to retries, restarts and renames."""

    def __init__(self, state_path: Path | None = None) -> None:
        self._state_path = state_path
        self._families: dict[str, ClaimFamily] = {}
        self._ancestry_budgets: dict[str, Decimal] = {}
        self._ancestry_spent: dict[str, Decimal] = {}
        self._ancestry_adapted: dict[str, bool] = {}
        self._ancestry_uncertain_exposed: dict[str, bool] = {}
        self._receipts_by_key: dict[tuple[str, str], BudgetReceipt] = {}
        self._exposures: list[ExposureRecord] = []
        self._suspensions: list[SafetySuspensionEvent] = []
        if state_path is not None and state_path.exists():
            self._load()

    @property
    def suspensions(self) -> tuple[SafetySuspensionEvent, ...]:
        return tuple(self._suspensions)

    def _build_payload(
        self,
        *,
        families: Mapping[str, ClaimFamily],
        ancestry_budgets: Mapping[str, Decimal],
        ancestry_spent: Mapping[str, Decimal],
        ancestry_adapted: Mapping[str, bool],
        ancestry_uncertain_exposed: Mapping[str, bool],
        receipts: Mapping[tuple[str, str], BudgetReceipt],
        exposures: list[ExposureRecord],
        suspensions: list[SafetySuspensionEvent],
    ) -> dict[str, Any]:
        return {
            "families": {fid: fam.model_dump(mode="json") for fid, fam in families.items()},
            "ancestry_budgets": {k: str(v) for k, v in ancestry_budgets.items()},
            "ancestry_spent": {k: str(v) for k, v in ancestry_spent.items()},
            "ancestry_adapted": dict(ancestry_adapted),
            "ancestry_uncertain_exposed": dict(ancestry_uncertain_exposed),
            "receipts": [rec.model_dump(mode="json") for rec in receipts.values()],
            "exposures": [exp.model_dump(mode="json") for exp in exposures],
            "suspensions": [
                {
                    "target_id": s.target_id,
                    "suspended_at": s.suspended_at.astimezone(UTC).isoformat(),
                    "reason": s.reason,
                }
                for s in suspensions
            ],
        }

    def _persist_payload(self, payload: Mapping[str, Any]) -> None:
        if self._state_path is None:
            return
        _write_atomic_json(self._state_path, payload)

    def _load(self) -> None:
        if self._state_path is None:
            return
        try:
            size = self._state_path.stat().st_size
            if size > MAX_STATE_BYTES:
                raise ClaimBudgetError(
                    f"ClaimBudgetLedger state file exceeds limit ({MAX_STATE_BYTES} bytes)"
                )
            raw = loads_strict_json(self._state_path.read_bytes())
        except ClaimBudgetError:
            raise
        except (OSError, ValueError, UnicodeError, RecursionError, ArithmeticError) as error:
            raise ClaimBudgetError(f"failed to load ClaimBudgetLedger state: {error}") from error

        if not isinstance(raw, dict):
            raise ClaimBudgetError("corrupt ClaimBudgetLedger state file: root must be object")

        try:
            raw_families = raw.get("families", {})
            raw_budgets = raw.get("ancestry_budgets", {})
            raw_spent = raw.get("ancestry_spent", {})
            raw_adapted = raw.get("ancestry_adapted", {})
            raw_uncertain = raw.get("ancestry_uncertain_exposed", {})
            raw_receipts = raw.get("receipts", [])
            raw_exposures = raw.get("exposures", [])
            raw_suspensions = raw.get("suspensions", [])

            if not all(
                isinstance(x, dict)
                for x in (raw_families, raw_budgets, raw_spent, raw_adapted, raw_uncertain)
            ) or not all(
                isinstance(x, list) for x in (raw_receipts, raw_exposures, raw_suspensions)
            ):
                raise ClaimBudgetError("corrupt ClaimBudgetLedger container types")

            families: dict[str, ClaimFamily] = {}
            for fid, fdata in raw_families.items():
                fam = ClaimFamily.model_validate(fdata)
                if fid != fam.family_id:
                    raise ClaimBudgetError(f"mismatched family key {fid!r} != {fam.family_id!r}")
                families[fid] = fam

            budgets: dict[str, Decimal] = {}
            for k, v in raw_budgets.items():
                if not isinstance(k, str) or not isinstance(v, str):
                    raise ClaimBudgetError("ancestry_budgets entries must be string-encoded")
                dec = Decimal(v)
                if not dec.is_finite() or dec <= ZERO or dec >= ONE:
                    raise ClaimBudgetError(f"invalid ancestry budget for {k!r}")
                budgets[k] = dec

            spent: dict[str, Decimal] = {}
            for k, v in raw_spent.items():
                if not isinstance(k, str) or not isinstance(v, str):
                    raise ClaimBudgetError("ancestry_spent entries must be string-encoded")
                dec = Decimal(v)
                if not dec.is_finite() or dec < ZERO:
                    raise ClaimBudgetError(f"invalid ancestry spent for {k!r}")
                spent[k] = dec

            if set(budgets) != set(spent):
                raise ClaimBudgetError("ancestry_budgets and ancestry_spent key sets diverge")

            adapted: dict[str, bool] = {}
            for k in budgets:
                val = raw_adapted.get(k, False)
                if not isinstance(val, bool):
                    raise ClaimBudgetError(f"ancestry_adapted[{k!r}] must be bool")
                adapted[k] = val

            uncertain: dict[str, bool] = {}
            for k in budgets:
                val = raw_uncertain.get(k, False)
                if not isinstance(val, bool):
                    raise ClaimBudgetError(f"ancestry_uncertain_exposed[{k!r}] must be bool")
                uncertain[k] = val

            receipts: dict[tuple[str, str], BudgetReceipt] = {}
            charged_by_root: dict[str, Decimal] = {k: ZERO for k in budgets}
            for rdata in raw_receipts:
                rec = BudgetReceipt.model_validate(rdata)
                rkey = (rec.family_id, rec.look_id)
                if rkey in receipts:
                    raise ClaimBudgetError(f"duplicate receipt key in state file: {rkey}")
                if rec.family_id not in families:
                    raise ClaimBudgetError(f"receipt references unknown family {rec.family_id!r}")
                if rec.root_ancestry_id != families[rec.family_id].root_ancestry_id:
                    raise ClaimBudgetError("receipt root_ancestry_id disagrees with family")
                receipts[rkey] = rec
                charged_by_root[rec.root_ancestry_id] = (
                    charged_by_root.get(rec.root_ancestry_id, ZERO) + rec.alpha_charged
                )

            for root, budget in budgets.items():
                if spent[root] > budget:
                    raise ClaimBudgetError(f"ancestry {root!r} spent exceeds budget")
                if spent[root] != charged_by_root.get(root, ZERO):
                    raise ClaimBudgetError(
                        f"ancestry {root!r} spent ({spent[root]}) disagrees with receipt total "
                        f"({charged_by_root.get(root, ZERO)})"
                    )

            exposures = [ExposureRecord.model_validate(edata) for edata in raw_exposures]
            suspensions: list[SafetySuspensionEvent] = []
            for sdata in raw_suspensions:
                if not isinstance(sdata, dict):
                    raise ClaimBudgetError("suspension entry must be an object")
                suspensions.append(
                    SafetySuspensionEvent(
                        target_id=str(sdata["target_id"]),
                        suspended_at=datetime.fromisoformat(str(sdata["suspended_at"])),
                        reason=str(sdata["reason"]),
                    )
                )
        except ClaimBudgetError:
            raise
        except (ValueError, TypeError, KeyError, InvalidOperation) as error:
            raise ClaimBudgetError(f"invalid ClaimBudgetLedger state: {error}") from error

        self._families = families
        self._ancestry_budgets = budgets
        self._ancestry_spent = spent
        self._ancestry_adapted = adapted
        self._ancestry_uncertain_exposed = uncertain
        self._receipts_by_key = receipts
        self._exposures = exposures
        self._suspensions = suspensions

    def register_family(self, family: ClaimFamily) -> None:
        """Register a ClaimFamily; renamed descendants share their ``root_ancestry_id`` budget."""
        if family.family_id in self._families:
            raise ClaimBudgetError(f"family already registered: {family.family_id}")
        root = family.root_ancestry_id
        next_budgets = dict(self._ancestry_budgets)
        next_spent = dict(self._ancestry_spent)
        next_adapted = dict(self._ancestry_adapted)
        next_uncertain = dict(self._ancestry_uncertain_exposed)
        if root not in next_budgets:
            next_budgets[root] = family.error_target
            next_spent[root] = ZERO
            next_adapted[root] = False
            next_uncertain[root] = False
        elif family.error_target > next_budgets[root]:
            raise ClaimBudgetError(
                f"descendant family {family.family_id!r} cannot widen root ancestry "
                f"{root!r} budget above {next_budgets[root]}"
            )
        next_families = {**self._families, family.family_id: family}
        payload = self._build_payload(
            families=next_families,
            ancestry_budgets=next_budgets,
            ancestry_spent=next_spent,
            ancestry_adapted=next_adapted,
            ancestry_uncertain_exposed=next_uncertain,
            receipts=self._receipts_by_key,
            exposures=self._exposures,
            suspensions=self._suspensions,
        )
        self._persist_payload(payload)
        self._families = next_families
        self._ancestry_budgets = next_budgets
        self._ancestry_spent = next_spent
        self._ancestry_adapted = next_adapted
        self._ancestry_uncertain_exposed = next_uncertain

    def remaining_budget(self, root_ancestry_id: str) -> Decimal:
        """Return unspent inferential alpha budget for a candidate ancestry."""
        if root_ancestry_id not in self._ancestry_budgets:
            raise ClaimBudgetError(f"unknown root_ancestry_id: {root_ancestry_id}")
        return self._ancestry_budgets[root_ancestry_id] - self._ancestry_spent[root_ancestry_id]

    def record_exposure(
        self,
        family_id: str,
        *,
        kind: ExposureKind,
        recorded_at: datetime,
        influenced_adaptation: bool,
        note: str,
    ) -> ExposureRecord:
        """Record any score exposure (including passive dashboards) and mark adapted runs."""
        _require_aware("recorded_at", recorded_at)
        try:
            family = self._families[family_id]
        except KeyError as error:
            raise ClaimBudgetError(f"unknown family_id: {family_id}") from error
        record = ExposureRecord(
            family_id=family_id,
            root_ancestry_id=family.root_ancestry_id,
            kind=kind,
            recorded_at=recorded_at,
            influenced_adaptation=influenced_adaptation,
            note=note,
        )
        next_exposures = [*self._exposures, record]
        next_adapted = dict(self._ancestry_adapted)
        if influenced_adaptation:
            next_adapted[family.root_ancestry_id] = True
        payload = self._build_payload(
            families=self._families,
            ancestry_budgets=self._ancestry_budgets,
            ancestry_spent=self._ancestry_spent,
            ancestry_adapted=next_adapted,
            ancestry_uncertain_exposed=self._ancestry_uncertain_exposed,
            receipts=self._receipts_by_key,
            exposures=next_exposures,
            suspensions=self._suspensions,
        )
        self._persist_payload(payload)
        self._exposures = next_exposures
        self._ancestry_adapted = next_adapted
        return record

    def disclose_readout(
        self,
        family_id: str,
        *,
        look_id: str,
        raw_p_values: Mapping[str, Decimal | None],
        disclosed_at: datetime,
        uncertain_prior_disclosure: bool = False,
    ) -> BudgetReceipt:
        """Atomically persist alpha reservation and return an idempotent durable receipt."""
        _require_aware("disclosed_at", disclosed_at)
        try:
            family = self._families[family_id]
        except KeyError as error:
            raise ClaimBudgetError(f"unknown family_id: {family_id}") from error

        planned = next((r for r in family.planned_readouts if r.look_id == look_id), None)
        if planned is None:
            raise ClaimBudgetError(f"look_id {look_id!r} is not pre-registered in {family_id!r}")

        # Validate p-values and reject unregistered exploratory claims BEFORE idempotency lookup.
        _validate_family_p_values(family, raw_p_values)
        digest = _manifest_digest(family, raw_p_values)
        key = (family_id, look_id)
        existing = self._receipts_by_key.get(key)
        if existing is not None:
            if existing.claim_manifest_sha256 != digest:
                raise ClaimBudgetError(
                    f"conflicting claim manifest for already-disclosed ({family_id}, {look_id})"
                )
            return existing

        root = family.root_ancestry_id
        remaining = self.remaining_budget(root)
        if planned.alpha_allocation > remaining:
            raise BudgetExhaustedError(
                f"look {look_id!r} needs alpha={planned.alpha_allocation}, "
                f"only {remaining} remaining for ancestry {root!r}"
            )

        outcomes = holm_adjust(family, raw_p_values, alpha=planned.alpha_allocation)
        prior_uncertain = self._ancestry_uncertain_exposed.get(root, False)
        if uncertain_prior_disclosure or prior_uncertain:
            validity: ReadoutValidity = "uncertain_exposed"
        elif self._ancestry_adapted.get(root, False):
            validity = "exploratory_only"
        else:
            validity = "confirmatory"

        receipt = BudgetReceipt(
            receipt_id=f"{family_id}:{look_id}:{digest[:16]}",
            family_id=family_id,
            root_ancestry_id=root,
            look_id=look_id,
            claim_manifest_sha256=digest,
            disclosed_at=disclosed_at.astimezone(UTC),
            alpha_charged=planned.alpha_allocation,
            validity=validity,
            adjusted_p_values=tuple(
                (item.claim_id, item.adjusted_p_value, item.rejected) for item in outcomes
            ),
        )
        next_spent = {
            **self._ancestry_spent,
            root: self._ancestry_spent[root] + planned.alpha_allocation,
        }
        next_uncertain = dict(self._ancestry_uncertain_exposed)
        if uncertain_prior_disclosure:
            next_uncertain[root] = True
        next_receipts = {**self._receipts_by_key, key: receipt}
        next_exposures = [
            *self._exposures,
            ExposureRecord(
                family_id=family_id,
                root_ancestry_id=root,
                kind="confirmatory_readout",
                recorded_at=disclosed_at.astimezone(UTC),
                influenced_adaptation=False,
                note=f"disclosed {look_id} ({validity})",
            ),
        ]
        # Persist readout manifest and budget reservation BEFORE mutating memory or disclosing.
        payload = self._build_payload(
            families=self._families,
            ancestry_budgets=self._ancestry_budgets,
            ancestry_spent=next_spent,
            ancestry_adapted=self._ancestry_adapted,
            ancestry_uncertain_exposed=next_uncertain,
            receipts=next_receipts,
            exposures=next_exposures,
            suspensions=self._suspensions,
        )
        self._persist_payload(payload)
        self._ancestry_spent = next_spent
        self._ancestry_uncertain_exposed = next_uncertain
        self._receipts_by_key = next_receipts
        self._exposures = next_exposures
        return receipt

    def trigger_safety_suspension(
        self,
        *,
        target_id: str,
        suspended_at: datetime,
        reason: str,
    ) -> SafetySuspensionEvent:
        """Safety suspension acts immediately without waiting for inferential evidence."""
        _require_aware("suspended_at", suspended_at)
        event = SafetySuspensionEvent(
            target_id=target_id,
            suspended_at=suspended_at.astimezone(UTC),
            reason=reason,
        )
        next_suspensions = [*self._suspensions, event]
        payload = self._build_payload(
            families=self._families,
            ancestry_budgets=self._ancestry_budgets,
            ancestry_spent=self._ancestry_spent,
            ancestry_adapted=self._ancestry_adapted,
            ancestry_uncertain_exposed=self._ancestry_uncertain_exposed,
            receipts=self._receipts_by_key,
            exposures=self._exposures,
            suspensions=next_suspensions,
        )
        self._persist_payload(payload)
        self._suspensions = next_suspensions
        return event
