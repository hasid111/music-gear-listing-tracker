"""Unit tests for SQLite listing storage, change tracking, idempotency, and atomicity."""

from decimal import Decimal
import unittest

from gear_tracker.parser import ParseError
from gear_tracker.store import ListingStore


SNAPSHOT_1 = """<!DOCTYPE html>
<html><body>
  <article class="listing" data-listing-id="SYN-101">
    <a class="listing-link" href="https://example.test/listings/SYN-101">BOSS ODB-3 Bass OverDrive</a>
    <span class="listing-price">$95.00</span>
    <span class="listing-shipping">+$10.00 shipping</span>
    <span class="listing-condition">Used - Good</span>
  </article>
  <article class="listing" data-listing-id="SYN-110">
    <a class="listing-link" href="https://example.test/listings/SYN-110">BOSS ODB-3 Bass OverDrive</a>
    <span class="listing-price">$90.00</span>
    <span class="listing-condition">Used - Very Good</span>
  </article>
</body></html>
"""

SNAPSHOT_2 = """<!DOCTYPE html>
<html><body>
  <article class="listing" data-listing-id="SYN-101">
    <a class="listing-link" href="https://example.test/listings/SYN-101">BOSS ODB-3 Bass OverDrive</a>
    <span class="listing-price">$82.50</span>
    <span class="listing-shipping">+$10.00 shipping</span>
    <span class="listing-condition">Used - Good</span>
  </article>
  <article class="listing" data-listing-id="SYN-110">
    <a class="listing-link" href="https://example.test/listings/SYN-110">BOSS ODB-3 Bass OverDrive</a>
    <span class="listing-price">$90.00</span>
    <span class="listing-condition">Used - Very Good</span>
  </article>
</body></html>
"""

MALFORMED_SNAPSHOT = """<!DOCTYPE html>
<html><body>
  <article class="listing" data-listing-id="SYN-101">
    <a class="listing-link" href="https://example.test/listings/SYN-101">BOSS ODB-3 Bass OverDrive</a>
    <span class="listing-price">$70.00</span>
    <span class="listing-condition">Used - Good</span>
  </article>
  <article class="listing" data-listing-id="SYN-BAD">
    <a class="listing-link" href="https://example.test/listings/SYN-BAD">Broken Price Entry</a>
    <span class="listing-price">NOT_A_PRICE</span>
  </article>
</body></html>
"""


class TestListingStore(unittest.TestCase):
    def setUp(self) -> None:
        self.store = ListingStore(":memory:")

    def tearDown(self) -> None:
        self.store.close()

    def test_tracks_distinct_listing_ids_separately_and_records_price_drop(self) -> None:
        s1 = self.store.ingest_html(SNAPSHOT_1, source="synthetic_board", observed_at="2026-12-01T12:00:00Z")
        self.assertEqual(s1.inserted, 2)
        self.assertEqual(s1.changed, 0)
        self.assertEqual(s1.unchanged, 0)

        listings = self.store.list_current_listings()
        self.assertEqual(len(listings), 2)
        self.assertEqual([row["listing_id"] for row in listings], ["SYN-101", "SYN-110"])
        # Both match boss_odb3, yet distinct listing IDs are never merged.
        self.assertEqual(listings[0]["canonical_id"], "boss_odb3")
        self.assertEqual(listings[1]["canonical_id"], "boss_odb3")
        self.assertIsNone(listings[1]["shipping_usd"])

        s2 = self.store.ingest_html(SNAPSHOT_2, source="synthetic_board", observed_at="2026-12-05T12:00:00Z")
        self.assertEqual(s2.inserted, 0)
        self.assertEqual(s2.changed, 1)
        self.assertEqual(s2.unchanged, 1)

        drops = self.store.list_price_changes()
        self.assertEqual(len(drops), 1)
        drop = drops[0]
        self.assertEqual(drop["listing_id"], "SYN-101")
        self.assertEqual(drop["previous_price_usd"], Decimal("95.00"))
        self.assertEqual(drop["current_price_usd"], Decimal("82.50"))
        self.assertEqual(drop["delta_usd"], Decimal("-12.50"))

    def test_unchanged_rerun_is_idempotent(self) -> None:
        self.store.ingest_html(SNAPSHOT_1, source="synthetic_board", observed_at="2026-12-01T12:00:00Z")
        before_listings = self.store.list_current_listings()
        before_obs_count = self.store.observation_count()

        rerun = self.store.ingest_html(SNAPSHOT_1, source="synthetic_board", observed_at="2026-12-02T12:00:00Z")
        self.assertEqual(rerun.inserted, 0)
        self.assertEqual(rerun.changed, 0)
        self.assertEqual(rerun.unchanged, 2)
        self.assertEqual(self.store.observation_count(), before_obs_count)
        self.assertEqual(self.store.list_current_listings(), before_listings)

    def test_malformed_snapshot_leaves_database_unchanged(self) -> None:
        self.store.ingest_html(SNAPSHOT_1, source="synthetic_board", observed_at="2026-12-01T12:00:00Z")
        before_listings = self.store.list_current_listings()
        before_obs_count = self.store.observation_count()

        with self.assertRaises(ParseError):
            self.store.ingest_html(
                MALFORMED_SNAPSHOT,
                source="synthetic_board",
                observed_at="2026-12-03T12:00:00Z",
            )

        self.assertEqual(self.store.list_current_listings(), before_listings)
        self.assertEqual(self.store.observation_count(), before_obs_count)


if __name__ == "__main__":
    unittest.main()
