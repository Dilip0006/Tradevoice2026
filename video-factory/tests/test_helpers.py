import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from free_main import licence_ok, slug, stamp


class FreePipelineTests(unittest.TestCase):
    def test_telugu_slug(self):
        self.assertTrue(slug("తెలుగు అంతరిక్షం").startswith("తెలుగు"))

    def test_timestamp(self):
        self.assertEqual(stamp(1.234), "00:00:01,234")

    def test_public_domain_and_cc_licenses(self):
        self.assertTrue(licence_ok("Public domain"))
        self.assertTrue(licence_ok("CC BY-SA 4.0"))
        self.assertTrue(licence_ok("CC BY 4.0"))

    def test_restrictive_licenses_rejected(self):
        self.assertFalse(licence_ok("CC BY-NC-ND 4.0"))
        self.assertFalse(licence_ok(""))

if __name__ == "__main__":
    unittest.main()
