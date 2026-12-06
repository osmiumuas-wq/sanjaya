"""Sandboxed read-only point-in-time data adapter for upstream challengers (Ch. 3.1 / 12.5)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC
from decimal import Decimal
from hashlib import sha256
from types import MappingProxyType
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StrictBool,
    StringConstraints,
)

from sanjaya.features.pit_store import PointInTimeFeatureStore
from sanjaya.ingest.exchange.eod import IST
from sanjaya.kg.economic_graph import IndiaEconomicKG
from sanjaya.value.value_card import ValueCard

PipelineName = Literal["trading_agents", "ai_hedge_fund", "finrobot"]

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]
Digest64 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
CleanStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
FiniteDecimal = Annotated[Decimal, Field(allow_inf_nan=False)]
FrozenDecimalMap = Annotated[
    Mapping[CleanStr, FiniteDecimal],
    AfterValidator(lambda v: MappingProxyType(dict(v))),
    PlainSerializer(lambda v: dict(v), return_type=dict[CleanStr, FiniteDecimal]),
]


class AdapterError(ValueError):
    """Raised when an upstream adapter request would leak future data or mismatched entities."""


def _mask_identifier(raw_id: str) -> str:
    return f"ANON_{sha256(raw_id.encode('utf-8')).hexdigest()[:12]}"


class AdapterRequest(BaseModel):
    """Read-only export request targeting a sandboxed upstream research pipeline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline_name: PipelineName
    symbol: CleanStr
    as_of: Clock
    feature_names: tuple[CleanStr, ...] = Field(min_length=1)
    anonymise: StrictBool = False
    anonymised_alias: CleanStr | None = None


class UpstreamDataPack(BaseModel):
    """Point-in-time, read-only evidence pack for challenger research pipelines."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pipeline_name: PipelineName
    entity_token: CleanStr
    anonymised: bool
    as_of: Clock
    feature_values: FrozenDecimalMap
    missing_features: tuple[CleanStr, ...]
    kg_active_edge_count: int = Field(ge=0)
    kg_neighbour_tokens: tuple[CleanStr, ...]
    value_card_status: str | None = None
    buy_below_price_inr: Decimal | None = None
    bundle_digest: Digest64
    read_only: Literal[True] = True
    contains_order_tools: Literal[False] = False
    is_investment_advice: Literal[False] = False


def build_upstream_pit_pack(
    request: AdapterRequest,
    *,
    feature_store: PointInTimeFeatureStore,
    kg: IndiaEconomicKG | None = None,
    value_card: ValueCard | None = None,
) -> UpstreamDataPack:
    """Build a strictly causal, optionally anonymised evidence pack from verified stores."""
    request = AdapterRequest.model_validate(request)
    as_of_ist_day = request.as_of.astimezone(IST).date()

    if value_card is not None:
        value_card = ValueCard.model_validate(value_card)
        if value_card.symbol != request.symbol:
            raise AdapterError(
                f"ValueCard symbol {value_card.symbol!r} != request symbol {request.symbol!r}"
            )
        if value_card.as_of > as_of_ist_day:
            raise AdapterError(
                f"look-ahead forbidden: ValueCard date {value_card.as_of.isoformat()} "
                f"exceeds adapter cutoff {as_of_ist_day.isoformat()}"
            )

    pit_row = feature_store.query_as_of(
        request.symbol,
        request.feature_names,
        request.as_of,
    )

    if kg is not None:
        touching_edges = [
            edge
            for edge in kg.active_edges_as_of(request.as_of)
            if edge.source_id == request.symbol or edge.target_id == request.symbol
        ]
        raw_neighbours = sorted(
            {
                edge.target_id if edge.source_id == request.symbol else edge.source_id
                for edge in touching_edges
            }
        )
        edge_count = len(touching_edges)
        neighbour_tokens = tuple(
            sorted(_mask_identifier(item) for item in raw_neighbours)
            if request.anonymise
            else raw_neighbours
        )
    else:
        edge_count = 0
        neighbour_tokens = ()

    entity_token = (
        (
            request.anonymised_alias
            if request.anonymised_alias is not None
            else _mask_identifier(request.symbol)
        )
        if request.anonymise
        else request.symbol
    )

    vc_status = value_card.status if value_card is not None else None
    buy_below = value_card.buy_below_price_inr if value_card is not None else None

    canonical = {
        "anonymised": bool(request.anonymise),
        "as_of": request.as_of.isoformat(),
        "buy_below_price_inr": str(buy_below) if buy_below is not None else None,
        "entity_token": entity_token,
        "feature_values": {k: str(pit_row.values[k]) for k in sorted(pit_row.values)},
        "kg_active_edge_count": edge_count,
        "kg_neighbour_tokens": list(neighbour_tokens),
        "missing_features": list(pit_row.missing_features),
        "pipeline_name": request.pipeline_name,
        "value_card_status": vc_status,
    }
    digest = sha256(
        json.dumps(canonical, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).hexdigest()

    return UpstreamDataPack(
        pipeline_name=request.pipeline_name,
        entity_token=entity_token,
        anonymised=bool(request.anonymise),
        as_of=request.as_of,
        feature_values=MappingProxyType(dict(pit_row.values)),
        missing_features=pit_row.missing_features,
        kg_active_edge_count=edge_count,
        kg_neighbour_tokens=neighbour_tokens,
        value_card_status=vc_status,
        buy_below_price_inr=buy_below,
        bundle_digest=digest,
    )
