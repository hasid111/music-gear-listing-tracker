"""Ephemeral localhost-only HTTP demo using synthetic HTML fixtures and Python stdlib."""

import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
from typing import Any, Dict, List, Optional, Tuple

from gear_tracker.demo import FIXTURES_DIR, _fmt_delta, _fmt_shipping
from gear_tracker.store import ListingStore

TRUSTED_LOOPBACK_HOST = "127.0.0.1"
DEFAULT_DEMO_PATH = "/synthetic/listings"
HTTP_DEMO_SOURCE = "synthetic_localhost_http"
DEFAULT_TIMEOUT_SECONDS = 5.0
DEFAULT_MAX_BYTES = 262_144  # 256 KiB bounded read limit


class HttpFetchError(RuntimeError):
    """Base error for failed loopback HTTP fixture fetches."""


class HttpStatusError(HttpFetchError):
    """Raised when the loopback server returns a non-200 HTTP status."""

    def __init__(self, status: int, reason: str) -> None:
        self.status = status
        self.reason = reason
        super().__init__(f"Unexpected HTTP status {status} {reason}".strip())


class ResponseTooLargeError(HttpFetchError):
    """Raised when an HTTP response exceeds the configured byte limit."""


class _FixtureState:
    def __init__(self, *, path: str, body: str) -> None:
        self.lock = threading.Lock()
        self.path = path
        self.status = 200
        self.body_bytes = body.encode("utf-8")
        self.headers: Dict[str, str] = {}
        self.send_content_length = True
        self.request_count = 0

    def set_response(
        self,
        *,
        status: int = 200,
        body: str = "",
        headers: Optional[Dict[str, str]] = None,
        send_content_length: bool = True,
    ) -> None:
        with self.lock:
            self.status = status
            self.body_bytes = body.encode("utf-8")
            self.headers = dict(headers) if headers else {}
            self.send_content_length = send_content_length

    def snapshot_for_request(self, request_path: str) -> Tuple[int, bytes, Dict[str, str], bool]:
        with self.lock:
            self.request_count += 1
            if request_path != self.path:
                return 404, b"Not Found", {}, True
            return (
                self.status,
                self.body_bytes,
                dict(self.headers),
                self.send_content_length,
            )


class LocalhostFixtureServer:
    """Ephemeral HTTP server bound strictly to 127.0.0.1 on an OS-assigned port."""

    def __init__(self, *, path: str = DEFAULT_DEMO_PATH, initial_body: str = "") -> None:
        if not path.startswith("/"):
            raise ValueError("Server path must start with '/'")
        self._state = _FixtureState(path=path, body=initial_body)
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def host(self) -> str:
        return TRUSTED_LOOPBACK_HOST

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("Server is not running")
        return int(self._server.server_address[1])

    @property
    def path(self) -> str:
        return self._state.path

    @property
    def request_count(self) -> int:
        with self._state.lock:
            return self._state.request_count

    def set_response(
        self,
        *,
        status: int = 200,
        body: str = "",
        headers: Optional[Dict[str, str]] = None,
        send_content_length: bool = True,
    ) -> None:
        self._state.set_response(
            status=status,
            body=body,
            headers=headers,
            send_content_length=send_content_length,
        )

    def start(self) -> "LocalhostFixtureServer":
        if self._server is not None:
            raise RuntimeError("Server is already running")

        state = self._state

        class _Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self) -> None:  # noqa: N802
                status, body_bytes, extra_headers, send_cl = state.snapshot_for_request(self.path)
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Connection", "close")
                for key, value in extra_headers.items():
                    self.send_header(key, value)
                if send_cl:
                    self.send_header("Content-Length", str(len(body_bytes)))
                self.end_headers()
                self.wfile.write(body_bytes)
                self.close_connection = True

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        class _BoundThreadingHTTPServer(ThreadingHTTPServer):
            allow_reuse_address = True
            daemon_threads = True

        self._server = _BoundThreadingHTTPServer((TRUSTED_LOOPBACK_HOST, 0), _Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.05},
            name="gear-tracker-localhost-http",
            daemon=True,
        )
        self._thread.start()
        return self

    def close(self) -> None:
        server = self._server
        thread = self._thread
        self._server = None
        self._thread = None
        if server is not None:
            try:
                server.shutdown()
            finally:
                server.server_close()
        if thread is not None:
            thread.join(timeout=5.0)

    def __enter__(self) -> "LocalhostFixtureServer":
        return self.start()

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()


def _validate_loopback_target(host: str, port: int, path: str) -> None:
    if host != TRUSTED_LOOPBACK_HOST:
        raise ValueError(f"Only trusted loopback host {TRUSTED_LOOPBACK_HOST} is permitted")
    if isinstance(port, bool) or not isinstance(port, int) or not (1 <= port <= 65535):
        raise ValueError("Port must be an integer between 1 and 65535")
    if (
        not isinstance(path, str)
        or not path.startswith("/")
        or path.startswith("//")
        or any(ch in path for ch in ("\r", "\n", " "))
    ):
        raise ValueError("Path must be a clean relative HTTP path starting with '/'")


def fetch_loopback_html(
    host: str,
    port: int,
    path: str,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> str:
    """Perform a strict, bounded HTTP GET against 127.0.0.1 with no redirects or proxy."""
    _validate_loopback_target(host, port, path)
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")

    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    resp: Optional[http.client.HTTPResponse] = None
    try:
        conn.request(
            "GET",
            path,
            headers={
                "Accept": "text/html; charset=utf-8",
                "Connection": "close",
            },
        )
        resp = conn.getresponse()

        if resp.status != 200:
            raise HttpStatusError(resp.status, resp.reason)

        content_length_hdr = resp.getheader("Content-Length")
        declared_len: Optional[int] = None
        if content_length_hdr is not None:
            try:
                declared_len = int(content_length_hdr)
            except ValueError as exc:
                raise HttpFetchError("Invalid Content-Length header") from exc
            if declared_len < 0:
                raise HttpFetchError("Negative Content-Length header")
            if declared_len > max_bytes:
                raise ResponseTooLargeError(
                    f"Declared Content-Length {declared_len} exceeds limit {max_bytes}"
                )

        raw = resp.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise ResponseTooLargeError(
                f"Response body exceeded maximum allowed size of {max_bytes} bytes"
            )
        if declared_len is not None and len(raw) < declared_len:
            raise HttpFetchError(
                f"Truncated HTTP response body: expected {declared_len} bytes, read {len(raw)}"
            )

        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HttpFetchError("Response body is not valid UTF-8") from exc
    except (OSError, http.client.HTTPException) as exc:
        if isinstance(exc, HttpFetchError):
            raise
        raise HttpFetchError(f"Loopback HTTP request failed: {exc}") from exc
    finally:
        if resp is not None:
            resp.close()
        conn.close()


def run_http_demo() -> str:
    """Run ephemeral localhost HTTP demo over existing synthetic HTML fixtures."""
    snap1_html = (FIXTURES_DIR / "snapshot_1.html").read_text(encoding="utf-8")
    snap2_html = (FIXTURES_DIR / "snapshot_2.html").read_text(encoding="utf-8")

    lines: List[str] = []
    with LocalhostFixtureServer(path=DEFAULT_DEMO_PATH, initial_body=snap1_html) as server:
        endpoint = f"http://{server.host}:{server.port}{server.path}"

        with ListingStore(":memory:") as store:
            # 1. Real HTTP GET baseline fixture
            body_1 = fetch_loopback_html(server.host, server.port, server.path)
            s1 = store.ingest_html(
                body_1,
                source=HTTP_DEMO_SOURCE,
                observed_at="2026-12-01T12:00:00Z",
            )

            # 2. Switch fixture served at the same path and GET updated snapshot
            server.set_response(status=200, body=snap2_html)
            body_2 = fetch_loopback_html(server.host, server.port, server.path)
            s2 = store.ingest_html(
                body_2,
                source=HTTP_DEMO_SOURCE,
                observed_at="2026-12-05T12:00:00Z",
            )

            # 3. Reread unchanged fixture at the same path (idempotency)
            body_3 = fetch_loopback_html(server.host, server.port, server.path)
            s3 = store.ingest_html(
                body_3,
                source=HTTP_DEMO_SOURCE,
                observed_at="2026-12-06T12:00:00Z",
            )

            # 4. Snapshot entire logical SQLite state, trigger HTTP 503, verify unchanged
            state_before_503 = store.logical_state()
            server.set_response(status=503, body="Synthetic Service Unavailable")
            handled_503_msg = ""
            try:
                fetch_loopback_html(server.host, server.port, server.path)
            except HttpStatusError as exc:
                if exc.status != 503:
                    raise
                handled_503_msg = f"HTTP {exc.status} {exc.reason}".strip()
            else:
                raise RuntimeError("Expected HTTP 503 error from localhost fixture server")

            state_after_503 = store.logical_state()
            if state_after_503 != state_before_503:
                raise RuntimeError("SQLite logical state changed after HTTP 503 failure")

            changes = store.list_price_changes()
            obs_count = store.observation_count()

            lines.append("=== Localhost Synthetic HTTP Gear Listing Tracker Demo ===")
            lines.append(
                "SYNTHETIC DATA ONLY: All listings, IDs, prices, and example.test URLs are synthetic fixtures."
            )
            lines.append(
                "Note: Prices below are observed listing asking prices (not sale prices). "
                "No live marketplace requests are made."
            )
            lines.append(f"Ephemeral loopback endpoint: {endpoint} (bound 127.0.0.1, closed on exit)")
            lines.append(
                f"GET 1 (baseline snapshot_1.html): {s1.inserted} inserted, "
                f"{s1.changed} changed, {s1.unchanged} unchanged"
            )
            lines.append(
                f"GET 2 (switched to snapshot_2.html at same path): {s2.inserted} inserted, "
                f"{s2.changed} changed, {s2.unchanged} unchanged"
            )
            lines.append(
                f"GET 3 (reread unchanged at same path): {s3.inserted} inserted, "
                f"{s3.changed} changed, {s3.unchanged} unchanged "
                f"(total observations: {obs_count})"
            )
            lines.append(
                f"GET 4 (failure injection at same path): handled {handled_503_msg}; "
                "verified entire logical SQLite state unchanged"
            )
            lines.append("")
            lines.append(f"--- Observed Synthetic Asking-Price Drops ({len(changes)}) ---")
            for ch in changes:
                lines.append(
                    f"  [SYNTHETIC {ch['listing_id']}] {ch['canonical_id'] or ch['match_status']} | "
                    f"${ch['previous_price_usd']:.2f} -> ${ch['current_price_usd']:.2f} "
                    f"({_fmt_delta(ch['delta_usd'])}) | "
                    f"shipping: {_fmt_shipping(ch['shipping_usd'])} | {ch['title']} | {ch['url']}"
                )

    return "\n".join(lines)
