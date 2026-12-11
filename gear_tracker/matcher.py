"""Small, explainable allowlisted matcher for used bass pedals."""

from dataclasses import dataclass
import re
from typing import List, Pattern, Tuple

from gear_tracker.models import MatchResult


@dataclass(frozen=True)
class AllowlistRule:
    canonical_id: str
    label: str
    pattern: Pattern[str]


_EXCLUSION_PATTERNS: Tuple[Tuple[Pattern[str], str], ...] = (
    (
        re.compile(r"\b(?:wtb|wanted|iso|looking\s+for|in\s+search\s+of)\b", re.IGNORECASE),
        "excluded: wanted/WTB listing",
    ),
    (
        re.compile(
            r"\b(?:box\s+only|empty\s+box|no\s+pedal|manual\s+only|power\s+supply\s+only|adapter\s+only)\b",
            re.IGNORECASE,
        ),
        "excluded: box/manual/accessory only (not a pedal)",
    ),
    (
        re.compile(
            r"\b(?:for\s+parts|parts\s+only|not\s+working|non[-\s]?working|broken|for\s+repair)\b",
            re.IGNORECASE,
        ),
        "excluded: for parts or non-working",
    ),
    (
        re.compile(r"\b(?:clone|diy\s+kit|pcb\s+only|knockoff)\b", re.IGNORECASE),
        "excluded: clone/kit rather than original pedal",
    ),
)

_NEGATION_BEFORE_RE = re.compile(
    r"(?:^|[,;(\-/]\s*|\s)(?:not(?:\s+a|\s+an)?|no|without|unlike|instead\s+of|except|excluding)\s+(?:a\s+|an\s+|the\s+)?$",
    re.IGNORECASE,
)

ALLOWLIST_RULES: Tuple[AllowlistRule, ...] = (
    AllowlistRule(
        canonical_id="boss_odb3",
        label="BOSS ODB-3 Bass OverDrive",
        pattern=re.compile(r"\bboss\b[^,;/()]{0,20}\bodb[-\s]?3\b", re.IGNORECASE),
    ),
    AllowlistRule(
        canonical_id="darkglass_b3k_v2",
        label="Darkglass Microtubes B3K V2",
        pattern=re.compile(
            r"\bdarkglass\b[^,;/()]{0,25}\bb3k\b\s*(?:v\.?\s*2|ver(?:sion)?\.?\s*2)\b",
            re.IGNORECASE,
        ),
    ),
    AllowlistRule(
        canonical_id="mxr_m80",
        label="MXR M80 Bass D.I.+",
        pattern=re.compile(r"\bmxr\b[^,;/()]{0,15}\bm[\s.\-]?80\b", re.IGNORECASE),
    ),
)

_UNVERSIONED_B3K_RE = re.compile(r"\bdarkglass\b[^,;/()]{0,25}\bb3k\b", re.IGNORECASE)
_ANY_B3K_VERSION_RE = re.compile(
    r"\bb3k\b\s*(?:v\.?\s*\d+|ver(?:sion)?\.?\s*\d+)\b",
    re.IGNORECASE,
)


def _is_negated(text: str, match_start: int) -> bool:
    prefix = text[max(0, match_start - 32) : match_start]
    return bool(_NEGATION_BEFORE_RE.search(prefix))


def match_listing(title: str, *, condition: str = "") -> MatchResult:
    """Classify a listing title/condition against the small used bass pedal allowlist."""
    combined_for_parts = f"{title} {condition}".strip()

    for pattern, reason in _EXCLUSION_PATTERNS:
        target = combined_for_parts if "parts" in reason else title
        if pattern.search(target):
            return MatchResult(status="unmatched", canonical_id=None, reason=reason)

    matched_rules: List[AllowlistRule] = []
    saw_negated_candidate = False

    for rule in ALLOWLIST_RULES:
        for match in rule.pattern.finditer(title):
            if _is_negated(title, match.start()):
                saw_negated_candidate = True
                continue
            matched_rules.append(rule)
            break

    if len(matched_rules) > 1:
        ids = ", ".join(r.canonical_id for r in matched_rules)
        return MatchResult(
            status="ambiguous",
            canonical_id=None,
            reason=f"ambiguous: multiple allowlisted models matched ({ids})",
        )

    if len(matched_rules) == 1:
        rule = matched_rules[0]
        return MatchResult(
            status="matched",
            canonical_id=rule.canonical_id,
            reason=f"matched allowlist rule {rule.canonical_id} ({rule.label})",
        )

    b3k_match = _UNVERSIONED_B3K_RE.search(title)
    if b3k_match and not _is_negated(title, b3k_match.start()):
        if not _ANY_B3K_VERSION_RE.search(title):
            return MatchResult(
                status="ambiguous",
                canonical_id=None,
                reason="ambiguous: Darkglass B3K missing explicit V2 revision",
            )
        return MatchResult(
            status="unmatched",
            canonical_id=None,
            reason="unmatched: Darkglass B3K revision is not allowlisted V2",
        )

    if saw_negated_candidate:
        return MatchResult(
            status="unmatched",
            canonical_id=None,
            reason="excluded: negated brand or model reference",
        )

    return MatchResult(
        status="unmatched",
        canonical_id=None,
        reason="unmatched: no allowlisted used bass pedal matched",
    )
