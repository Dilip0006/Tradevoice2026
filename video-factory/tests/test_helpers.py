import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from free_main import (\n    BUSINESS_VISUAL_COUNT, MAX_NARRATION_WORDS, MIN_NARRATION_WORDS,\n    MIN_VIDEO_SECONDS, SOURCE_CATALOG, VOICE, licence_ok, slug, stamp,\n)


class FreePipelineTests(unittest.TestCase):
    def test_telugu_slug(self):
        self.assertTrue(slug("తెలుగు అంతరిక్షం").startswith("తెలుగు"))

    def test_telugu_slug_preserves_marks_and_numbers(self):
        self.assertEqual(slug("శాస్త్రం 2026!"), "శాస్త్రం-2026")

    def test_curated_sources_are_https(self):
        self.assertGreaterEqual(len(SOURCE_CATALOG), 6)
        for source in SOURCE_CATALOG.values():
            self.assertTrue(source["url"].startswith("https://"))
            self.assertTrue(source["name"])


    def test_video_configuration(self):
        self.assertEqual(VOICE, "te-IN-MohanNeural")
        self.assertEqual(BUSINESS_VISUAL_COUNT, 8)
        self.assertGreaterEqual(MIN_VIDEO_SECONDS, 120)
        self.assertGreaterEqual(MIN_NARRATION_WORDS, 220)
        self.assertGreater(MAX_NARRATION_WORDS, MIN_NARRATION_WORDS)

    def test_timestamp(self):
        self.assertEqual(stamp(1.234), "00:00:01,234")

    def test_public_domain_and_cc_licenses(self):
        self.assertTrue(licence_ok("Public domain"))
        self.assertTrue(licence_ok("CC BY-SA 4.0"))
        self.assertTrue(licence_ok("CC BY 4.0"))
        self.assertTrue(licence_ok("Attribution-ShareAlike 4.0 International"))
        self.assertFalse(licence_ok("Attribution-NonCommercial 4.0 International"))
        self.assertFalse(licence_ok("Attribution-NoDerivs 4.0 International"))

    def test_restrictive_licenses_rejected(self):
        self.assertFalse(licence_ok("CC BY-NC-ND 4.0"))
        self.assertFalse(licence_ok(""))

if __name__ == "__main__":
    unittest.main()
