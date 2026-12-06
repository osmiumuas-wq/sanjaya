"""Static, HTML-escaped Owner's Board cockpit renderer (zero JS, non-advisory)."""

from __future__ import annotations

import html
from datetime import UTC
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict

from sanjaya.alerts.operator_queue import OperatorBoardView
from sanjaya.decision.autonomy_ladder import AutonomyLevel
from sanjaya.doctor import DoctorReport
from sanjaya.odds.odds_card import OddsCard
from sanjaya.standing.standing_book import StandingBookSnapshot
from sanjaya.value.value_card import ValueCard

Clock = Annotated[AwareDatetime, AfterValidator(lambda stamp: stamp.astimezone(UTC))]


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


class OwnerBoardSnapshot(BaseModel):
    """Typed system snapshot rendered into the static Owner's Board cockpit."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    as_of: Clock
    autonomy_level: AutonomyLevel
    doctor_report: DoctorReport
    value_cards: tuple[ValueCard, ...] = ()
    odds_cards: tuple[OddsCard, ...] = ()
    standing_book: StandingBookSnapshot | None = None
    operator_alerts: OperatorBoardView | None = None
    panic_stage: Literal[0, 1, 2, 3] = 0
    is_investment_advice: Literal[False] = False


def render_owner_board_html(snapshot: OwnerBoardSnapshot) -> str:
    """Render an escaped static HTML5 dashboard summarising SANJAYA governance state."""
    snapshot = OwnerBoardSnapshot.model_validate(snapshot)

    style = (
        "body{font-family:system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;"
        "color:#111;background:#fafafa}"
        "h1,h2{margin:1.2rem 0 .5rem}"
        "table{border-collapse:collapse;width:100%;margin-bottom:1rem;background:#fff}"
        "th,td{border:1px solid #d0d7de;padding:.4rem .6rem;text-align:left;font-size:.92rem}"
        "th{background:#f1f3f5}"
        ".banner{background:#eef4ff;border:1px solid #b6d0ff;padding:.6rem .9rem;"
        "margin-bottom:1rem}"
    )

    doctor_rows = "".join(
        f"<tr><td>{_esc(c.id)}</td><td>{_esc(c.status)}</td><td>{_esc(c.detail)}</td></tr>"
        for c in snapshot.doctor_report.checks
    )

    value_rows = "".join(
        f"<tr><td>{_esc(vc.symbol)}</td><td>{_esc(vc.status)}</td>"
        f"<td>{_esc(vc.intrinsic_value_low_per_share_inr)} / "
        f"{_esc(vc.intrinsic_value_mid_per_share_inr)} / "
        f"{_esc(vc.intrinsic_value_high_per_share_inr)}</td>"
        f"<td>{_esc(vc.buy_below_price_inr)}</td>"
        f"<td>{_esc(vc.current_price_inr)}</td>"
        f"<td>{_esc(vc.price_at_or_below_buy_below)}</td></tr>"
        for vc in snapshot.value_cards
    )

    odds_rows = "".join(
        f"<tr><td>{_esc(oc.symbol)}</td><td>{_esc(oc.division)}</td>"
        f"<td>{_esc(oc.verdict)}</td><td>{_esc(oc.combined_expected_cagr)}</td>"
        f"<td>{_esc(oc.eligible_for_risk_kernel)}</td><td>{_esc(oc.paper_only)}</td></tr>"
        for oc in snapshot.odds_cards
    )

    if snapshot.standing_book is None:
        standing_html = "<p>Standing-order book: none attached.</p>"
    else:
        sb = snapshot.standing_book
        sb_rows = "".join(
            f"<tr><td>{_esc(e.symbol)}</td><td>{_esc(e.value_inr)}</td>"
            f"<td>{_esc(e.buy_below_price_inr)}</td><td>{_esc(e.active)}</td>"
            f"<td>{_esc(e.frozen_awaiting_review)}</td></tr>"
            for e in sb.entries
        )
        standing_html = (
            f"<p>Mode: <strong>{_esc(sb.mode)}</strong> &middot; "
            f"Killed: <strong>{_esc(sb.killed)}</strong> &middot; "
            f"Max order cap INR: <strong>{_esc(sb.max_standing_value_inr)}</strong></p>"
            "<table><thead><tr><th>Symbol</th><th>Value INR</th><th>Buy Below INR</th>"
            "<th>Active</th><th>Frozen</th></tr></thead>"
            f"<tbody>{sb_rows or '<tr><td colspan="5">No entries</td></tr>'}</tbody></table>"
        )

    if snapshot.operator_alerts is None:
        alerts_html = "<p>Operator alert queue: none attached.</p>"
    else:
        oa = snapshot.operator_alerts
        alert_rows = "".join(
            f"<tr><td>{_esc(item.item_id)}</td><td>{_esc(item.severity)}</td>"
            f"<td>{_esc(item.affected_scope)}</td>"
            f"<td>{_esc(item.required_human_action)}</td>"
            f"<td>{_esc(item.acknowledgement_state)}</td></tr>"
            for item in oa.individual_items
        )
        alerts_html = (
            f"<p>Critical items: <strong>{_esc(len(oa.critical_item_ids))}</strong> &middot; "
            f"Missed critical: <strong>{_esc(oa.missed_critical_incidents)}</strong> &middot; "
            f"Grouped info batches: <strong>{_esc(len(oa.grouped_info_alerts))}</strong></p>"
            "<table><thead><tr><th>ID</th><th>Severity</th><th>Scope</th>"
            "<th>Action</th><th>Ack State</th></tr></thead>"
            f"<tbody>{alert_rows or '<tr><td colspan="5">No individual alerts</td></tr>'}"
            "</tbody></table>"
        )

    return (
        '<!doctype html>\n<html lang="en">\n<head><meta charset="utf-8">'
        "<title>SANJAYA Owner's Board</title>"
        f"<style>{style}</style></head><body>"
        "<h1>SANJAYA Owner's Board</h1>"
        '<div class="banner">Personal research &amp; execution-governance cockpit; '
        "not investment advice (is_investment_advice=false).</div>"
        f"<p>Autonomy Level: <strong>{_esc(snapshot.autonomy_level)}</strong> &middot; "
        f"Panic Stage: <strong>{_esc(snapshot.panic_stage)}</strong> &middot; "
        f"Doctor Status: <strong>{_esc(snapshot.doctor_report.status)}</strong> &middot; "
        f"As Of (UTC): <strong>{_esc(snapshot.as_of.isoformat())}</strong></p>"
        "<h2>Doctor Health Checks</h2>"
        "<table><thead><tr><th>Check</th><th>Status</th><th>Detail</th></tr></thead>"
        f"<tbody>{doctor_rows}</tbody></table>"
        "<h2>Value Cards (E12)</h2>"
        "<table><thead><tr><th>Symbol</th><th>Status</th>"
        "<th>Intrinsic Low / Mid / High</th><th>Buy Below INR</th>"
        "<th>Current Price INR</th><th>At or Below</th></tr></thead>"
        f"<tbody>{value_rows or '<tr><td colspan="6">No value cards</td></tr>'}</tbody></table>"
        "<h2>Odds Cards (E11)</h2>"
        "<table><thead><tr><th>Symbol</th><th>Division</th><th>Verdict</th>"
        "<th>Expected CAGR</th><th>Kernel Eligible</th><th>Paper Only</th></tr></thead>"
        f"<tbody>{odds_rows or '<tr><td colspan="6">No odds cards</td></tr>'}</tbody></table>"
        "<h2>Standing-Order Book</h2>"
        f"{standing_html}"
        "<h2>Operator Alert Queue</h2>"
        f"{alerts_html}"
        "</body></html>"
    )


def write_owner_board_html(snapshot: OwnerBoardSnapshot, path: Path) -> None:
    """Write the static escaped Owner's Board HTML cockpit to ``path``."""
    path.write_text(render_owner_board_html(snapshot), encoding="utf-8")
