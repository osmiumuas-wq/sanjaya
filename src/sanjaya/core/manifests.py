"""Fail-closed declarative governance manifest loader and cross-validator."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

from sanjaya.decision.autonomy_ladder import AutonomyLevel
from sanjaya.decision.constitution import InstrumentClass
from sanjaya.decision.divisions_and_panic import DIVISION_SPECS, AllDivision
from sanjaya.ingest.exchange.eod import loads_strict_json

CleanStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
LongText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=512,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]

_CASH_INSTRUMENTS = frozenset({"cash_equity", "liquid_etf", "index_etf"})
_REQUIRED_PROHIBITED = frozenset(
    {"margin", "futures", "options", "short_sale", "intraday", "swing"}
)
_REQUIRED_WORKFLOW_NAMES = frozenset(
    {
        "morning",
        "results-day",
        "annual-report",
        "nightly-allocation",
        "panic",
        "weekly-review",
        "monthly-review",
        "quarterly-letter",
    }
)


class ManifestError(ValueError):
    """Raised when a governance manifest violates schema, signing, or Plan limits."""


class ConstitutionArticleRef(BaseModel):
    """Reference entry for one of the twelve Constitutional articles."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    number: StrictInt = Field(ge=1, le=12)
    title: CleanStr


class MandateDocument(BaseModel):
    """Declarative owner mandate manifest (signature required before A2/A3)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1]
    signed: StrictBool
    owner_signature_ref: CleanStr | None
    max_autonomy_level: AutonomyLevel
    prohibited_instruments: tuple[InstrumentClass, ...]
    articles: tuple[ConstitutionArticleRef, ...]
    is_investment_advice: Literal[False]

    @model_validator(mode="after")
    def _validate_mandate(self) -> Self:
        if self.max_autonomy_level in {"A2", "A3"} and (
            not self.signed or self.owner_signature_ref is None
        ):
            raise ManifestError("O3 violation: live autonomy A2/A3 requires signed owner mandate")
        if {a.number for a in self.articles} != set(range(1, 13)):
            raise ManifestError("mandate must reference all 12 Buffett Constitution articles")
        if set(self.prohibited_instruments) != _REQUIRED_PROHIBITED:
            raise ManifestError(
                "mandate must prohibit all leverage/derivative/intraday instruments"
            )
        return self


class DivisionCharterEntry(BaseModel):
    """Charter entry verified against DIVISION_SPECS."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: AllDivision
    min_sleeve_fraction: Decimal = Field(ge=0, le=1, allow_inf_nan=False)
    max_sleeve_fraction: Decimal = Field(ge=0, le=1, allow_inf_nan=False)
    max_position_fraction: Decimal = Field(ge=0, le=1, allow_inf_nan=False)
    trim_position_fraction: Decimal | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    max_failed_deal_loss_fraction: Decimal | None = Field(
        default=None, ge=0, le=1, allow_inf_nan=False
    )
    min_after_tax_cagr: Decimal | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)


class DivisionCharterManifest(BaseModel):
    """Manifest encoding all five Plan 14.1/15.7 divisions."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1]
    divisions: tuple[DivisionCharterEntry, ...]

    @model_validator(mode="after")
    def _validate_against_code_specs(self) -> Self:
        names = [entry.name for entry in self.divisions]
        if len(set(names)) != len(names) or set(names) != set(DIVISION_SPECS):
            raise ManifestError("divisions manifest must list each of the 5 divisions exactly once")
        for entry in self.divisions:
            spec = DIVISION_SPECS[entry.name]
            if (
                entry.min_sleeve_fraction != spec.min_sleeve_fraction
                or entry.max_sleeve_fraction != spec.max_sleeve_fraction
                or entry.max_position_fraction != spec.max_position_fraction
                or entry.trim_position_fraction != spec.trim_position_fraction
                or entry.max_failed_deal_loss_fraction != spec.max_failed_deal_loss_fraction
                or entry.min_after_tax_cagr != spec.min_after_tax_cagr
            ):
                raise ManifestError(
                    f"division {entry.name!r} charter drifts from DIVISION_SPECS constants"
                )
        return self


class PlaybookCardManifest(BaseModel):
    """Starter preregistered playbook manifest card confined to cash instruments."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    playbook_id: CleanStr
    division: AllDivision
    side: Literal["entry", "exit", "reserve"]
    instrument_class: InstrumentClass
    stage: Literal["research", "paper", "pilot", "live", "retired"]
    gauntlet_gate: CleanStr

    @model_validator(mode="after")
    def _validate_cash_only(self) -> Self:
        if self.instrument_class not in _CASH_INSTRUMENTS:
            raise ManifestError(
                f"playbook {self.playbook_id!r} uses excluded instrument {self.instrument_class!r}"
            )
        return self


class PlaybookLibraryManifest(BaseModel):
    """Registry manifest of preregistered playbooks."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1]
    playbooks: tuple[PlaybookCardManifest, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        ids = [card.playbook_id for card in self.playbooks]
        if len(set(ids)) != len(ids):
            raise ManifestError("duplicate playbook_id in playbook library manifest")
        return self


class WorkflowSpecManifest(BaseModel):
    """Declarative schedule and code-gate contract for a Plan 13.4 workflow."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: CleanStr
    schedule: CleanStr
    skills: tuple[CleanStr, ...] = Field(min_length=1)
    code_evaluated_gates: StrictBool
    on_failure: Literal["stop_and_alert"]

    @model_validator(mode="after")
    def _require_code_gates(self) -> Self:
        if self.code_evaluated_gates is not True:
            raise ManifestError(f"workflow {self.name!r} must enforce code_evaluated_gates=true")
        return self


class WorkflowCatalogueManifest(BaseModel):
    """Complete manifest covering all eight Plan 13.4 scheduled/event workflows."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1]
    workflows: tuple[WorkflowSpecManifest, ...]

    @model_validator(mode="after")
    def _validate_catalogue(self) -> Self:
        names = [wf.name for wf in self.workflows]
        if len(set(names)) != len(names) or set(names) != _REQUIRED_WORKFLOW_NAMES:
            raise ManifestError("workflows manifest must include all 8 Plan 13.4 workflows")
        return self


class OperatingSlot(BaseModel):
    """One slot in the Plan 8.5 IST daily operating cycle."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ist_window: CleanStr
    phase: CleanStr
    description: LongText


class PanicStageManifest(BaseModel):
    """Declarative Panic Protocol stage threshold and daily deployment ceiling."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    stage: Literal[1, 2, 3]
    drawdown_threshold_pct: Decimal = Field(gt=0, le=1, allow_inf_nan=False)
    dry_powder_deploy_fraction: Decimal = Field(gt=0, le=1, allow_inf_nan=False)
    daily_cap_fraction: Decimal = Field(gt=0, le=1, allow_inf_nan=False)

    @model_validator(mode="after")
    def _validate_daily_cap(self) -> Self:
        if self.daily_cap_fraction != Decimal("0.05"):
            raise ManifestError("Panic stage daily_cap_fraction must equal 0.05")
        return self


class OperatingCycleManifest(BaseModel):
    """IST trading-day schedule and Plan 15.8 panic deployment parameters."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1]
    timezone: Literal["Asia/Kolkata"]
    automated_login_allowed: StrictBool
    daily_cycle: tuple[OperatingSlot, ...] = Field(min_length=9)
    panic_stages: tuple[PanicStageManifest, ...]

    @model_validator(mode="after")
    def _validate_cycle(self) -> Self:
        if self.automated_login_allowed is not False:
            raise ManifestError("automated_login_allowed must remain False (human 2FA required)")
        if {item.stage for item in self.panic_stages} != {1, 2, 3}:
            raise ManifestError("operating cycle must declare Panic Protocol stages 1, 2, and 3")
        return self


class RepositoryManifestBundle(BaseModel):
    """Typed cross-validated bundle of all repository governance JSON manifests."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mandate: MandateDocument
    divisions: DivisionCharterManifest
    playbooks: PlaybookLibraryManifest
    workflows: WorkflowCatalogueManifest
    operating_cycle: OperatingCycleManifest


def _load_json_object(path: Path) -> object:
    if not path.is_file():
        raise ManifestError(f"missing governance manifest: {path}")
    return loads_strict_json(path.read_bytes())


def load_repository_manifests(root: Path = Path(".")) -> RepositoryManifestBundle:
    """Load and cross-validate all five declarative governance manifests under ``root``."""
    mandate = MandateDocument.model_validate(
        _load_json_object(root / "constitution" / "mandate.template.json")
    )
    divisions = DivisionCharterManifest.model_validate(
        _load_json_object(root / "divisions" / "charters.v1.json")
    )
    playbooks = PlaybookLibraryManifest.model_validate(
        _load_json_object(root / "playbooks" / "library.v1.json")
    )
    workflows = WorkflowCatalogueManifest.model_validate(
        _load_json_object(root / "workflows" / "manifests.v1.json")
    )
    operating_cycle = OperatingCycleManifest.model_validate(
        _load_json_object(root / "sessions" / "operating_cycle.v1.json")
    )
    return RepositoryManifestBundle(
        mandate=mandate,
        divisions=divisions,
        playbooks=playbooks,
        workflows=workflows,
        operating_cycle=operating_cycle,
    )
