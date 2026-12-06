"""A82 independent outcome reconciliation, ambiguous send inspection, and restore epochs."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StringConstraints

Ref = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]

IntendedEffectKind = Literal["ingestion", "report", "backup", "paper_event"]
DispositionState = Literal[
    "intended",
    "verified_completed",
    "verified_already_delivered",
    "safe_idempotent_retry",
    "suspended_residual_duplicate_risk",
    "failed_verification",
]


class OutcomeReconciliationError(ValueError):
    """Epoch fencing breach, missing intent, or unverified completion attempt."""


class _Record(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


class IntendedEffectCheck(_Record):
    """Independent target verification evidence beyond subprocess exit code 0."""

    intent_id: Ref
    effect_kind: IntendedEffectKind
    process_exit_code: StrictInt
    committed_manifest_sha256: Digest | None = None
    observed_object_count: StrictInt | None = Field(default=None, ge=0)
    accepted_generation: StrictInt | None = Field(default=None, ge=1)
    report_body_non_empty: StrictBool = False
    expected_backup_objects: tuple[Ref, ...] = ()
    manifest_present_objects: tuple[Ref, ...] = ()
    restore_verified: StrictBool = False
    ledger_balanced: StrictBool = False
    reconciled_state: StrictBool = False


@dataclass(frozen=True)
class EffectVerificationResult:
    """Result of checking independent completion predicates rather than exit code alone."""

    intent_id: str
    effect_kind: IntendedEffectKind
    process_exit_code: int
    verified: bool
    missing_or_failed_checks: tuple[str, ...]
    disposition: Literal["verified_completed", "failed_verification"]


def verify_intended_effect_completion(check: IntendedEffectCheck) -> EffectVerificationResult:
    """Independently verify ingestion, report, backup, or paper-event target state."""
    check = IntendedEffectCheck.model_validate(check)
    failures: list[str] = []
    if check.process_exit_code != 0:
        failures.append(f"non_zero_exit_code:{check.process_exit_code}")

    if check.effect_kind == "ingestion":
        if check.committed_manifest_sha256 is None:
            failures.append("missing_committed_manifest_sha256")
        if check.observed_object_count is None or check.observed_object_count < 1:
            failures.append("zero_or_missing_ingested_objects")
    elif check.effect_kind == "report":
        if check.accepted_generation is None:
            failures.append("missing_accepted_generation")
        if not check.report_body_non_empty:
            failures.append("empty_report_rejected")
    elif check.effect_kind == "backup":
        missing_objs = sorted(
            set(check.expected_backup_objects) - set(check.manifest_present_objects)
        )
        if missing_objs:
            failures.append(f"backup_manifest_omits_objects:{','.join(missing_objs)}")
        if not check.restore_verified:
            failures.append("backup_recoverability_unverified")
    elif not check.ledger_balanced or not check.reconciled_state:
        failures.append("paper_ledger_unbalanced_or_unreconciled")

    verified = len(failures) == 0
    return EffectVerificationResult(
        intent_id=check.intent_id,
        effect_kind=check.effect_kind,
        process_exit_code=check.process_exit_code,
        verified=verified,
        missing_or_failed_checks=tuple(failures),
        disposition="verified_completed" if verified else "failed_verification",
    )


class ExternalEffectIntent(_Record):
    """Durable pre-send intent binding idempotency key, epoch, authority, and charge cap."""

    intent_id: Ref
    business_idempotency_key: Ref
    deployment_epoch: StrictInt = Field(ge=1)
    authority_generation: StrictInt = Field(ge=1)
    max_charge_inr: NonNegativeDecimal
    destination_id: Ref
    receiver_supports_idempotency: StrictBool


@dataclass(frozen=True)
class LostResponseResolution:
    """Outcome of inspecting target state after a successful send whose response was lost."""

    intent_id: str
    receiver_supports_idempotency: bool
    target_lookup_observed_settled: bool | None
    disposition: DispositionState
    retry_permitted: bool
    blind_retry_blocked: bool
    residual_duplicate_risk: bool


class OutcomeReconciliationCoordinator:
    """Tracks persisted effect intents, resolves lost responses, and fences restore epochs."""

    def __init__(self, *, initial_deployment_epoch: int = 1) -> None:
        if (
            isinstance(initial_deployment_epoch, bool)
            or not isinstance(initial_deployment_epoch, int)
            or initial_deployment_epoch < 1
        ):
            raise OutcomeReconciliationError("initial_deployment_epoch must be integer >= 1")
        self._deployment_epoch = initial_deployment_epoch
        self._dispatch_halted_for_restore = False
        self._intents: dict[str, ExternalEffectIntent] = {}
        self._states: dict[str, DispositionState] = {}
        self._fenced_epochs: set[int] = set()

    @property
    def current_deployment_epoch(self) -> int:
        return self._deployment_epoch

    @property
    def fenced_epochs(self) -> frozenset[int]:
        return frozenset(self._fenced_epochs)

    @property
    def dispatch_halted_for_restore(self) -> bool:
        return self._dispatch_halted_for_restore

    @property
    def states(self) -> Mapping[str, DispositionState]:
        return MappingProxyType(dict(self._states))

    def persist_intent(self, intent: ExternalEffectIntent) -> None:
        """Persist a unique effect intent before dispatch; reject stale or halted epochs."""
        intent = ExternalEffectIntent.model_validate(intent)
        if self._dispatch_halted_for_restore:
            raise OutcomeReconciliationError(
                "dispatch halted awaiting post-restore reconciliation of prior epoch intents"
            )
        if intent.deployment_epoch in self._fenced_epochs:
            raise OutcomeReconciliationError(
                f"deployment epoch {intent.deployment_epoch} is fenced"
            )
        if intent.deployment_epoch != self._deployment_epoch:
            raise OutcomeReconciliationError(
                f"stale deployment_epoch {intent.deployment_epoch} != "
                f"current {self._deployment_epoch}"
            )
        if intent.intent_id in self._intents:
            raise OutcomeReconciliationError(f"duplicate intent_id {intent.intent_id!r}")
        for prev in self._intents.values():
            if prev.business_idempotency_key == intent.business_idempotency_key and (
                self._states[prev.intent_id] == "intended"
            ):
                raise OutcomeReconciliationError(
                    f"ambiguous unresolved intent already active for idempotency key "
                    f"{intent.business_idempotency_key!r}"
                )
        self._intents[intent.intent_id] = intent
        self._states[intent.intent_id] = "intended"

    def resolve_lost_response(
        self,
        intent_id: str,
        *,
        target_lookup_observed_settled: bool | None,
    ) -> LostResponseResolution:
        """Inspect target after lost response; never blind-retry non-idempotent receivers."""
        if intent_id not in self._intents:
            raise OutcomeReconciliationError(f"unknown intent_id {intent_id!r}")
        intent = self._intents[intent_id]

        if not intent.receiver_supports_idempotency:
            disp: DispositionState = "suspended_residual_duplicate_risk"
            retry = False
            dup_risk = True
        elif target_lookup_observed_settled is True:
            disp = "verified_already_delivered"
            retry = False
            dup_risk = False
        elif target_lookup_observed_settled is False:
            disp = "safe_idempotent_retry"
            retry = True
            dup_risk = False
        else:
            disp = "suspended_residual_duplicate_risk"
            retry = False
            dup_risk = True

        self._states[intent_id] = disp
        return LostResponseResolution(
            intent_id=intent_id,
            receiver_supports_idempotency=intent.receiver_supports_idempotency,
            target_lookup_observed_settled=target_lookup_observed_settled,
            disposition=disp,
            retry_permitted=retry,
            blind_retry_blocked=True,
            residual_duplicate_risk=dup_risk,
        )

    def fence_after_restore(self, *, new_external_epoch: int) -> None:
        """Isolate old restored epoch under an external higher epoch and halt dispatch."""
        if (
            isinstance(new_external_epoch, bool)
            or not isinstance(new_external_epoch, int)
            or new_external_epoch <= self._deployment_epoch
        ):
            raise OutcomeReconciliationError(
                "new_external_epoch must strictly exceed restored deployment_epoch"
            )
        self._fenced_epochs.add(self._deployment_epoch)
        self._deployment_epoch = new_external_epoch
        self._dispatch_halted_for_restore = True

    def resume_dispatch_after_restore(self) -> None:
        """Resume dispatch only once every unresolved pre-restore intent is reconciled."""
        unresolved = sorted(
            iid for iid, st in self._states.items() if st in {"intended", "safe_idempotent_retry"}
        )
        if unresolved:
            raise OutcomeReconciliationError(
                f"cannot resume after restore while intents remain unresolved: {unresolved!r}"
            )
        self._dispatch_halted_for_restore = False
