import unittest
from datetime import datetime, timedelta, timezone

from news_digest import filter_recent_unpublished_items


class WeeklySignalSelectionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)

    def item(self, title, published_at, **extra):
        return {"title": title, "published_at": published_at, **extra}

    def test_keeps_only_recent_unpublished_items(self):
        recent = (self.now - timedelta(days=2)).isoformat()
        old = (self.now - timedelta(days=8)).isoformat()
        items = [
            self.item("recent", recent),
            self.item("old", old),
            self.item("already selected", recent, selected_at="2026-12-12T00:00:00+00:00"),
            self.item("already published", recent, published_at_use="2026-12-12T00:00:00+00:00"),
            self.item("missing date", ""),
            self.item("malformed date", "not-a-date"),
        ]
        self.assertEqual(
            [item["title"] for item in filter_recent_unpublished_items(items, now=self.now)],
            ["recent"],
        )

    def test_sorts_newest_first_and_limits_candidates(self):
        items = [
            self.item("older", (self.now - timedelta(days=3)).isoformat()),
            self.item("newest", (self.now - timedelta(hours=1)).isoformat()),
            self.item("middle", (self.now - timedelta(days=1)).isoformat()),
        ]
        selected = filter_recent_unpublished_items(items, now=self.now, max_items=2)
        self.assertEqual([item["title"] for item in selected], ["newest", "middle"])

    def test_accepts_naive_timestamps_as_utc(self):
        item = self.item("naive", (self.now - timedelta(days=1)).replace(tzinfo=None).isoformat())
        self.assertEqual(filter_recent_unpublished_items([item], now=self.now), [item])

    def test_excludes_items_too_far_in_the_future(self):
        item = self.item("future", (self.now + timedelta(hours=1)).isoformat())
        self.assertEqual(filter_recent_unpublished_items([item], now=self.now), [])


if __name__ == "__main__":
    unittest.main()
