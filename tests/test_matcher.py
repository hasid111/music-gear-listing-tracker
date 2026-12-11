"""Unit tests for the explainable allowlisted used bass pedal matcher."""

import unittest

from gear_tracker.matcher import match_listing


class TestExplainablePedalMatcher(unittest.TestCase):
    def test_matches_boss_odb3_and_separates_ds1(self) -> None:
        for title in (
            "BOSS ODB-3 Bass OverDrive Pedal",
            "Boss ODB 3 Used Bass Overdrive",
            "BOSS ODB3 OverDrive",
        ):
            result = match_listing(title, condition="Used - Good")
            self.assertEqual(result.status, "matched", title)
            self.assertEqual(result.canonical_id, "boss_odb3", title)
            self.assertTrue(result.reason)

        ds1 = match_listing("BOSS DS-1 Distortion Pedal", condition="Used - Very Good")
        self.assertEqual(ds1.status, "unmatched")
        self.assertIsNone(ds1.canonical_id)

    def test_matches_darkglass_b3k_v2_and_separates_unversioned_and_other_revisions(self) -> None:
        for title in (
            "Darkglass Microtubes B3K V2 Bass Overdrive",
            "Darkglass B3K v.2 Overdrive",
            "Darkglass Microtubes B3K Version 2",
        ):
            result = match_listing(title, condition="Used - Very Good")
            self.assertEqual(result.status, "matched", title)
            self.assertEqual(result.canonical_id, "darkglass_b3k_v2", title)

        unversioned = match_listing("Darkglass Microtubes B3K Bass Overdrive", condition="Used - Good")
        self.assertEqual(unversioned.status, "ambiguous")
        self.assertIsNone(unversioned.canonical_id)
        self.assertIn("V2", unversioned.reason)

        for other in (
            "Darkglass Microtubes B3K V1",
            "Darkglass Microtubes B3K V3",
            "Darkglass Microtubes B7K V2",
        ):
            result = match_listing(other, condition="Used - Good")
            self.assertEqual(result.status, "unmatched", other)
            self.assertIsNone(result.canonical_id, other)

    def test_matches_mxr_m80_punctuation_variants(self) -> None:
        for title in (
            "MXR M80 Bass D.I.+",
            "MXR M-80 Bass DI+ Preamp",
            "MXR M.80 Bass DI Plus",
            "MXR M 80 Bass Overdrive DI",
        ):
            result = match_listing(title, condition="Used - Good")
            self.assertEqual(result.status, "matched", title)
            self.assertEqual(result.canonical_id, "mxr_m80", title)

        other_mxr = match_listing("MXR M81 Bass Preamp", condition="Used - Good")
        self.assertEqual(other_mxr.status, "unmatched")

    def test_avoids_false_positives_boxes_parts_wanted_and_negations(self) -> None:
        cases = [
            ("BOSS ODB-3 Original Box Only (No Pedal)", "Used - Good"),
            ("Darkglass Microtubes B3K V2 Empty Box", "Used"),
            ("MXR M80 Manual Only", "Used"),
            ("MXR M.80 Bass DI Plus - For Parts / Not Working", "For Parts"),
            ("BOSS ODB-3 Bass OverDrive", "For Parts or Not Working"),
            ("WTB: Darkglass Microtubes B3K V2", "Used"),
            ("Wanted: BOSS ODB-3 Bass OverDrive", "Used"),
            ("ISO MXR M-80 Bass DI+", "Used"),
            ("Boutique Bass Fuzz (not a BOSS ODB-3)", "Used - Very Good"),
            ("Bass Overdrive - not Darkglass B3K V2", "Used - Good"),
            ("Preamp pedal unlike MXR M80", "Used - Good"),
            ("Pedalboard without BOSS ODB-3", "Used - Good"),
            ("DIY BOSS ODB-3 Clone Kit", "Used - Good"),
        ]
        for title, condition in cases:
            result = match_listing(title, condition=condition)
            self.assertEqual(result.status, "unmatched", f"{title!r} / {condition!r} -> {result}")
            self.assertIsNone(result.canonical_id)
            self.assertTrue(result.reason)

    def test_marks_multi_model_bundle_ambiguous(self) -> None:
        result = match_listing("BOSS ODB-3 and MXR M80 Bass Pedal Bundle", condition="Used - Good")
        self.assertEqual(result.status, "ambiguous")
        self.assertIsNone(result.canonical_id)
        self.assertIn("multiple", result.reason.lower())


if __name__ == "__main__":
    unittest.main()
