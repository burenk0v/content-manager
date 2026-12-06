import unittest
from datetime import datetime, timedelta, timezone

from analytics import filtered_events, summarize


class AnalyticsTests(unittest.TestCase):
    def test_summarize_judge_and_publications(self):
        events = [
            {"event_type": "judge_review", "verdict": "REJECT", "score": 5},
            {"event_type": "judge_review", "verdict": "PASS", "score": 9},
            {"event_type": "generation_finished", "regenerations": 1, "judge_status": "passed"},
            {"event_type": "generation_finished", "regenerations": 5, "judge_status": "exhausted"},
            {"event_type": "published", "platform": "telegram", "channel_name": "QA"},
            {"event_type": "published", "platform": "linkedin", "channel_name": "QA"},
            {"event_type": "topic_suggested", "duplicate": True},
            {"event_type": "topic_suggested", "duplicate": False},
            {"event_type": "duplicate_topic_rejected"},
            {"event_type": "judge_review", "verdict": "REJECT", "score": 4, "reasons": ["factual accuracy"]},
        ]
        result = summarize(events)
        self.assertEqual(result["judge_reject"], 1)
        self.assertEqual(result["judge_pass"], 1)
        self.assertEqual(result["judge_rewrite_runs"], 2)
        self.assertEqual(result["judge_exhausted"], 1)
        self.assertEqual(result["published"], 2)
        self.assertEqual(result["topics_duplicate"], 2)
        self.assertEqual(result["top_rejection_reasons"][0], ("factual accuracy", 1))
        self.assertEqual(result["channels"]["QA"]["telegram"], 1)

    def test_period_filter(self):
        now = datetime.now(timezone.utc)
        events = [
            {"created_at": now.isoformat(), "event_type": "published"},
            {"created_at": (now - timedelta(days=40)).isoformat(), "event_type": "published"},
        ]
        self.assertEqual(len(filtered_events(events, "7d", now)), 1)
        self.assertEqual(len(filtered_events(events, "all", now)), 2)


if __name__ == "__main__":
    unittest.main()
