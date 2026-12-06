import unittest
from datetime import datetime, timezone

from scheduling import next_run_at, judge_approved_for_auto_publish


class ScheduleCalculationTests(unittest.TestCase):
    def test_daily_schedule_uses_today_when_time_is_ahead(self):
        now = datetime(2026, 12, 6, 8, 0, tzinfo=timezone.utc)
        self.assertEqual(next_run_at("daily", "09:30", now=now),
                         datetime(2026, 12, 6, 9, 30, tzinfo=timezone.utc))

    def test_daily_schedule_moves_to_tomorrow_when_time_has_passed(self):
        now = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
        self.assertEqual(next_run_at("daily", "09:30", now=now),
                         datetime(2026, 12, 7, 9, 30, tzinfo=timezone.utc))

    def test_weekly_schedule_uses_requested_weekday(self):
        now = datetime(2026, 12, 6, 8, 0, tzinfo=timezone.utc)
        self.assertEqual(next_run_at("weekly", "09:30", 0, now),
                         datetime(2026, 12, 7, 9, 30, tzinfo=timezone.utc))

    def test_weekly_schedule_same_day_past_time_moves_one_week(self):
        now = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
        self.assertEqual(next_run_at("weekly", "09:30", 0, now),
                         datetime(2026, 12, 14, 9, 30, tzinfo=timezone.utc))

    def test_only_judge_approved_posts_can_be_auto_published(self):
        self.assertTrue(judge_approved_for_auto_publish({"judge_status": "passed"}))
        self.assertFalse(judge_approved_for_auto_publish({"judge_status": "exhausted"}))
        self.assertFalse(judge_approved_for_auto_publish({"judge_status": "rejected"}))
        self.assertFalse(judge_approved_for_auto_publish({"status": "draft"}))
        self.assertFalse(judge_approved_for_auto_publish(None))

    def test_invalid_schedule_is_rejected(self):
        with self.assertRaises(ValueError):
            next_run_at("monthly", "09:30", now=datetime.now(timezone.utc))
        with self.assertRaises(ValueError):
            next_run_at("daily", "25:90", now=datetime.now(timezone.utc))


if __name__ == "__main__":
    unittest.main()
