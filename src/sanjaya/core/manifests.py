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

SeverityLevel = Literal["SEV1", "SEV2", "SEV3"]
_REQUIRED_SEVERITIES = frozenset({"SEV1", "SEV2", "SEV3"})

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
        if self.signed and self.owner_signature_ref is None:
            raise ManifestError("signed mandate requires owner_signature_ref")
        if not self.signed and self.owner_signature_ref is not None:
            raise ManifestError("unsigned mandate must keep owner_signature_ref=None")
        if self.max_autonomy_level in {"A2", "A3"} and (
            not self.signed or self.owner_signature_ref is None
        ):
            raise ManifestError("O3 violation: live autonomy A2/A3 requires signed owner mandate")
        if len(self.articles) != 12 or {a.number for a in self.articles} != set(range(1, 13)):
            raise ManifestError(
                "mandate must reference all 12 Buffett Constitution articles without duplicates"
            )
        if (
            len(self.prohibited_instruments) != len(_REQUIRED_PROHIBITED)
            or set(self.prohibited_instruments) != _REQUIRED_PROHIBITED
        ):
            raise ManifestError(
                "mandate must prohibit all leverage/derivative/intraday instruments cleanly"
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
        if len(self.panic_stages) != 3 or {item.stage for item in self.panic_stages} != {1, 2, 3}:
            raise ManifestError(
                "operating cycle must declare Panic Protocol stages 1, 2, and 3 without duplicates"
            )
        ordered = sorted(self.panic_stages, key=lambda item: item.stage)
        if not (
            ordered[0].drawdown_threshold_pct
            < ordered[1].drawdown_threshold_pct
            < ordered[2].drawdown_threshold_pct
        ):
            raise ManifestError("panic stage drawdown_threshold_pct must increase strictly")
        if not (
            ordered[0].dry_powder_deploy_fraction
            < ordered[1].dry_powder_deploy_fraction
            < ordered[2].dry_powder_deploy_fraction
        ):
            raise ManifestError("panic stage dry_powder_deploy_fraction must increase strictly")
        return self


class SeveritySpec(BaseModel):
    """Incident severity acknowledgement and mitigation contract (Plan 20.2)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    level: SeverityLevel
    ack_sla_minutes: StrictInt = Field(ge=1)
    mitigation_action: CleanStr
    description: LongText


class OpsRunbookEntry(BaseModel):
    """Operational runbook contract enforcing zero automated login or real order dispatch."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    runbook_id: CleanStr
    title: CleanStr
    severity: SeverityLevel
    trigger: LongText
    steps: tuple[LongText, ...] = Field(min_length=1)
    verification: LongText
    automated_broker_login_allowed: StrictBool
    auto_places_real_orders: StrictBool

    @model_validator(mode="after")
    def _enforce_hard_ops_rules(self) -> Self:
        if self.automated_broker_login_allowed is not False:
            raise ManifestError(
                f"runbook {self.runbook_id!r} must enforce automated_broker_login_allowed=false"
            )
        if self.auto_places_real_orders is not False:
            raise ManifestError(
                f"runbook {self.runbook_id!r} must enforce auto_places_real_orders=false"
            )
        return self


class OpsRunbookManifest(BaseModel):
    """Declarative Chapter 20 incident runbook and RPO/RTO recovery manifest."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1]
    rpo_minutes: StrictInt = Field(ge=1, le=15)
    rto_minutes: StrictInt = Field(ge=1, le=60)
    severities: tuple[SeveritySpec, ...]
    runbooks: tuple[OpsRunbookEntry, ...] = Field(min_length=6)

    @model_validator(mode="after")
    def _validate_runbooks(self) -> Self:
        sev_levels = [s.level for s in self.severities]
        if len(set(sev_levels)) != len(sev_levels) or set(sev_levels) != _REQUIRED_SEVERITIES:
            raise ManifestError("severities must define SEV1, SEV2, SEV3 without duplicates")
        ids = [rb.runbook_id for rb in self.runbooks]
        if len(set(ids)) != len(ids):
            raise ManifestError("duplicate runbook_id in ops runbooks manifest")
        if not any(rb.severity == "SEV1" for rb in self.runbooks):
            raise ManifestError("ops runbooks must include at least one SEV1 emergency runbook")
        return self


class OpsSloEntry(BaseModel):
    """Declarative Chapter 20 SLO metric threshold and escalation rule."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    slo_id: CleanStr
    dimension: CleanStr
    metric_name: CleanStr
    comparator: Literal[">=", "<=", "=="]
    target_value: Decimal = Field(allow_inf_nan=False)
    unit: CleanStr
    window: CleanStr
    escalation_severity: SeverityLevel
    description: LongText


class OpsSloManifest(BaseModel):
    """Declarative Chapter 20 service-level objectives and recovery bounds."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal[1]
    rpo_minutes: StrictInt = Field(ge=1, le=15)
    rto_minutes: StrictInt = Field(ge=1, le=60)
    slos: tuple[OpsSloEntry, ...] = Field(min_length=6)

    @model_validator(mode="after")
    def _validate_slos(self) -> Self:
        ids = [slo.slo_id for slo in self.slos]
        if len(set(ids)) != len(ids):
            raise ManifestError("duplicate slo_id in ops SLO manifest")
        if not any(slo.escalation_severity == "SEV1" for slo in self.slos):
            raise ManifestError("ops SLO manifest must define at least one SEV1 SLO")
        return self


class RepositoryManifestBundle(BaseModel):
    """Typed cross-validated bundle of all repository governance & ops JSON manifests."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mandate: MandateDocument
    divisions: DivisionCharterManifest
    playbooks: PlaybookLibraryManifest
    workflows: WorkflowCatalogueManifest
    operating_cycle: OperatingCycleManifest
    ops_runbooks: OpsRunbookManifest
    ops_slos: OpsSloManifest

    @model_validator(mode="after")
    def _cross_validate_bundle(self) -> Self:
        if self.mandate.max_autonomy_level in {"R", "A0", "A1"}:
            bad_stages = [
                card.playbook_id
                for card in self.playbooks.playbooks
                if card.stage in {"pilot", "live"}
            ]
            if bad_stages:
                raise ManifestError(
                    f"playbooks {bad_stages!r} cannot hold stage 'pilot'/'live' while "
                    f"mandate max_autonomy_level={self.mandate.max_autonomy_level}"
                )
        if self.ops_runbooks.rpo_minutes != self.ops_slos.rpo_minutes:
            raise ManifestError("ops_runbooks.rpo_minutes must match ops_slos.rpo_minutes")
        if self.ops_runbooks.rto_minutes != self.ops_slos.rto_minutes:
            raise ManifestError("ops_runbooks.rto_minutes must match ops_slos.rto_minutes")
        return self


def _load_json_object(path: Path) -> object:
    if not path.is_file():
        raise ManifestError(f"missing governance manifest: {path}")
    return loads_strict_json(path.read_bytes())


def load_repository_manifests(root: Path = Path(".")) -> RepositoryManifestBundle:
    """Load and cross-validate all seven declarative governance & ops manifests."""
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
    ops_runbooks = OpsRunbookManifest.model_validate(
        _load_json_object(root / "ops" / "runbooks.v1.json")
    )
    ops_slos = OpsSloManifest.model_validate(_load_json_object(root / "ops" / "slos.v1.json"))
    return RepositoryManifestBundle(
        mandate=mandate,
        divisions=divisions,
        playbooks=playbooks,
        workflows=workflows,
        operating_cycle=operating_cycle,
        ops_runbooks=ops_runbooks,
        ops_slos=ops_slos,
    )
