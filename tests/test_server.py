import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import BotService


class BotServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = BotService("replay", "unused")

    def test_sample_question_returns_cited_answer(self):
        result = self.service.answer("How much is the 300 Mbps plan?")
        self.assertEqual(result["status"], "answered")
        self.assertEqual(result["sources"][0]["id"], "A01")

    def test_unknown_offline_question_is_marked_as_demo_miss(self):
        result = self.service.answer("Can I use a satellite connection?")
        self.assertTrue(result["demo_miss"])
        self.assertEqual(result["sources"], [])

    def test_article_endpoint_data_marks_superseded_articles(self):
        result = self.service.article("A02")
        self.assertEqual(result["outdated_by"], "A01")

    def test_metadata_and_report_cover_sample_set(self):
        self.assertFalse(self.service.metadata()["live"])
        self.assertEqual(self.service.report["total"], 60)
        self.assertEqual(self.service.report["answered"], 52)


if __name__ == "__main__":
    unittest.main()
