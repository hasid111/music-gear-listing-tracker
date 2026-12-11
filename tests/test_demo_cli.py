"""End-to-end tests for the synthetic offline fixtures and `python -m gear_tracker demo` CLI."""

import subprocess
import sys
import unittest

from gear_tracker.demo import FIXTURES_DIR, run_demo


class TestDemoCli(unittest.TestCase):
    def test_synthetic_fixtures_use_example_test_links_only(self) -> None:
        for name in ("snapshot_1.html", "snapshot_2.html"):
            content = (FIXTURES_DIR / name).read_text(encoding="utf-8")
            self.assertIn("https://example.test/", content)
            for forbidden in ("ebay.com", "reverb.com", "craigslist.org", "sweetwater.com"):
                self.assertNotIn(forbidden, content.lower())

    def test_run_demo_output_proves_milestone_requirements(self) -> None:
        output = run_demo(db_path=":memory:")
        self.assertIn("asking prices", output.lower())
        self.assertIn("not sale prices", output.lower())
        # Observed asking-price drops
        self.assertIn("SYN-101", output)
        self.assertIn("$95.00 -> $82.50", output)
        self.assertIn("SYN-103", output)
        self.assertIn("$185.00 -> $170.00", output)
        # Missing shipping explicitly shown as unknown
        self.assertIn("shipping: unknown", output.lower())
        # Close-model separation & unmatched/ambiguous examples
        self.assertIn("SYN-102", output)
        self.assertIn("BOSS DS-1", output)
        self.assertIn("SYN-104", output)
        self.assertIn("ambiguous", output.lower())
        self.assertIn("SYN-106", output)
        self.assertIn("SYN-107", output)
        self.assertIn("SYN-108", output)
        self.assertIn("SYN-109", output)
        # Distinct listing IDs kept separate for same canonical model
        self.assertIn("SYN-110", output)
        # Idempotent rerun confirmed
        self.assertIn("0 changed", output.lower())

    def test_cli_module_entrypoint(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "gear_tracker", "demo"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Observed Asking-Price Drops", proc.stdout)


if __name__ == "__main__":
    unittest.main()
