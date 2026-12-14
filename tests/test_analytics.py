import unittest
from datetime import datetime, timedelta, timezone

from analytics import filtered_events, summarize


class AnalyticsTests(unittest.TestCase):
    def test_summarize_judge_and_publications(self):
        events = [
            {"event_type": "judge_review", "verdict": "REJECT", "score": 5},
            {"event_type": "judge_review", "verdict": "PASS", "score": 9},
            {"event_type": "generation_started", "run_id": "run-1"},
            {"event_type": "generation_started", "run_id": "run-2"},
            {"event_type": "generation_started", "run_id": "run-3"},
            {"event_type": "generation_finished", "run_id": "run-1", "regenerations": 1, "judge_status": "passed"},
            {"event_type": "generation_finished", "run_id": "run-2", "regenerations": 5, "judge_status": "exhausted"},
            {"event_type": "published", "platform": "telegram", "channel_name": "QA"},
            {"event_type": "published", "platform": "linkedin", "channel_name": "QA"},
            {"event_type": "topic_suggested", "duplicate": True},
            {"event_type": "topic_suggested", "duplicate": False},
            {"event_type": "duplicate_topic_rejected"},
            {"event_type": "judge_review", "verdict": "REJECT", "score": 4, "reasons": ["factual accuracy"]},
        ]
        result = summarize(events)
        self.assertEqual(result["judge_reject"], 2)
        self.assertEqual(result["judge_pass"], 1)
        self.assertEqual(result["judge_rewrite_runs"], 2)
        self.assertEqual(result["generation_runs_started"], 3)
        self.assertEqual(result["generation_runs_finished"], 2)
        self.assertEqual(result["generation_runs_incomplete"], 1)
        self.assertEqual(result["average_regenerations"], 3.0)
        self.assertEqual(result["average_score"], 6.0)
        self.assertEqual(result["judge_exhausted"], 1)
        self.assertEqual(result["published"], 2)
        self.assertEqual(result["topics_duplicate"], 2)
        self.assertEqual(result["top_rejection_reasons"][0], ("factual accuracy", 1))
        self.assertEqual(result["channels"]["QA"]["telegram"], 1)

    def test_summarize_tavily_search_runs_and_query_failures(self):
        events = [
            {"event_type": "news_search_started"},
            {"event_type": "news_search_finished", "items_found": 7},
            {"event_type": "news_search_query_failed", "query": "Go search"},
        ]
        result = summarize(events)
        self.assertEqual(result["news_collections"], 1)
        self.assertEqual(result["news_items_found"], 7)
        self.assertEqual(result["news_search_failures"], 1)

    def test_format_average_score_uses_ten_point_display_scale(self):
        from analytics import format_average_score

        self.assertEqual(format_average_score(64.2), "6.4/10")
        self.assertEqual(format_average_score(None), "—")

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
