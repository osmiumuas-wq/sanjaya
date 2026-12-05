"""sanjaya-stock360 v0: point-in-time read-only company dossier with citations (T1.5)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from typing import Any, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)

from sanjaya.engines.fundamentals import (
    MAX_COFFEE_CAN_YEARS,
    AnnualFundamental,
    ScreenDisposition,
    cash_conversion,
    compute_roce,
    compute_roe,
    evaluate_coffee_can,
    select_point_in_time_fundamentals,
)
from sanjaya.ingest.exchange.annual_report import AuditOpinion, ParsedAnnualReport
from sanjaya.ingest.exchange.eod import IST
from sanjaya.ingest.exchange.filings import (
    FilingMetadata,
    check_filing_discrepancies,
    is_red_flag_category,
)
from sanjaya.mcp.registry import ReadOnlyMcpRegistry, SkillStateEnvelope
from sanjaya.research.literature import detect_untrusted_instructions
from sanjaya.secmaster import Exchange, NotListed, SecurityMaster, UnknownSecurity, isin_is_valid
from sanjaya.time_machine import Mode, TimeMachine

STOCK360_SCHEMA = "sanjaya.stock360"
STOCK360_VERSION = "0.1.0"
STOCK360_TOOL_NAME = "sanjaya_stock360"
STOCK360_NOTICE = (
    "Point-in-time research summary only; no investment advice, recommendation or order action."
)


def _sanitise_untrusted_text(text: str) -> str:
    if detect_untrusted_instructions(text):
        return "[redacted: untrusted instruction detected]"
    return text


class Citation(BaseModel):
    """Verifiable provenance reference for one assertion in a Stock 360 dossier."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    source_type: Literal[
        "security_master", "time_machine", "filing", "annual_report", "fundamental"
    ]
    ref_id: str = Field(min_length=1)
    known_at: AwareDatetime | None = None
    detail: str = Field(min_length=1)


class FundamentalSnapshotSummary(BaseModel):
    """Latest point-in-time fundamental metrics visible at ``as_of``."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    fiscal_year: StrictInt = Field(ge=1990, le=2099)
    basis: Literal["consolidated", "standalone"]
    sector_kind: Literal["general", "bank", "nbfc"]
    revenue: Decimal
    pat: Decimal
    roce: Decimal | None = None
    roe: Decimal | None = None
    cash_conversion_ratio: Decimal | None = None
    coffee_can_disposition: ScreenDisposition
    coffee_can_failed_years: tuple[StrictInt, ...] = ()
    coffee_can_missing_years: tuple[StrictInt, ...] = ()

    @model_validator(mode="after")
    def _check_finite_and_disposition(self) -> Self:
        for attr in ("revenue", "pat", "roce", "roe", "cash_conversion_ratio"):
            val = getattr(self, attr)
            if val is not None and not val.is_finite():
                raise ValueError(f"{attr} must be finite")
        if self.sector_kind in {"bank", "nbfc"} and self.roce is not None:
            raise ValueError("lender sector fundamentals must not populate non-financial ROCE")
        return self


class FilingTriageSummary(BaseModel):
    """Point-in-time disclosure and governance counts known by ``as_of``."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    visible_filings: StrictInt = Field(ge=0)
    red_flag_filings: StrictInt = Field(ge=0)
    quarantined_filings: StrictInt = Field(default=0, ge=0)
    latest_filing_id: str | None = None
    latest_disseminated_at: AwareDatetime | None = None
    audit_opinions_seen: tuple[AuditOpinion, ...] = ()

    @model_validator(mode="after")
    def _check_counts(self) -> Self:
        if self.red_flag_filings > self.visible_filings:
            raise ValueError("red_flag_filings cannot exceed visible_filings")
        if self.visible_filings == 0 and (
            self.latest_filing_id is not None or self.latest_disseminated_at is not None
        ):
            raise ValueError("latest filing fields must be None when visible_filings == 0")
        return self


class Stock360Dossier(BaseModel):
    """Read-only, non-advisory point-in-time view of one Indian equity as of ``as_of``."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    schema_name: Literal["sanjaya.stock360"] = STOCK360_SCHEMA
    schema_version: Literal["0.1.0"] = STOCK360_VERSION
    isin: str
    exchange: Exchange
    as_of: AwareDatetime
    history_mode: Mode
    snapshot_id: str | None = None
    local_snapshot_id: str | None = None
    company_name: str | None = None
    symbol_on_as_of: str | None = None
    series_on_as_of: str | None = None
    listed_on_as_of: bool
    fundamentals: FundamentalSnapshotSummary | None = None
    filings: FilingTriageSummary
    unavailable_sections: tuple[str, ...]
    citations: tuple[Citation, ...] = ()
    notice: Literal[
        "Point-in-time research summary only; no investment advice, recommendation or order action."
    ] = STOCK360_NOTICE

    @field_validator("isin")
    @classmethod
    def _validate_isin(cls, value: str) -> str:
        if not isin_is_valid(value):
            raise ValueError("invalid ISIN")
        return value


def _filing_visible_at(item: FilingMetadata, cutoff_utc: datetime, mode: Mode) -> bool:
    if mode == "observed":
        return item.observed_at.astimezone(UTC) <= cutoff_utc
    return item.disseminated_at.astimezone(UTC) <= cutoff_utc


def build_stock360(
    master: SecurityMaster,
    *,
    isin: str,
    exchange: Exchange,
    as_of: datetime,
    machine: TimeMachine | None = None,
    mode: Mode = "public",
    fundamentals: Sequence[AnnualFundamental] = (),
    filings: Sequence[FilingMetadata] = (),
    annual_reports: Sequence[ParsedAnnualReport] = (),
    coffee_can_years: int = 10,
) -> Stock360Dossier:
    """Assemble a strictly point-in-time Stock 360 dossier with citations and unknowns."""
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    if not isin_is_valid(isin):
        raise ValueError("invalid ISIN")
    if (
        isinstance(coffee_can_years, bool)
        or not isinstance(coffee_can_years, int)
        or coffee_can_years < 1
        or coffee_can_years > MAX_COFFEE_CAN_YEARS
    ):
        raise ValueError(f"coffee_can_years must be between 1 and {MAX_COFFEE_CAN_YEARS}")

    cutoff_utc = as_of.astimezone(UTC)
    as_of_ist_date = as_of.astimezone(IST).date()
    citations: list[Citation] = []
    unavailable: list[str] = ["price_history", "knowledge_graph", "valuation_card"]

    company_name: str | None = None
    symbol: str | None = None
    series: str | None = None
    listed = False
    security_known = False
    try:
        state = master.state(isin, exchange, as_of_ist_date)
        security_known = True
        listed = state is not None
        if state is not None:
            company_name = state.name
            symbol = state.symbol
            series = state.series
        else:
            security = master.get(isin)
            ordered_names = sorted(security.names, key=lambda period: period.valid_from)
            for period in reversed(ordered_names):
                if period.valid_from <= as_of_ist_date and (
                    period.valid_to is None or period.valid_to >= as_of_ist_date
                ):
                    company_name = period.name
                    break
        citations.append(
            Citation(
                source_type="security_master",
                ref_id=isin,
                detail=f"{exchange} listing state at {as_of_ist_date.isoformat()}: listed={listed}",
            )
        )
    except (UnknownSecurity, NotListed):
        unavailable.append("security_master_record")

    snapshot_id: str | None = None
    local_snapshot_id: str | None = None
    if machine is not None:
        tm_res = machine.as_of(as_of, mode=mode)
        snapshot_id = tm_res.snapshot_id
        local_snapshot_id = tm_res.local_snapshot_id
        tm_ref = snapshot_id or local_snapshot_id or "empty"
        citations.append(
            Citation(
                source_type="time_machine",
                ref_id=tm_ref,
                known_at=cutoff_utc,
                detail=(
                    f"mode={mode}; resolved_facts={len(tm_res.facts)}; "
                    f"quarantined={len(tm_res.quarantined)}"
                ),
            )
        )
    else:
        unavailable.append("time_machine")

    in_window = [
        item
        for item in filings
        if item.isin == isin
        and item.exchange == exchange
        and _filing_visible_at(item, cutoff_utc, mode)
    ]
    superseded_ids = {
        item.supersedes_filing_id for item in in_window if item.supersedes_filing_id is not None
    }
    active_filings = [item for item in in_window if item.filing_id not in superseded_ids]

    discrepancies = check_filing_discrepancies(active_filings)
    conflicting_ids: set[str] = set()
    for issue in discrepancies:
        for part in issue.subject.split(" vs "):
            conflicting_ids.add(part.strip())

    quarantined_count = len(conflicting_ids)
    visible_filings = sorted(
        (
            item
            for item in active_filings
            if mode == "observed" or item.filing_id not in conflicting_ids
        ),
        key=lambda item: (item.disseminated_at.astimezone(UTC), item.filing_id),
    )

    red_flags = sum(1 for item in visible_filings if is_red_flag_category(item.category))
    for item in visible_filings[-5:]:
        safe_title = _sanitise_untrusted_text(item.title)
        citations.append(
            Citation(
                source_type="filing",
                ref_id=item.filing_id,
                known_at=item.disseminated_at,
                detail=f"{item.category} ({item.filing_format}): {safe_title}",
            )
        )

    visible_ids = {item.filing_id for item in visible_filings}
    visible_reports = [report for report in annual_reports if report.filing_id in visible_ids]
    seen_opinions: set[AuditOpinion] = {
        report.audit_opinion for report in visible_reports if report.audit_opinion != "unknown"
    }
    opinions: tuple[AuditOpinion, ...] = tuple(sorted(seen_opinions))
    for report in visible_reports:
        safe_prov = _sanitise_untrusted_text(report.provenance)
        citations.append(
            Citation(
                source_type="annual_report",
                ref_id=report.filing_id,
                detail=f"opinion={report.audit_opinion}; provenance={safe_prov}",
            )
        )

    pit_funds = select_point_in_time_fundamentals(
        fundamentals, isin=isin, as_of=as_of, exchange=exchange
    )
    fund_summary: FundamentalSnapshotSummary | None = None
    if pit_funds and security_known:
        latest_fy = max(pit_funds)
        latest_stmt = pit_funds[latest_fy]
        cc_eval = evaluate_coffee_can(
            master,
            fundamentals,
            isin=isin,
            exchange=exchange,
            as_of=as_of,
            end_fiscal_year=latest_fy,
            years=coffee_can_years,
        )
        roce_val = (
            None if latest_stmt.sector_kind in {"bank", "nbfc"} else compute_roce(latest_stmt)
        )
        fund_summary = FundamentalSnapshotSummary(
            fiscal_year=latest_fy,
            basis=latest_stmt.basis,
            sector_kind=latest_stmt.sector_kind,
            revenue=latest_stmt.revenue,
            pat=latest_stmt.pat,
            roce=roce_val,
            roe=compute_roe(latest_stmt),
            cash_conversion_ratio=cash_conversion(latest_stmt),
            coffee_can_disposition=cc_eval.disposition,
            coffee_can_failed_years=cc_eval.failed_years,
            coffee_can_missing_years=cc_eval.missing_years,
        )
        citations.append(
            Citation(
                source_type="fundamental",
                ref_id=f"{isin}:FY{latest_fy}:{latest_stmt.basis}",
                known_at=latest_stmt.known_at,
                detail=f"Coffee Can ({coffee_can_years}y)={cc_eval.disposition}",
            )
        )
    else:
        unavailable.append("fundamentals")

    return Stock360Dossier(
        isin=isin,
        exchange=exchange,
        as_of=cutoff_utc,
        history_mode=mode,
        snapshot_id=snapshot_id,
        local_snapshot_id=local_snapshot_id,
        company_name=company_name,
        symbol_on_as_of=symbol,
        series_on_as_of=series,
        listed_on_as_of=listed,
        fundamentals=fund_summary,
        filings=FilingTriageSummary(
            visible_filings=len(visible_filings),
            red_flag_filings=red_flags,
            quarantined_filings=quarantined_count,
            latest_filing_id=visible_filings[-1].filing_id if visible_filings else None,
            latest_disseminated_at=(
                visible_filings[-1].disseminated_at if visible_filings else None
            ),
            audit_opinions_seen=opinions,
        ),
        unavailable_sections=tuple(sorted(set(unavailable))),
        citations=tuple(citations),
    )


def build_stock360_state_envelope(
    dossier: Stock360Dossier,
    *,
    input_hashes: Sequence[str] = (),
    ledger_ids: Sequence[str] = (),
) -> SkillStateEnvelope:
    """Wrap a Stock360 dossier inside a verified Chapter 13.3 state envelope."""
    return SkillStateEnvelope.build(
        schema_name=STOCK360_SCHEMA,
        schema_version=STOCK360_VERSION,
        as_of=dossier.as_of,
        snapshot_id=dossier.snapshot_id,
        skill_name="sanjaya-stock360",
        skill_version=STOCK360_VERSION,
        payload=dossier.model_dump(mode="json"),
        input_hashes=input_hashes,
        ledger_ids=ledger_ids,
    )


def _parse_as_of_arg(value: datetime | str) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value)
    else:
        raise ValueError("as_of must be a timezone-aware datetime or ISO-8601 string")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    return parsed


def register_stock360_tool(
    registry: ReadOnlyMcpRegistry,
    *,
    master: SecurityMaster,
    machine: TimeMachine | None = None,
    fundamentals: Sequence[AnnualFundamental] = (),
    filings: Sequence[FilingMetadata] = (),
    annual_reports: Sequence[ParsedAnnualReport] = (),
) -> None:
    """Register the read-only ``sanjaya_stock360`` MCP tool in the sandboxed registry."""

    def _handle(
        *,
        isin: str,
        exchange: Exchange,
        as_of: datetime | str,
        mode: Mode = "public",
        coffee_can_years: int = 10,
    ) -> dict[str, Any]:
        parsed_as_of = _parse_as_of_arg(as_of)
        dossier = build_stock360(
            master,
            isin=isin,
            exchange=exchange,
            as_of=parsed_as_of,
            machine=machine,
            mode=mode,
            fundamentals=fundamentals,
            filings=filings,
            annual_reports=annual_reports,
            coffee_can_years=coffee_can_years,
        )
        input_hashes = tuple(
            sorted(
                {
                    sha256(f"{c.source_type}:{c.ref_id}".encode()).hexdigest()
                    for c in dossier.citations
                }
            )
        )
        return build_stock360_state_envelope(
            dossier,
            input_hashes=input_hashes,
        ).model_dump(mode="json")

    registry.register(
        STOCK360_TOOL_NAME,
        description="Read-only point-in-time company 360 research dossier with citations.",
        handler=_handle,
        read_only=True,
    )
