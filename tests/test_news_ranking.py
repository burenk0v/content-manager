import unittest

from news_ranking import parse_news_ranking_response


class NewsRankingTests(unittest.TestCase):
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

    def test_rejects_empty_or_out_of_range_ranking(self):
        with self.assertRaisesRegex(ValueError, "no valid candidate indices"):
            parse_news_ranking_response('{"ranked_indices":[]}', 2)
        with self.assertRaisesRegex(ValueError, "no valid candidate indices"):
            parse_news_ranking_response('{"ranked_indices":[99]}', 2)

    def test_rejects_non_json_and_trailing_content(self):
        with self.assertRaisesRegex(ValueError, "did not return a JSON object"):
            parse_news_ranking_response("No JSON here", 2)
        with self.assertRaisesRegex(ValueError, "trailing content"):
            parse_news_ranking_response('{"ranked_indices":[0]} extra', 2)


if __name__ == "__main__":
    unittest.main()
