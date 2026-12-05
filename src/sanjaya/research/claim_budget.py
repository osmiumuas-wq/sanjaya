"""Frozen ClaimFamily, full-vector Holm oracle and atomic budget receipts (Chapter 35.5 / Q05).

Implements ADR-074 / Q05 (Holm 1979; Howard et al. 2021):
- Registers a finite ``ClaimFamily`` before any score exposure, preserving candidate
  ancestry so renamed descendants or restarted monitors cannot reset a shared budget.
- Computes the exact step-down Holm adjusted p-value vector across the full frozen family
  (retaining missing/uninformative endpoints conservatively as ``p = 1``, never shrinking
  the family denominator or admitting post hoc exploratory claims).
- Persists durable idempotent ``BudgetReceipt`` records keyed by
  ``(family_id, look_id, claim_manifest_sha256)`` so retried, concurrent or restarted
  disclosures return the exact committed receipt without double-charging or restoring budget.
- Tracks descriptive/passive dashboard exposures and downgrades adapted runs to
  ``exploratory_only``, while leaving safety suspension immediate.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from sanjaya.ingest.exchange.eod import loads_strict_json
from sanjaya.research.interval_scoring import ONE, ZERO

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
ExposureKind = Literal["confirmatory_readout", "descriptive_look", "passive_dashboard"]
ReadoutValidity = Literal["confirmatory", "exploratory_only", "uncertain_exposed"]


class ClaimBudgetError(ValueError):
    """Base error for Q05 claim-family, Holm, exposure or budget-receipt violations."""


class BudgetExhaustedError(ClaimBudgetError):
    """Raised when a requested inferential look exceeds remaining registered alpha budget."""


def _clean_text(name: str, value: str) -> str:
    if _CONTROL_CHAR_RE.search(value):
        raise ValueError(f"{name} cannot contain control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{name} must not be empty")
    return cleaned


def _require_aware(name: str, value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ClaimBudgetError(f"{name} must be timezone-aware")
    return value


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


def independent_null_fwer(alpha: Decimal, num_tests: int) -> Decimal:
    """Illustrative FWER ``1 - (1 - alpha)^k`` for independent true-null tests only."""
    if not alpha.is_finite() or alpha <= ZERO or alpha >= ONE:
        raise ClaimBudgetError("alpha must lie strictly in (0, 1)")
    if isinstance(num_tests, bool) or num_tests < 1:
        raise ClaimBudgetError("num_tests must be a positive integer")
    return ONE - (ONE - alpha) ** num_tests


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

    family_set = set(family.claims)
    unknown = sorted(set(raw_p_values) - family_set)
    if unknown:
        raise ClaimBudgetError(
            f"exploratory/unregistered claim(s) cannot enter frozen family: {unknown}"
        )

    entries: list[tuple[Decimal, str, bool]] = []
    for cid in family.claims:
        val = raw_p_values.get(cid)
        if val is None:
            entries.append((ONE, cid, True))
        else:
            if not val.is_finite() or val < ZERO or val > ONE:
                raise ClaimBudgetError(f"p-value for {cid!r} must be finite and in [0, 1]")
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
    alpha_charged: Decimal = Field(ge=ZERO)
    validity: ReadoutValidity
    adjusted_p_values: tuple[tuple[str, Decimal, bool], ...]


class ExposureRecord(BaseModel):
    """Audit record of any descriptive look, passive dashboard view or readout exposure."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    family_id: str = Field(min_length=1)
    root_ancestry_id: str = Field(min_length=1)
    kind: ExposureKind
    recorded_at: AwareDatetime
    influenced_adaptation: bool
    note: str = Field(min_length=1)


@dataclass(frozen=True)
class SafetySuspensionEvent:
    """Immediate operational safety suspension requiring zero inferential waiting."""

    target_id: str
    suspended_at: datetime
    reason: str
    waited_for_inference: Literal[False] = False


def _manifest_digest(family: ClaimFamily, raw_p_values: Mapping[str, Decimal | None]) -> str:
    canonical = {
        "family_id": family.family_id,
        "claims": list(family.claims),
        "p_values": {
            cid: (None if raw_p_values.get(cid) is None else str(raw_p_values[cid]))
            for cid in family.claims
        },
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256(encoded).hexdigest()


class ClaimBudgetLedger:
    """Durable Q05 exposure and alpha-budget ledger resistant to retries, restarts and renames."""

    def __init__(self, state_path: Path | None = None) -> None:
        self._state_path = state_path
        self._families: dict[str, ClaimFamily] = {}
        self._ancestry_budgets: dict[str, Decimal] = {}
        self._ancestry_spent: dict[str, Decimal] = {}
        self._ancestry_adapted: dict[str, bool] = {}
        self._receipts_by_key: dict[tuple[str, str], BudgetReceipt] = {}
        self._exposures: list[ExposureRecord] = []
        self._suspensions: list[SafetySuspensionEvent] = []
        if state_path is not None and state_path.exists():
            self._load()

    def _save(self) -> None:
        if self._state_path is None:
            return
        payload = {
            "families": {fid: fam.model_dump(mode="json") for fid, fam in self._families.items()},
            "ancestry_budgets": {k: str(v) for k, v in self._ancestry_budgets.items()},
            "ancestry_spent": {k: str(v) for k, v in self._ancestry_spent.items()},
            "ancestry_adapted": dict(self._ancestry_adapted),
            "receipts": [rec.model_dump(mode="json") for rec in self._receipts_by_key.values()],
            "exposures": [exp.model_dump(mode="json") for exp in self._exposures],
        }
        encoded = json.dumps(payload, sort_keys=True, indent=2) + "\n"
        self._state_path.write_text(encoded, encoding="utf-8", newline="\n")

    def _load(self) -> None:
        if self._state_path is None:
            return
        raw = loads_strict_json(self._state_path.read_bytes())
        if not isinstance(raw, dict):
            raise ClaimBudgetError("corrupt ClaimBudgetLedger state file")
        for fid, fdata in raw.get("families", {}).items():
            self._families[fid] = ClaimFamily.model_validate(fdata)
        for k, v in raw.get("ancestry_budgets", {}).items():
            self._ancestry_budgets[k] = Decimal(str(v))
        for k, v in raw.get("ancestry_spent", {}).items():
            self._ancestry_spent[k] = Decimal(str(v))
        for k, v in raw.get("ancestry_adapted", {}).items():
            self._ancestry_adapted[k] = bool(v)
        for rdata in raw.get("receipts", []):
            rec = BudgetReceipt.model_validate(rdata)
            self._receipts_by_key[(rec.family_id, rec.look_id)] = rec
        for edata in raw.get("exposures", []):
            self._exposures.append(ExposureRecord.model_validate(edata))

    def register_family(self, family: ClaimFamily) -> None:
        """Register a ClaimFamily; renamed descendants share their ``root_ancestry_id`` budget."""
        if family.family_id in self._families:
            raise ClaimBudgetError(f"family already registered: {family.family_id}")
        root = family.root_ancestry_id
        if root not in self._ancestry_budgets:
            self._ancestry_budgets[root] = family.error_target
            self._ancestry_spent[root] = ZERO
            self._ancestry_adapted[root] = False
        elif family.error_target > self._ancestry_budgets[root]:
            raise ClaimBudgetError(
                f"descendant family {family.family_id!r} cannot widen root ancestry "
                f"{root!r} budget above {self._ancestry_budgets[root]}"
            )
        self._families[family.family_id] = family
        self._save()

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
        self._exposures.append(record)
        if influenced_adaptation:
            self._ancestry_adapted[family.root_ancestry_id] = True
        self._save()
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
        """Atomically reserve alpha budget and return an idempotent durable ``BudgetReceipt``."""
        _require_aware("disclosed_at", disclosed_at)
        try:
            family = self._families[family_id]
        except KeyError as error:
            raise ClaimBudgetError(f"unknown family_id: {family_id}") from error

        planned = next((r for r in family.planned_readouts if r.look_id == look_id), None)
        if planned is None:
            raise ClaimBudgetError(f"look_id {look_id!r} is not pre-registered in {family_id!r}")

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
        if uncertain_prior_disclosure:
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
        # Persist budget reservation and receipt before returning to caller.
        self._ancestry_spent[root] = self._ancestry_spent[root] + planned.alpha_allocation
        self._receipts_by_key[key] = receipt
        self._exposures.append(
            ExposureRecord(
                family_id=family_id,
                root_ancestry_id=root,
                kind="confirmatory_readout",
                recorded_at=disclosed_at.astimezone(UTC),
                influenced_adaptation=False,
                note=f"disclosed {look_id} ({validity})",
            )
        )
        self._save()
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
            target_id=_clean_text("target_id", target_id),
            suspended_at=suspended_at.astimezone(UTC),
            reason=_clean_text("reason", reason),
        )
        self._suspensions.append(event)
        return event
