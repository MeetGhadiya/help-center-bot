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

    def test_question_outside_supplied_set_is_marked_as_offline_miss(self):
        result = self.service.answer("Can I use a satellite connection?")
        self.assertTrue(result["demo_miss"])
        self.assertEqual(result["status"], "not_covered")
        self.assertEqual(result["sources"], [])

    def test_live_backend_handles_questions_outside_sample_set(self):
        from unittest.mock import patch

        class FakeLiveBackend:
            name = "gemini"
            can_retry = False

            def answer(self, qid, question, flags, kb, feedback=None):
                self.question = question
                return {
                    "status": "not_covered",
                    "answer": "I couldn't find that information in the help centre.",
                    "article_ids": [],
                }

        backend = FakeLiveBackend()
        with patch("server.create_backend", return_value=backend):
            live_service = BotService("gemini", None)
        result = live_service.answer("Can I use a satellite connection?")
        self.assertEqual(backend.question, "Can I use a satellite connection?")
        self.assertNotIn("demo_miss", result)

    def test_article_endpoint_data_marks_superseded_articles(self):
        result = self.service.article("A02")
        self.assertEqual(result["outdated_by"], "A01")

    def test_metadata_includes_mode_and_suggestions(self):
        metadata = self.service.metadata()
        self.assertFalse(metadata["live"])
        self.assertEqual(metadata["articles"], 40)
        self.assertEqual(metadata["current_articles"], 37)
        self.assertEqual(metadata["outdated_articles"], 3)
        self.assertEqual(len(metadata["suggestions"]), 6)
        self.assertFalse(hasattr(self.service, "report"))


if __name__ == "__main__":
    unittest.main()
