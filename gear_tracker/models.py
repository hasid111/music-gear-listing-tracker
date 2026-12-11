"""Data models for offline music gear listing tracking."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional


@dataclass(frozen=True)
class Listing:
    """A parsed listing from a single offline snapshot."""

    source: str
    listing_id: str
    title: str
    asking_price_usd: Decimal
    shipping_usd: Optional[Decimal]
    condition: str
    url: str


@dataclass(frozen=True)
class MatchResult:
    """Explainable outcome from the allowlisted bass pedal matcher."""

    status: str  # "matched" | "unmatched" | "ambiguous"
    canonical_id: Optional[str]
    reason: str
