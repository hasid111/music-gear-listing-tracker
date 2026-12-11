"""SQLite storage for observed offline gear listings and asking-price changes."""

from dataclasses import dataclass
from decimal import Decimal
import sqlite3
from typing import Any, Dict, List, Optional

from gear_tracker.matcher import match_listing
from gear_tracker.parser import parse_listings_html


@dataclass(frozen=True)
class IngestSummary:
    inserted: int
    changed: int
    unchanged: int


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS listings (
    source TEXT NOT NULL,
    listing_id TEXT NOT NULL,
    title TEXT NOT NULL,
    asking_price_usd TEXT NOT NULL,
    shipping_usd TEXT,
    condition TEXT NOT NULL,
    url TEXT NOT NULL,
    match_status TEXT NOT NULL,
    canonical_id TEXT,
    match_reason TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_changed_at TEXT NOT NULL,
    PRIMARY KEY (source, listing_id)
);

CREATE TABLE IF NOT EXISTS listing_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    listing_id TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    event_type TEXT NOT NULL,
    previous_asking_price_usd TEXT,
    asking_price_usd TEXT NOT NULL,
    shipping_usd TEXT,
    title TEXT NOT NULL,
    condition TEXT NOT NULL,
    FOREIGN KEY (source, listing_id) REFERENCES listings (source, listing_id)
);
"""


def _dec_to_str(value: Optional[Decimal]) -> Optional[str]:
    if value is None:
        return None
    return f"{value.quantize(Decimal('0.01')):.2f}"


def _str_to_dec(value: Optional[str]) -> Optional[Decimal]:
    if value is None:
        return None
    return Decimal(value)


class ListingStore:
    """SQLite-backed tracker keyed strictly by (source, listing_id)."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self._conn = sqlite3.connect(db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(_SCHEMA_SQL)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "ListingStore":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def ingest_html(self, html_text: str, *, source: str, observed_at: str) -> IngestSummary:
        """Parse and atomically ingest a synthetic HTML snapshot.

        Raises ParseError without mutating the database if any listing is malformed.
        Unchanged reruns are strictly idempotent.
        """
        listings = parse_listings_html(html_text, source=source)
        matched_items = [(item, match_listing(item.title, condition=item.condition)) for item in listings]

        inserted = 0
        changed = 0
        unchanged = 0

        with self._conn:
            for item, match in matched_items:
                price_str = _dec_to_str(item.asking_price_usd)
                assert price_str is not None
                shipping_str = _dec_to_str(item.shipping_usd)

                existing = self._conn.execute(
                    """
                    SELECT title, asking_price_usd, shipping_usd, condition, url,
                           match_status, canonical_id, match_reason
                    FROM listings
                    WHERE source = ? AND listing_id = ?
                    """,
                    (item.source, item.listing_id),
                ).fetchone()

                if existing is None:
                    self._conn.execute(
                        """
                        INSERT INTO listings (
                            source, listing_id, title, asking_price_usd, shipping_usd,
                            condition, url, match_status, canonical_id, match_reason,
                            first_seen_at, last_changed_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            item.source,
                            item.listing_id,
                            item.title,
                            price_str,
                            shipping_str,
                            item.condition,
                            item.url,
                            match.status,
                            match.canonical_id,
                            match.reason,
                            observed_at,
                            observed_at,
                        ),
                    )
                    self._conn.execute(
                        """
                        INSERT INTO listing_observations (
                            source, listing_id, observed_at, event_type,
                            previous_asking_price_usd, asking_price_usd, shipping_usd,
                            title, condition
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            item.source,
                            item.listing_id,
                            observed_at,
                            "initial",
                            None,
                            price_str,
                            shipping_str,
                            item.title,
                            item.condition,
                        ),
                    )
                    inserted += 1
                    continue

                is_same = (
                    existing["title"] == item.title
                    and existing["asking_price_usd"] == price_str
                    and existing["shipping_usd"] == shipping_str
                    and existing["condition"] == item.condition
                    and existing["url"] == item.url
                    and existing["match_status"] == match.status
                    and existing["canonical_id"] == match.canonical_id
                    and existing["match_reason"] == match.reason
                )
                if is_same:
                    unchanged += 1
                    continue

                event_type = (
                    "price_change"
                    if existing["asking_price_usd"] != price_str
                    else "details_change"
                )
                self._conn.execute(
                    """
                    UPDATE listings
                    SET title = ?, asking_price_usd = ?, shipping_usd = ?,
                        condition = ?, url = ?, match_status = ?, canonical_id = ?,
                        match_reason = ?, last_changed_at = ?
                    WHERE source = ? AND listing_id = ?
                    """,
                    (
                        item.title,
                        price_str,
                        shipping_str,
                        item.condition,
                        item.url,
                        match.status,
                        match.canonical_id,
                        match.reason,
                        observed_at,
                        item.source,
                        item.listing_id,
                    ),
                )
                self._conn.execute(
                    """
                    INSERT INTO listing_observations (
                        source, listing_id, observed_at, event_type,
                        previous_asking_price_usd, asking_price_usd, shipping_usd,
                        title, condition
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.source,
                        item.listing_id,
                        observed_at,
                        event_type,
                        existing["asking_price_usd"],
                        price_str,
                        shipping_str,
                        item.title,
                        item.condition,
                    ),
                )
                changed += 1

        return IngestSummary(inserted=inserted, changed=changed, unchanged=unchanged)

    def observation_count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) AS cnt FROM listing_observations").fetchone()
        return int(row["cnt"])

    def logical_state(self) -> tuple[str, ...]:
        """Return a deterministic snapshot of the entire logical SQLite database state."""
        return tuple(self._conn.iterdump())

    def list_current_listings(self) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT source, listing_id, title, asking_price_usd, shipping_usd,
                   condition, url, match_status, canonical_id, match_reason,
                   first_seen_at, last_changed_at
            FROM listings
            ORDER BY source, listing_id
            """
        ).fetchall()
        return [
            {
                "source": row["source"],
                "listing_id": row["listing_id"],
                "title": row["title"],
                "asking_price_usd": Decimal(row["asking_price_usd"]),
                "shipping_usd": _str_to_dec(row["shipping_usd"]),
                "condition": row["condition"],
                "url": row["url"],
                "match_status": row["match_status"],
                "canonical_id": row["canonical_id"],
                "match_reason": row["match_reason"],
                "first_seen_at": row["first_seen_at"],
                "last_changed_at": row["last_changed_at"],
            }
            for row in rows
        ]

    def list_price_changes(self) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT o.source, o.listing_id, o.observed_at,
                   o.previous_asking_price_usd, o.asking_price_usd, o.shipping_usd,
                   l.title, l.canonical_id, l.match_status, l.url
            FROM listing_observations o
            JOIN listings l
              ON l.source = o.source AND l.listing_id = o.listing_id
            WHERE o.event_type = 'price_change'
            ORDER BY o.id
            """
        ).fetchall()
        changes: List[Dict[str, Any]] = []
        for row in rows:
            prev_price = Decimal(row["previous_asking_price_usd"])
            curr_price = Decimal(row["asking_price_usd"])
            changes.append(
                {
                    "source": row["source"],
                    "listing_id": row["listing_id"],
                    "observed_at": row["observed_at"],
                    "previous_price_usd": prev_price,
                    "current_price_usd": curr_price,
                    "delta_usd": curr_price - prev_price,
                    "shipping_usd": _str_to_dec(row["shipping_usd"]),
                    "title": row["title"],
                    "canonical_id": row["canonical_id"],
                    "match_status": row["match_status"],
                    "url": row["url"],
                }
            )
        return changes
