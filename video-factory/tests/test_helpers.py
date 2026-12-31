import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from free_main import (
    BUSINESS_VISUAL_COUNT, MAX_NARRATION_WORDS, MIN_NARRATION_WORDS,
    MIN_VIDEO_SECONDS, SOURCE_CATALOG, VOICE, create_business_slides, licence_ok, slug, stamp,
)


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
        self.assertGreaterEqual(MIN_NARRATION_WORDS, 150)
        self.assertGreater(MAX_NARRATION_WORDS, MIN_NARRATION_WORDS)


    def test_business_slides_are_generated(self):
        import tempfile
        from PIL import Image

        idea = {
            "title": "A Simple Business Idea for Indian Towns",
            "business_name": "Test Local Business",
            "innovation_mechanism": "ఇంటివద్దకు పరికరాల అద్దె సేవను తీసుకెళ్లడం.",
            "what_existing_options_miss": "దుకాణానికి వెళ్లే సమయం ఆదా కాదు.",
            "repeat_customer_reason": "ప్రతి నెల కొత్త పరికరాలు అవసరం అవుతాయి.",
            "estimated_startup_budget": "₹2,000–₹3,000",
            "target_customer": "చిన్న పట్టణాల్లో ఉన్న కుటుంబాలు.",
            "problem": "వారికి సమయం తక్కువగా ఉంటుంది.",
            "solution": "వారి సమస్యను సులభంగా పరిష్కరించే సేవ.",
            "why_different": "సేవను ఇంటి దగ్గరే అందించడం.",
            "cost_breakdown": ["మొదటి ఖర్చు ₹500", "రెండవ ఖర్చు ₹700", "ప్యాకింగ్ ₹300"],
            "revenue_model": "ఒక్క సేవకు ₹50 తీసుకోవడం.",
            "sample_monthly_calculation": "20 సేవలు × ₹50 = ₹1,000 ఆదాయం.",
            "customer_getting_plan": "మొదటి కస్టమర్లను పొరుగువారిలో వెతకాలి.",
            "first_30_days": ["మొదటి వారం నమూనా", "రెండవ వారం పరీక్ష", "మూడవ వారం ప్రచారం", "నాలుగవ వారం అమ్మకం"],
            "test_before_spending": "ముందుగా ఐదుగురికి నమూనా చూపించాలి.",
            "risks": ["ఖర్చు పెరగవచ్చు.", "కస్టమర్లు ఆలస్యంగా రావచ్చు."],
        }
        with tempfile.TemporaryDirectory() as tmp:
            paths = create_business_slides(idea, Path(tmp))
            self.assertEqual(len(paths), 8)
            for path in paths:
                with Image.open(path) as image:
                    self.assertEqual(image.size, (720, 1280))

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
