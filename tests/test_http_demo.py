"""Tests for the synthetic localhost HTTP demo, strict loopback client, and CLI."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gear_tracker.demo import FIXTURES_DIR
from gear_tracker.http_demo import (
    DEFAULT_MAX_BYTES,
    HttpFetchError,
    HttpStatusError,
    LocalhostFixtureServer,
    ResponseTooLargeError,
    fetch_loopback_html,
    run_http_demo,
)
from gear_tracker.store import ListingStore


class TestLocalhostHttpClientAndServer(unittest.TestCase):
    def test_fetches_baseline_switches_fixture_rereads_and_handles_503_preserving_sqlite_state(
        self,
    ) -> None:
        snap1 = (FIXTURES_DIR / "snapshot_1.html").read_text(encoding="utf-8")
        snap2 = (FIXTURES_DIR / "snapshot_2.html").read_text(encoding="utf-8")
        path = "/synthetic/listings"

        with LocalhostFixtureServer(path=path, initial_body=snap1) as server:
            self.assertEqual(server.host, "127.0.0.1")
            self.assertGreater(server.port, 0)

            with ListingStore(":memory:") as store:
                # 1. Baseline GET
                body1 = fetch_loopback_html(server.host, server.port, path)
                s1 = store.ingest_html(
                    body1,
                    source="synthetic_localhost_http",
                    observed_at="2026-12-01T12:00:00Z",
                )
                self.assertEqual(s1.inserted, 10)
                self.assertEqual(s1.changed, 0)

                # 2. Switch fixture on the same path and GET
                server.set_response(status=200, body=snap2)
                body2 = fetch_loopback_html(server.host, server.port, path)
                s2 = store.ingest_html(
                    body2,
                    source="synthetic_localhost_http",
                    observed_at="2026-12-05T12:00:00Z",
                )
                self.assertEqual(s2.inserted, 0)
                self.assertEqual(s2.changed, 2)
                self.assertEqual(s2.unchanged, 8)

                # 3. Reread unchanged on the same path
                body2_again = fetch_loopback_html(server.host, server.port, path)
                s3 = store.ingest_html(
                    body2_again,
                    source="synthetic_localhost_http",
                    observed_at="2026-12-06T12:00:00Z",
                )
                self.assertEqual(s3.inserted, 0)
                self.assertEqual(s3.changed, 0)
                self.assertEqual(s3.unchanged, 10)

                # 4. Snapshot entire logical SQLite state, trigger HTTP 503, verify state unchanged
                state_before = store.logical_state()
                server.set_response(status=503, body="Service Unavailable")
                with self.assertRaises(HttpStatusError) as ctx:
                    fetch_loopback_html(server.host, server.port, path)
                self.assertEqual(ctx.exception.status, 503)
                self.assertEqual(store.logical_state(), state_before)

                changes = store.list_price_changes()
                self.assertEqual([c["listing_id"] for c in changes], ["SYN-101", "SYN-103"])

            self.assertEqual(server.request_count, 4)

    def test_rejects_non_200_including_redirects_without_following(self) -> None:
        path = "/synthetic/listings"
        with LocalhostFixtureServer(path=path, initial_body="<html></html>") as server:
            server.set_response(status=404, body="Not Found")
            with self.assertRaises(HttpStatusError) as ctx_404:
                fetch_loopback_html(server.host, server.port, path)
            self.assertEqual(ctx_404.exception.status, 404)

            server.set_response(
                status=302,
                body="Redirect",
                headers={"Location": "http://127.0.0.1/other"},
            )
            with self.assertRaises(HttpStatusError) as ctx_302:
                fetch_loopback_html(server.host, server.port, path)
            self.assertEqual(ctx_302.exception.status, 302)
            # Only 2 requests should have been received (no redirect follow)
            self.assertEqual(server.request_count, 2)

    def test_rejects_oversize_response(self) -> None:
        path = "/synthetic/listings"
        oversize_body = "x" * 2048
        with LocalhostFixtureServer(path=path, initial_body=oversize_body) as server:
            with self.assertRaises(ResponseTooLargeError):
                fetch_loopback_html(server.host, server.port, path, max_bytes=1024)

            # Also verify oversize body even when Content-Length is omitted
            server.set_response(status=200, body=oversize_body, send_content_length=False)
            with self.assertRaises(ResponseTooLargeError):
                fetch_loopback_html(server.host, server.port, path, max_bytes=1024)

    def test_rejects_truncated_body_when_content_length_exceeds_bytes_read(self) -> None:
        path = "/synthetic/listings"
        valid_html = (FIXTURES_DIR / "snapshot_1.html").read_text(encoding="utf-8")
        declared_len = len(valid_html.encode("utf-8")) + 32

        with LocalhostFixtureServer(path=path, initial_body=valid_html) as server:
            server.set_response(
                status=200,
                body=valid_html,
                headers={"Content-Length": str(declared_len)},
                send_content_length=False,
            )
            with self.assertRaises(HttpFetchError):
                fetch_loopback_html(server.host, server.port, path)

    def test_rejects_non_loopback_host_and_invalid_path(self) -> None:
        for bad_host in ("example.com", "192.168.1.10", "0.0.0.0", "localhost"):
            with self.assertRaises(ValueError):
                fetch_loopback_html(bad_host, 8080, "/synthetic/listings")

        with self.assertRaises(ValueError):
            fetch_loopback_html("127.0.0.1", 8080, "http://example.com/evil")

        self.assertGreater(DEFAULT_MAX_BYTES, 0)

    def test_run_http_demo_uses_in_memory_sqlite_and_rejects_db_path(self) -> None:
        output = run_http_demo()
        self.assertIn("SYNTHETIC", output.upper())
        self.assertIn("127.0.0.1:", output)
        self.assertIn("SYN-101", output)
        self.assertIn("$95.00 -> $82.50", output)
        self.assertIn("SYN-103", output)
        self.assertIn("$185.00 -> $170.00", output)
        self.assertIn("503", output)
        self.assertIn("unchanged", output.lower())
        self.assertIn("not sale prices", output.lower())

        with self.assertRaises(TypeError):
            run_http_demo(db_path=":memory:")  # type: ignore[call-arg]


class TestHttpDemoCli(unittest.TestCase):
    def test_cli_http_demo_end_to_end(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "gear_tracker", "http-demo"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout
        self.assertIn("SYNTHETIC", out.upper())
        self.assertIn("127.0.0.1:", out)
        self.assertIn("SYN-101", out)
        self.assertIn("$95.00 -> $82.50", out)
        self.assertIn("SYN-103", out)
        self.assertIn("$185.00 -> $170.00", out)
        self.assertIn("503", out)
        self.assertIn("0 changed", out.lower())

    def test_cli_http_demo_rejects_arbitrary_url_argument(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "gear_tracker", "http-demo", "--url", "https://example.com"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)

    def test_cli_http_demo_rejects_db_argument(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = Path(tmpdir) / "should_not_exist.sqlite"
            proc = subprocess.run(
                [sys.executable, "-m", "gear_tracker", "http-demo", "--db", str(db_file)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(db_file.exists())


if __name__ == "__main__":
    unittest.main()
