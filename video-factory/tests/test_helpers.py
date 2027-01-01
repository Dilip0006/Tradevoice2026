import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from free_main import (
    BUSINESS_VISUAL_COUNT, MAX_NARRATION_WORDS, MIN_NARRATION_WORDS,
    MIN_VIDEO_SECONDS, SOURCE_CATALOG, VOICE, build_monthly_calculation,
    validate_startup_cost_breakdown, compose_narration, create_business_slides,
    has_foreign_indic_script, licence_ok, simple_telugu, slug, stamp,
    _body_font, _font_for_word, _wrap_mixed_text,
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
        self.assertGreaterEqual(MIN_VIDEO_SECONDS, 180)
        self.assertGreaterEqual(MIN_NARRATION_WORDS, 250)
        self.assertGreaterEqual(MAX_NARRATION_WORDS, 700)


    def test_business_slides_are_generated(self):
        import tempfile
        idea = {
            "title": "A Simple Business Idea for Indian Towns",
            "business_name": "Test Local Business",
            "innovation_mechanism": "ఇంటివద్దకు పరికరాల అద్దె సేవను తీసుకెళ్లడం.",
            "what_existing_options_miss": "దుకాణానికి వెళ్లే సమయం ఆదా కాదు.",
            "repeat_customer_reason": "ప్రతి నెల కొత్త పరికరాలు అవసరం అవుతాయి.",
            "seasonality": "పరికరాలకు సంవత్సరం పొడవునా అవసరం ఉంటుంది.",
            "estimated_startup_budget": "₹2,000–₹3,000",
            "target_customer": "చిన్న పట్టణాల్లో ఉన్న కుటుంబాలు.",
            "problem": "వారికి సమయం తక్కువగా ఉంటుంది.",
            "solution": "వారి సమస్యను సులభంగా పరిష్కరించే సేవ.",
            "how_customer_uses_it": "వారు ఫోన్ చేసి సమయం చెబుతారు. మనం వస్తువును ఇంటికి అందిస్తాం.",
            "reusable_vs_consumable": "పెట్టె తిరిగి వస్తుంది. వాడిపోయిన పెన్ను మాత్రం మళ్లీ ఇవ్వాలి.",
            "pricing_and_payment": "ఒక్కసారి వాడటానికి రూ. 100. ఇచ్చేటప్పుడు చెల్లించాలి.",
            "nearby_competitor_check": "దగ్గరలోని మూడు దుకాణాల్లో ధరలు, సమయం అడిగి పోల్చాలి.",
            "why_different": "సేవను ఇంటి దగ్గరే అందించడం.",
            "cost_breakdown": ["5 × 100 = 500 — మొదటి ఖర్చు", "7 × 100 = 700 — రెండవ ఖర్చు", "6 × 100 = 600 — ప్యాకింగ్"],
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
                self.assertTrue(path.exists())
                self.assertEqual(path.suffix, ".mp4")
                self.assertGreater(path.stat().st_size, 10_000)


    def test_business_narration_is_composed_from_plan(self):
        idea = {
            "problem": "చిన్న పట్టణాల్లో కుటుంబాలకు ఇంటి పరికరాలు అప్పుడప్పుడు మాత్రమే అవసరం అవుతాయి.",
            "solution": "అవసరమైన పరికరాలను ఒక రోజు లేదా రెండు రోజులకు అద్దెకు ఇంటికే అందించడం.",
            "seasonality": "ఇంటి పనులకు సంవత్సరం పొడవునా పరికరాలు అవసరం అవుతాయి.",
            "how_customer_uses_it": "వారు ఫోన్ చేసి పరికరాన్ని అడుగుతారు. మనం ఇంటికి అందిస్తాం. పని అయిపోయాక తిరిగి తీసుకుంటాం.",
            "reusable_vs_consumable": "పరికరాలు తిరిగి వస్తాయి. పాడైన చిన్న భాగాలు మార్చాలి.",
            "pricing_and_payment": "ఒక్క రోజు అద్దె రూ. 200. ముందుగా చెల్లించాలి. పరికరం తిరిగి ఇచ్చాక హామీ డబ్బు ఇస్తాం.",
            "nearby_competitor_check": "దగ్గరలోని మూడు అద్దె దుకాణాల్లో ధర, అందుబాటు, ఇంటికి అందిస్తారా అని అడగాలి.",
            "innovation_mechanism": "ఒకే ప్రాంతంలో ఉన్న పరికరాలను పంచుకునే అద్దె సేవ.",
            "what_existing_options_miss": "ప్రతి కుటుంబం ఖరీదైన పరికరాన్ని కొనాల్సి వస్తుంది.",
            "target_customer": "చిన్న పట్టణాల్లోని కుటుంబాలు, విద్యార్థులు.",
            "repeat_customer_reason": "ప్రతి నెల వేర్వేరు పనులకు వేర్వేరు పరికరాలు అవసరం అవుతాయి.",
            "estimated_startup_budget": "రూ. 2,000–రూ. 3,000",
            "monthly_transactions": 30,
            "price_per_transaction_inr": 200,
            "direct_cost_per_transaction_inr": 50,
            "monthly_fixed_cost_inr": 500,
            "cost_breakdown": ["పరికరాలు ₹1,000", "రవాణా ₹500", "ప్రచారం ₹300"],
            "revenue_model": "ఒక్కో పరికరాన్ని ఒక్క రోజుకు అద్దెకు ఇచ్చి డబ్బు తీసుకోవడం.",
            "sample_monthly_calculation": "",
            "first_30_days": ["మొదటి వారం అవసరాలు తెలుసుకోండి.", "రెండవ వారం మూడు పరికరాలు సిద్ధం చేయండి.", "మూడవ వారం ఐదు కుటుంబాల్లో పరీక్షించండి.", "నాలుగవ వారం స్పందన బట్టి పెంచండి."],
            "customer_getting_plan": "మొదటి ఐదుగురు కొనేవారిని పొరుగువారిలో, విద్యార్థుల్లో వెతికి చిన్న కరపత్రం ఇవ్వండి.",
            "test_before_spending": "ముందుగా ఐదుగురిని అడిగి ఏ పరికరానికి అద్దె చెల్లిస్తారో తెలుసుకోండి.",
            "risks": ["పరికరం పాడవచ్చు; డిపాజిట్ మరియు వాడుక నియమాలు పెట్టండి.", "అద్దెకు తీసుకునేవారు ఆలస్యంగా ఇవ్వవచ్చు; తిరిగి ఇచ్చే తేదీని రాయండి."],
            "narration": "ఇది మన ఊరిలో పరీక్షించగల చిన్న ఆలోచన.",
        }
        text = compose_narration(idea)
        self.assertGreaterEqual(len(text.split()), MIN_NARRATION_WORDS)
        self.assertLessEqual(len(text.split()), MAX_NARRATION_WORDS)
        self.assertIn("పరికరాలు", text)
        self.assertIn("రూ. 6,000", text)
        self.assertIn("రూ. 4,000", text)
        self.assertIn("హామీ డబ్బు మీ ఆదాయం కాదు", text)


    def test_telugu_script_and_simple_vocabulary(self):
        self.assertFalse(has_foreign_indic_script("అకస్మాత్తుగా సమస్య వచ్చింది."))
        self.assertTrue(has_foreign_indic_script("अचानक समस्या आई।"))
        self.assertEqual(
            simple_telugu("AMC subscription"),
            "ఏడాది సేవా ఒప్పందం నెలవారీ సభ్యత్వం",
        )
        self.assertEqual(
            simple_telugu("రీసబుల్ మరియు కన్స్యూమబుల్ వస్తువులు"),
            "తిరిగి వాడగలిగే మరియు వాడి అయిపోయే వస్తువు వస్తువులు",
        )
        self.assertEqual(simple_telugu("చిన్న ఆఫీసులకు డిస్కౌంట్ ధర"), "చిన్న కార్యాలయాలకు తక్కువ ధర")
        self.assertNotIn("సెక్యూరిటీ", simple_telugu("సెక్యూరిటీ డిపాజిట్ తిరిగి ఇస్తాము"))


    def test_english_business_name_uses_latin_font(self):
        font = _body_font("Panta Sambara Kit Hub", 26)
        self.assertIn("DejaVu Sans", font.getname()[0])


    def test_mixed_language_infographic_fonts(self):
        latin = _font_for_word("Prakruthi", 26)
        telugu = _font_for_word("వ్యాపారం", 26)
        self.assertIn("DejaVu Sans", latin.getname()[0])
        self.assertIn("Noto Sans Telugu", telugu.getname()[0])
        from PIL import Image, ImageDraw
        image = Image.new("RGB", (720, 1280), "white")
        draw = ImageDraw.Draw(image)
        lines = _wrap_mixed_text(draw, "ప్రకృతి Dabba Seva ఇంటి వద్ద", 26, 600)
        self.assertGreaterEqual(len(lines), 1)
        self.assertIn("Dabba", " ".join(lines))

    def test_monthly_calculation_is_computed_from_numbers(self):
        idea = {
            "monthly_transactions": 30,
            "price_per_transaction_inr": 200,
            "direct_cost_per_transaction_inr": 50,
            "monthly_fixed_cost_inr": 500,
        }
        calculation = build_monthly_calculation(idea)
        self.assertIn("30 × రూ. 200 = రూ. 6,000", calculation)
        self.assertIn("రూ. 1,500", calculation)
        self.assertIn("రూ. 4,000", calculation)

    def test_unviable_monthly_example_is_rejected(self):
        idea = {
            "monthly_transactions": 10,
            "price_per_transaction_inr": 100,
            "direct_cost_per_transaction_inr": 110,
            "monthly_fixed_cost_inr": 100,
        }
        with self.assertRaises(ValueError):
            build_monthly_calculation(idea)

    def test_startup_cost_lines_match_estimate(self):
        idea = {
            "estimated_startup_budget": "₹2,000–₹2,500",
            "cost_breakdown": [
                "10 × 100 = 1000 — గుడ్డ",
                "5 × 100 = 500 — సంచులు",
                "100 × 5 = 500 — కరపత్రాలు",
            ],
        }
        self.assertEqual(validate_startup_cost_breakdown(idea), 2000)

    def test_startup_cost_plain_amounts_are_allowed_if_budget_matches(self):
        idea = {
            "estimated_startup_budget": "₹2,000–₹2,500",
            "cost_breakdown": [
                "గుడ్డ మరియు దారాలు — ₹1,000",
                "పెట్టెలు మరియు సంచులు — ₹500",
                "ప్రచార కరపత్రాలు — ₹500",
            ],
        }
        self.assertEqual(validate_startup_cost_breakdown(idea), 2000)

    def test_startup_cost_line_math_must_be_valid(self):
        idea = {
            "estimated_startup_budget": "₹2,000–₹2,500",
            "cost_breakdown": [
                "10 × 100 = 900 — గుడ్డ",
                "5 × 100 = 500 — సంచులు",
                "100 × 5 = 500 — కరపత్రాలు",
            ],
        }
        with self.assertRaises(ValueError):
            validate_startup_cost_breakdown(idea)

    def test_startup_cost_total_must_match_budget(self):
        idea = {
            "estimated_startup_budget": "₹2,000–₹2,500",
            "cost_breakdown": [
                "5 × 100 = 500 — గుడ్డ",
                "5 × 100 = 500 — సంచులు",
                "100 × 5 = 500 — కరపత్రాలు",
            ],
        }
        with self.assertRaises(ValueError):
            validate_startup_cost_breakdown(idea)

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
