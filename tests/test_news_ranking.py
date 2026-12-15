import unittest

from news_ranking import is_obvious_reference_page, parse_news_ranking_response


class NewsRankingTests(unittest.TestCase):

    def test_rejects_generic_latest_version_changelog_reference(self):
        self.assertTrue(is_obvious_reference_page({
            "title": "Python: latest version & changelog — patchletter",
        }))

    def test_rejects_generic_blog_index_title(self):
        self.assertTrue(is_obvious_reference_page({
            "title": "Captured Technology - .Net Development - Blog",
        }))

    def test_keeps_specific_release_announcement(self):
        self.assertFalse(is_obvious_reference_page({
            "title": "Announcement: distlib 0.4.5 released on PyPI",
        }))

    def test_keeps_weekly_ecosystem_digest(self):
        self.assertFalse(is_obvious_reference_page({
            "title": "This Week in Package Management: 12 December 2026",
        }))


    def test_parses_zero_based_integer_indices(self):
        self.assertEqual(
            parse_news_ranking_response('{"ranked_indices":[2,0,1]}', 3),
            [2, 0, 1],
        )

    def test_accepts_numeric_strings_and_index_objects(self):
        self.assertEqual(
            parse_news_ranking_response(
                '{"ranked_indices":["1",{"index":0}]}', 3
            ),
            [1, 0],
        )

    def test_accepts_alternate_indices_key(self):
        self.assertEqual(parse_news_ranking_response('{"indices":[0]}', 1), [0])

    def test_normalizes_unambiguous_one_based_ranking(self):
        self.assertEqual(
            parse_news_ranking_response('{"ranked_indices":[3,1,2]}', 3),
            [2, 0, 1],
        )

    def test_accepts_empty_ranking_when_no_story_is_relevant(self):
        self.assertEqual(parse_news_ranking_response('{"ranked_indices":[]}', 2), [])

    def test_rejects_out_of_range_ranking(self):
        with self.assertRaisesRegex(ValueError, "no valid candidate indices"):
            parse_news_ranking_response('{"ranked_indices":[99]}', 2)

    def test_empty_news_reason_identifies_ai_editor_rejection(self):
        from news_ranking import build_empty_news_reason

        message = build_empty_news_reason(
            collected_count=42, unused_count=20, recent_count=12,
            candidate_count=12, ranked_count=0, ai_ranked=True,
        )
        self.assertIn("AI editor reviewed 12 recent candidates", message)
        self.assertIn("42 collected · 20 unused · 12 within 30 days · 12 reviewed · 0 selected", message)

    def test_empty_news_reason_identifies_already_used_stories(self):
        from news_ranking import build_empty_news_reason

        message = build_empty_news_reason(
            collected_count=8, unused_count=0, recent_count=0,
            candidate_count=0, ranked_count=0, ai_ranked=False,
        )
        self.assertIn("All 8 collected stories were already selected or published", message)

    def test_empty_news_reason_identifies_stale_stories(self):
        from news_ranking import build_empty_news_reason

        message = build_empty_news_reason(
            collected_count=10, unused_count=6, recent_count=0,
            candidate_count=0, ranked_count=0, ai_ranked=False,
        )
        self.assertIn("All 6 unused stories are older than the 30-day freshness window", message)

    def test_empty_news_reason_identifies_empty_feeds_and_ranking_failure(self):
        from news_ranking import build_empty_news_reason

        message = build_empty_news_reason(
            collected_count=0, unused_count=0, recent_count=0,
            candidate_count=0, ranked_count=0, ai_ranked=False,
            ranking_error="TimeoutError",
        )
        self.assertIn("Tavily returned no usable stories for the configured news searches", message)
        self.assertIn("Relevance ranking unavailable: TimeoutError", message)

    def test_rejects_non_json_and_trailing_content(self):
        with self.assertRaisesRegex(ValueError, "did not return a JSON object"):
            parse_news_ranking_response("No JSON here", 2)
        with self.assertRaisesRegex(ValueError, "trailing content"):
            parse_news_ranking_response('{"ranked_indices":[0]} extra', 2)


if __name__ == "__main__":
    unittest.main()
