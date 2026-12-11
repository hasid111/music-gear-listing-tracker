"""Deterministic offline demo runner for gear_tracker."""

from decimal import Decimal
from pathlib import Path
from typing import List, Optional

from gear_tracker.store import ListingStore

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
DEMO_SOURCE = "synthetic_offline_fixture"


def _fmt_shipping(shipping_usd: Optional[Decimal]) -> str:
    if shipping_usd is None:
        return "unknown"
    if shipping_usd == Decimal("0.00"):
        return "$0.00 (free)"
    return f"${shipping_usd:.2f}"


def _fmt_delta(delta_usd: Decimal) -> str:
    sign = "+" if delta_usd > Decimal("0.00") else "-"
    return f"{sign}${abs(delta_usd):.2f}"


def run_demo(*, db_path: str = ":memory:") -> str:
    """Ingest two deterministic synthetic HTML snapshots and render a summary report."""
    snap1_html = (FIXTURES_DIR / "snapshot_1.html").read_text(encoding="utf-8")
    snap2_html = (FIXTURES_DIR / "snapshot_2.html").read_text(encoding="utf-8")

    lines: List[str] = []
    with ListingStore(db_path) as store:
        s1 = store.ingest_html(snap1_html, source=DEMO_SOURCE, observed_at="2026-12-01T12:00:00Z")
        s2 = store.ingest_html(snap2_html, source=DEMO_SOURCE, observed_at="2026-12-05T12:00:00Z")
        s2_rerun = store.ingest_html(snap2_html, source=DEMO_SOURCE, observed_at="2026-12-06T12:00:00Z")

        lines.append("=== Offline Synthetic Gear Listing Tracker Demo ===")
        lines.append("Note: Prices below are observed listing asking prices (not sale prices).")
        lines.append(
            f"Snapshot 1 (2026-12-01T12:00:00Z): {s1.inserted} inserted, {s1.changed} changed, {s1.unchanged} unchanged"
        )
        lines.append(
            f"Snapshot 2 (2026-12-05T12:00:00Z): {s2.inserted} inserted, {s2.changed} changed, {s2.unchanged} unchanged"
        )
        lines.append(
            f"Snapshot 2 rerun (idempotency check): {s2_rerun.inserted} inserted, "
            f"{s2_rerun.changed} changed, {s2_rerun.unchanged} unchanged "
            f"(total observations: {store.observation_count()})"
        )

        lines.append("")
        lines.append("--- Observed Asking-Price Drops ---")
        changes = store.list_price_changes()
        for ch in changes:
            lines.append(
                f"  [{ch['listing_id']}] {ch['canonical_id'] or ch['match_status']} | "
                f"${ch['previous_price_usd']:.2f} -> ${ch['current_price_usd']:.2f} "
                f"({_fmt_delta(ch['delta_usd'])}) | "
                f"shipping: {_fmt_shipping(ch['shipping_usd'])} | {ch['title']} | {ch['url']}"
            )

        listings = store.list_current_listings()
        matched = [row for row in listings if row["match_status"] == "matched"]
        non_matched = [row for row in listings if row["match_status"] != "matched"]

        lines.append("")
        lines.append("--- Matched Allowlisted Bass Pedals (Distinct Listing IDs Preserved) ---")
        for row in matched:
            lines.append(
                f"  [{row['listing_id']}] {row['canonical_id']} | "
                f"asking: ${row['asking_price_usd']:.2f} | "
                f"shipping: {_fmt_shipping(row['shipping_usd'])} | "
                f"condition: {row['condition']} | {row['title']} | {row['url']}"
            )

        lines.append("")
        lines.append("--- Close-Model Separation, Ambiguous & Unmatched Examples ---")
        for row in non_matched:
            lines.append(
                f"  [{row['listing_id']}] {row['match_status'].upper()} | "
                f"asking: ${row['asking_price_usd']:.2f} | "
                f"shipping: {_fmt_shipping(row['shipping_usd'])} | "
                f"{row['title']} -> {row['match_reason']}"
            )

    return "\n".join(lines)
