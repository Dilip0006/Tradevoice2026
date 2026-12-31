import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import slugify, srt_timestamp, subtitle_chunks


class HelperTests(unittest.TestCase):
    def test_slugify_telugu(self):
        self.assertTrue(slugify("తెలుగు అంతరిక్షం").startswith("తెలుగు"))

    def test_srt_timestamp(self):
        self.assertEqual(srt_timestamp(1.234), "00:00:01,234")

    def test_subtitle_chunks(self):
        chunks = subtitle_chunks("one two three four five six", words_per_line=3)
        self.assertEqual(chunks, ["one two three", "four five six"])


if __name__ == "__main__":
    unittest.main()
