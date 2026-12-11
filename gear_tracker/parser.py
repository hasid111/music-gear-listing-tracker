"""HTMLParser-based extractor for synthetic offline gear listing snapshots."""

from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
import re
from typing import Dict, List, Optional, Tuple

from gear_tracker.models import Listing


class ParseError(ValueError):
    """Raised when synthetic listing HTML is malformed or incomplete."""


_USD_AMOUNT_RE = re.compile(r"^\+?\s*\$\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*(?:usd)?$", re.IGNORECASE)
_SHIPPING_AMOUNT_RE = re.compile(
    r"^\+?\s*\$\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)(?:\s+shipping)?$",
    re.IGNORECASE,
)


def _parse_usd_decimal(raw: str, *, field_name: str) -> Decimal:
    text = raw.strip()
    match = _USD_AMOUNT_RE.match(text)
    if not match:
        raise ParseError(f"Invalid USD {field_name}: {raw!r}")
    normalized = match.group(1).replace(",", "")
    try:
        value = Decimal(normalized).quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise ParseError(f"Invalid decimal for {field_name}: {raw!r}") from exc
    if value < Decimal("0.00"):
        raise ParseError(f"Negative {field_name} not allowed: {raw!r}")
    return value


def _parse_optional_shipping(raw: Optional[str]) -> Optional[Decimal]:
    if raw is None:
        return None
    text = raw.strip()
    if not text or text.lower() in {"unknown", "not specified", "n/a"}:
        return None
    if text.lower() in {"free", "free shipping", "$0", "$0.00"}:
        return Decimal("0.00")
    match = _SHIPPING_AMOUNT_RE.match(text)
    if not match:
        raise ParseError(f"Invalid USD shipping value: {raw!r}")
    normalized = match.group(1).replace(",", "")
    try:
        return Decimal(normalized).quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise ParseError(f"Invalid decimal for shipping: {raw!r}") from exc


def _class_tokens(attrs: Dict[str, Optional[str]]) -> set[str]:
    raw_class = attrs.get("class") or ""
    return {tok for tok in raw_class.split() if tok}


class _SyntheticListingHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.raw_listings: List[Dict[str, Optional[str]]] = []
        self._current: Optional[Dict[str, Optional[str]]] = None
        self._article_depth = 0
        self._capture_stack: List[Tuple[str, str]] = []  # (tag, field_name)
        self._buffers: Dict[str, List[str]] = {}

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attr_map = dict(attrs)
        classes = _class_tokens(attr_map)

        if tag == "article" and "listing" in classes:
            if self._current is not None:
                raise ParseError("Nested listing <article> elements are not supported")
            self._current = {
                "listing_id": (attr_map.get("data-listing-id") or "").strip(),
                "url": None,
                "title": None,
                "price": None,
                "shipping": None,
                "condition": None,
            }
            self._buffers = {}
            self._article_depth = 1
            return

        if self._current is None:
            return

        if tag == "article":
            self._article_depth += 1

        if tag == "a" and "listing-link" in classes:
            href = (attr_map.get("href") or "").strip()
            self._current["url"] = href
            self._start_capture(tag, "title")
        elif "listing-price" in classes:
            self._start_capture(tag, "price")
        elif "listing-shipping" in classes:
            self._start_capture(tag, "shipping")
        elif "listing-condition" in classes:
            self._start_capture(tag, "condition")

    def _start_capture(self, tag: str, field: str) -> None:
        self._capture_stack.append((tag, field))
        self._buffers.setdefault(field, [])

    def handle_data(self, data: str) -> None:
        if self._current is None or not self._capture_stack:
            return
        _, field = self._capture_stack[-1]
        self._buffers[field].append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._current is None:
            return

        if self._capture_stack and self._capture_stack[-1][0] == tag:
            _, field = self._capture_stack.pop()
            self._current[field] = "".join(self._buffers.get(field, [])).strip()

        if tag == "article":
            self._article_depth -= 1
            if self._article_depth == 0:
                self.raw_listings.append(self._current)
                self._current = None
                self._buffers = {}
                self._capture_stack.clear()

    def validate_closed(self) -> None:
        if self._current is not None:
            raise ParseError("Unclosed <article class='listing'> element")


def parse_listings_html(html_text: str, *, source: str) -> List[Listing]:
    """Parse synthetic offline HTML into validated Listing records."""
    clean_source = source.strip()
    if not clean_source:
        raise ParseError("source must be non-empty")

    parser = _SyntheticListingHTMLParser()
    parser.feed(html_text)
    parser.close()
    parser.validate_closed()

    if not parser.raw_listings:
        raise ParseError("No synthetic <article class='listing'> entries found in HTML")

    listings: List[Listing] = []
    seen_ids: set[str] = set()

    for idx, item in enumerate(parser.raw_listings, start=1):
        listing_id = (item.get("listing_id") or "").strip()
        if not listing_id:
            raise ParseError(f"Listing #{idx} is missing data-listing-id")
        if listing_id in seen_ids:
            raise ParseError(f"Duplicate listing_id {listing_id!r} in snapshot")
        seen_ids.add(listing_id)

        title = " ".join((item.get("title") or "").split())
        if not title:
            raise ParseError(f"Listing {listing_id!r} is missing a title")

        url = (item.get("url") or "").strip()
        if not url:
            raise ParseError(f"Listing {listing_id!r} is missing a link URL")

        raw_price = item.get("price")
        if raw_price is None or not raw_price.strip():
            raise ParseError(f"Listing {listing_id!r} is missing an asking price")
        asking_price_usd = _parse_usd_decimal(raw_price, field_name="asking price")

        shipping_usd = _parse_optional_shipping(item.get("shipping"))

        condition = " ".join((item.get("condition") or "").split()) or "Unknown"

        listings.append(
            Listing(
                source=clean_source,
                listing_id=listing_id,
                title=title,
                asking_price_usd=asking_price_usd,
                shipping_usd=shipping_usd,
                condition=condition,
                url=url,
            )
        )

    return listings
