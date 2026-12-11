"""Unit tests for synthetic offline HTML listing parser."""

from decimal import Decimal
import unittest

from gear_tracker.parser import ParseError, parse_listings_html


SAMPLE_HTML = """<!DOCTYPE html>
<html lang="en">
<head><title>Synthetic Gear Listings Fixture</title></head>
<body>
  <section data-fixture="synthetic-offline">
    <article class="listing" data-listing-id="SYN-101">
      <h2 class="listing-title">
        <a class="listing-link" href="https://example.test/listings/SYN-101">BOSS ODB-3 Bass OverDrive Pedal</a>
      </h2>
      <span class="listing-price">$95.00</span>
      <span class="listing-shipping">+$10.50 shipping</span>
      <span class="listing-condition">Used - Good</span>
    </article>
    <article class="listing" data-listing-id="SYN-103">
      <h2 class="listing-title">
        <a class="listing-link" href="https://example.test/listings/SYN-103">Darkglass Microtubes B3K V2</a>
      </h2>
      <span class="listing-price">$185</span>
      <span class="listing-condition">Used - Very Good</span>
    </article>
    <article class="listing" data-listing-id="SYN-105">
      <h2 class="listing-title">
        <a class="listing-link" href="https://example.test/listings/SYN-105">MXR M-80 Bass D.I.+</a>
      </h2>
      <span class="listing-price">$125.00</span>
      <span class="listing-shipping">Free shipping</span>
      <span class="listing-condition">Used - Mint</span>
    </article>
  </section>
</body>
</html>
"""


class TestHtmlListingParser(unittest.TestCase):
    def test_parses_valid_synthetic_listings(self) -> None:
        listings = parse_listings_html(SAMPLE_HTML, source="synthetic_board")
        self.assertEqual(len(listings), 3)

        first = listings[0]
        self.assertEqual(first.source, "synthetic_board")
        self.assertEqual(first.listing_id, "SYN-101")
        self.assertEqual(first.title, "BOSS ODB-3 Bass OverDrive Pedal")
        self.assertEqual(first.asking_price_usd, Decimal("95.00"))
        self.assertEqual(first.shipping_usd, Decimal("10.50"))
        self.assertEqual(first.condition, "Used - Good")
        self.assertEqual(first.url, "https://example.test/listings/SYN-101")

        second = listings[1]
        self.assertEqual(second.listing_id, "SYN-103")
        self.assertEqual(second.asking_price_usd, Decimal("185.00"))
        self.assertIsNone(second.shipping_usd)

        third = listings[2]
        self.assertEqual(third.listing_id, "SYN-105")
        self.assertEqual(third.shipping_usd, Decimal("0.00"))

    def test_rejects_missing_id(self) -> None:
        html = """
        <article class="listing">
          <a class="listing-link" href="https://example.test/listings/bad">BOSS ODB-3</a>
          <span class="listing-price">$90.00</span>
          <span class="listing-condition">Used</span>
        </article>
        """
        with self.assertRaises(ParseError):
            parse_listings_html(html, source="synthetic_board")

    def test_rejects_unparseable_price(self) -> None:
        html = """
        <article class="listing" data-listing-id="SYN-999">
          <a class="listing-link" href="https://example.test/listings/SYN-999">BOSS ODB-3</a>
          <span class="listing-price">Call for price</span>
          <span class="listing-condition">Used</span>
        </article>
        """
        with self.assertRaises(ParseError):
            parse_listings_html(html, source="synthetic_board")

    def test_rejects_missing_link(self) -> None:
        html = """
        <article class="listing" data-listing-id="SYN-998">
          <h2 class="listing-title">BOSS ODB-3</h2>
          <span class="listing-price">$80.00</span>
          <span class="listing-condition">Used</span>
        </article>
        """
        with self.assertRaises(ParseError):
            parse_listings_html(html, source="synthetic_board")

    def test_rejects_duplicate_listing_id_in_single_snapshot(self) -> None:
        html = """
        <article class="listing" data-listing-id="SYN-101">
          <a class="listing-link" href="https://example.test/listings/SYN-101">BOSS ODB-3</a>
          <span class="listing-price">$80.00</span>
          <span class="listing-condition">Used</span>
        </article>
        <article class="listing" data-listing-id="SYN-101">
          <a class="listing-link" href="https://example.test/listings/SYN-101">BOSS ODB-3</a>
          <span class="listing-price">$75.00</span>
          <span class="listing-condition">Used</span>
        </article>
        """
        with self.assertRaises(ParseError):
            parse_listings_html(html, source="synthetic_board")

    def test_rejects_document_with_no_listings(self) -> None:
        with self.assertRaises(ParseError):
            parse_listings_html("<html><body><p>Empty</p></body></html>", source="synthetic_board")


if __name__ == "__main__":
    unittest.main()
