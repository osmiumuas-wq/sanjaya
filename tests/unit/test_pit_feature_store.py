"""Tests for bi-temporal PointInTimeFeatureStore."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from sanjaya.features.pit_store import (
    FeatureDefinition,
    FeatureObservation,
    FeatureStoreError,
    PointInTimeFeatureStore,
)

DIGEST_A = "a" * 64
DIGEST_B = "b" * 64
DIGEST_C = "c" * 64


def _ts(year: int, month: int, day: int, hour: int = 12) -> datetime:
    return datetime(year, month, day, hour, 0, tzinfo=UTC)


def test_bitemporal_latest_revision_and_valid_at_selection() -> None:
    store = PointInTimeFeatureStore()
    roce = FeatureDefinition(
        name="roce_pct",
        version=1,
        unit="pct",
        description="Return on capital employed",
        source_layer="L2_fundamental",
    )
    store.register_definition(roce)

    # Initial Q1 filing known in May
    store.ingest(
        FeatureObservation(
            entity_id="TCS",
            feature_name="roce_pct",
            valid_at=date(2026, 3, 31),
            known_at=_ts(2026, 5, 10),
            value=Decimal("48.50"),
            source_digest=DIGEST_A,
            revision=1,
        )
    )
    # Restatement of the same period known in August
    store.ingest(
        FeatureObservation(
            entity_id="TCS",
            feature_name="roce_pct",
            valid_at=date(2026, 3, 31),
            known_at=_ts(2026, 8, 15),
            value=Decimal("47.20"),
            source_digest=DIGEST_B,
            revision=2,
        )
    )

    june_row = store.query_as_of("TCS", ["roce_pct"], _ts(2026, 6, 1))
    assert june_row.values["roce_pct"] == Decimal("48.50")
    assert june_row.source_digests["roce_pct"] == DIGEST_A

    sept_row = store.query_as_of("TCS", ["roce_pct"], _ts(2026, 9, 1))
    assert sept_row.values["roce_pct"] == Decimal("47.20")
    assert sept_row.source_digests["roce_pct"] == DIGEST_B
    assert sept_row.manifest_digest != june_row.manifest_digest


def test_no_lookahead_invariance_and_max_valid_at_filter() -> None:
    store = PointInTimeFeatureStore()
    store.register_definition(
        FeatureDefinition(
            name="pe_ratio",
            version=1,
            unit="multiple",
            description="Trailing price-to-earnings ratio",
            source_layer="L2_market",
        )
    )
    t1 = _ts(2026, 6, 1)
    store.ingest(
        FeatureObservation(
            entity_id="INFY",
            feature_name="pe_ratio",
            valid_at=date(2026, 5, 31),
            known_at=_ts(2026, 5, 31, 18),
            value=Decimal("24.10"),
            source_digest=DIGEST_A,
        )
    )
    future = FeatureObservation(
        entity_id="INFY",
        feature_name="pe_ratio",
        valid_at=date(2026, 6, 30),
        known_at=_ts(2026, 6, 30, 18),
        value=Decimal("99.99"),
        source_digest=DIGEST_C,
    )
    assert store.verify_no_lookahead("INFY", ["pe_ratio"], t1, future) is True

    store.ingest(future)
    still_june = store.query_as_of("INFY", ["pe_ratio"], t1)
    assert still_june.values["pe_ratio"] == Decimal("24.10")

    capped = store.query_as_of(
        "INFY", ["pe_ratio"], _ts(2026, 7, 1), max_valid_at=date(2026, 5, 31)
    )
    assert capped.values["pe_ratio"] == Decimal("24.10")


def test_missing_features_explicit_and_unregistered_rejected() -> None:
    store = PointInTimeFeatureStore()
    f1 = FeatureDefinition(
        name="debt_equity",
        version=1,
        unit="ratio",
        description="Debt to equity ratio",
        source_layer="L2_fundamental",
    )
    f2 = FeatureDefinition(
        name="promoter_pledge_pct",
        version=1,
        unit="pct",
        description="Promoter share pledge percentage",
        source_layer="L2_ownership",
    )
    store.register_definition(f1)
    store.register_definition(f2)
    store.ingest(
        FeatureObservation(
            entity_id="HDFCBANK",
            feature_name="debt_equity",
            valid_at=date(2026, 3, 31),
            known_at=_ts(2026, 5, 5),
            value=Decimal("0.00"),
            source_digest=DIGEST_A,
        )
    )

    row = store.query_as_of("HDFCBANK", ["debt_equity", "promoter_pledge_pct"], _ts(2026, 6, 1))
    assert row.values["debt_equity"] == Decimal("0.00")
    assert row.missing_features == ("promoter_pledge_pct",)
    assert "promoter_pledge_pct" not in row.values

    with pytest.raises(FeatureStoreError):
        store.ingest(
            FeatureObservation(
                entity_id="HDFCBANK",
                feature_name="unregistered_metric",
                valid_at=date(2026, 3, 31),
                known_at=_ts(2026, 5, 5),
                value=Decimal("1.0"),
                source_digest=DIGEST_A,
            )
        )

    with pytest.raises(FeatureStoreError):
        store.register_definition(f1.model_copy(update={"version": 2}))
