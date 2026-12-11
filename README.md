# Music Gear Listing Tracker

A Python standard-library prototype that parses synthetic HTML gear listings, classifies used bass pedals with a small explainable allowlist, and tracks observed **asking-price** changes in SQLite. Zero third-party runtime dependencies; no live marketplace requests, authenticated API calls, background scheduling, or remote writes.

## One-Command HTTP Demo

Requires Python 3 (standard library only).

```bash
python3 -m gear_tracker http-demo
```

This starts an in-process ephemeral `127.0.0.1:0` HTTP server, serves synthetic HTML fixtures at `/synthetic/listings` across four real `GET` requests (baseline, updated snapshot, idempotent reread, and injected HTTP `503`), verifies SQLite state preservation in `:memory:`, and closes all sockets on exit.

![Real terminal output from python3 -m gear_tracker http-demo](docs/http-demo.png)

### Verified Output Excerpt

```text
=== Localhost Synthetic HTTP Gear Listing Tracker Demo ===
SYNTHETIC DATA ONLY: All listings, IDs, prices, and example.test URLs are synthetic fixtures.
Note: Prices below are observed listing asking prices (not sale prices). No live marketplace requests are made.
Ephemeral loopback endpoint: http://127.0.0.1:33897/synthetic/listings (bound 127.0.0.1, closed on exit)
GET 1 (baseline snapshot_1.html): 10 inserted, 0 changed, 0 unchanged
GET 2 (switched to snapshot_2.html at same path): 0 inserted, 2 changed, 8 unchanged
GET 3 (reread unchanged at same path): 0 inserted, 0 changed, 10 unchanged (total observations: 12)
GET 4 (failure injection at same path): handled HTTP 503 Service Unavailable; verified entire logical SQLite state unchanged

--- Observed Synthetic Asking-Price Drops (2) ---
  [SYNTHETIC SYN-101] boss_odb3 | $95.00 -> $82.50 (-$12.50) | shipping: $10.00 | BOSS ODB-3 Bass OverDrive Pedal | https://example.test/listings/SYN-101
  [SYNTHETIC SYN-103] darkglass_b3k_v2 | $185.00 -> $170.00 (-$15.00) | shipping: unknown | Darkglass Microtubes B3K V2 Bass Overdrive | https://example.test/listings/SYN-103
```

*(The ephemeral loopback port varies per run.)*

## Additional Commands

Run the full unit test suite (26 tests):

```bash
python3 -m unittest discover -s tests -v
```

Run the deterministic offline two-snapshot demo (prints matched, ambiguous, and unmatched examples):

```bash
python3 -m gear_tracker demo
```

Persist the offline demo to a local SQLite file instead of `:memory:` (`http-demo` intentionally enforces `:memory:` so replays cannot pollute a persistent database):

```bash
python3 -m gear_tracker demo --db /tmp/gear_tracker_demo.sqlite
```

## Design Tradeoffs

### 1. Listing Identity vs. Model Classification

- **Strict listing identity**: SQLite rows in `listings` are keyed by `(source, listing_id)`, with price history recorded in `listing_observations`. Distinct listing IDs are **never merged**, even when they resolve to the same gear model (for example, `SYN-101` and `SYN-110` both match `boss_odb3` and remain separate rows).
- **Small explainable allowlist over fuzzy matching**: Classification targets only three used bass pedals (`boss_odb3`, `darkglass_b3k_v2`, `mxr_m80`) and records an explicit `match_status` (`matched`, `ambiguous`, `unmatched`) plus a human-readable `match_reason`.
  - Separates close models (`BOSS DS-1` -> `unmatched`, `BOSS ODB-3` -> `matched`).
  - Separates unversioned `Darkglass Microtubes B3K` (`ambiguous`) and other revisions (`V1`/`V3`, `unmatched`) from explicit `V2` (`matched`).
  - Normalizes punctuation variants (`MXR M80` / `M-80` / `M.80` / `M 80`).
  - Rejects common false positives (boxes/manuals only, for-parts/non-working, wanted/WTB/ISO, clones/kits, negated brand/model references) and flags multi-model bundles as `ambiguous`.

### 2. Asking Prices, Not Sale Prices

- Every tracked figure is an **observed listing asking price** from a point-in-time snapshot, never a completed sale price or accepted offer.
- Unchanged reruns are idempotent (`0 changed`, zero duplicate rows in `listing_observations`).
- Missing shipping costs are stored as SQL `NULL` and displayed as `shipping: unknown` rather than silently assumed to be `$0.00`.

### 3. HTTP 503 State Preservation & Atomic Failure Handling

- During `http-demo`, GET 4 injects an HTTP `503 Service Unavailable` response at the same endpoint and asserts that the entire logical SQLite state (`store.logical_state()`) is identical before and after the failure.
- During HTML ingestion (`tests/test_store.py`), any malformed listing raises `ParseError` before committing, leaving the SQLite database completely unchanged.

### 4. Synthetic Provenance & Loopback Transport Controls

- All input HTML (`gear_tracker/fixtures/snapshot_1.html`, `snapshot_2.html`) is hand-authored, clearly labeled synthetic data using `https://example.test/...` URLs with no marketplace impersonation.
- `gear_tracker/http_demo.py` uses Python stdlib `http.client` with explicit transport guardrails: `127.0.0.1` loopback only, no arbitrary URL arguments, no redirect following, no proxy environment variables, explicit socket timeouts, bounded response reads (256 KiB), and rejection of truncated bodies where `Content-Length` exceeds bytes read.

## Production Limits & Future Integration Gate

### Known Limitations

1. **Synthetic fixtures only**: No live marketplace fetching, arbitrary URL fetching, browser automation, or real marketplace connectors exist.
2. **Asking prices only**: Does not model sold/completed transactions, offers, taxes, or total landed cost when shipping is unknown.
3. **Three-model allowlist**: Only `boss_odb3`, `darkglass_b3k_v2`, and `mxr_m80` are recognized; all other gear is intentionally left `unmatched` or `ambiguous`.
4. **Rule-based heuristics**: Unusual typos, abbreviations, or phrasing outside explicit rules fall back to `unmatched`/`ambiguous` for manual review.
5. **Single currency (USD)**: Accepts USD decimal amounts (`$...`) and rejects other currencies or non-numeric prices.
6. **No cross-source deduplication or seller reconciliation**: Listings are keyed strictly by `(source, listing_id)`.
7. **No scheduler or alerting**: Snapshots run synchronously on demand via CLI/Python; there is no daemon, cron, or notification pipeline.

### Approval Gate Before Any Live API Integration

Live data collection is **not implemented** and requires an explicit human approval gate before adding any connector (such as the official eBay Browse API—never HTML scraping):

- **Policy & licensing**: Written operator sign-off, valid developer program registration, and adherence to API license, acceptable-use, and attribution terms.
- **Auth & secrets**: Official OAuth 2.0 Client Credentials flow with least-privilege scopes, credentials kept strictly outside source control, rate-limit backoff, and zero credential logging.
- **Retention & compliance**: Documented caching/refresh limits, purge rules for stale/removed listings, and strict separation between active asking prices and sold data before persisting live records.

## Repository Layout

```text
gear_tracker/
  models.py        # Dataclasses and typed domain records
  parser.py        # stdlib html.parser.HTMLParser extractor with strict validation
  matcher.py       # Explainable allowlist and false-positive rejection rules
  store.py         # SQLite schema, atomic ingestion, idempotency, logical state checks
  demo.py          # Deterministic two-snapshot offline demo
  http_demo.py     # Ephemeral 127.0.0.1 loopback server, bounded HTTP client, 503 check
  fixtures/        # Hand-authored synthetic HTML snapshots (example.test URLs only)
tests/             # 26 stdlib unittest tests covering parser, matcher, store, CLI, HTTP demo
docs/              # Static terminal output capture (http-demo.png)
```
