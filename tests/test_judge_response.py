import unittest

from judge_response import parse_judge_response


class JudgeResponseTests(unittest.TestCase):
    def test_parses_valid_pass_response(self):
        result = parse_judge_response(
            '{"verdict":"PASS","score":95,"summary":"Looks good",'
            '"issues":[],"feedback":""}'
        )
        self.assertEqual(result["verdict"], "PASS")
        self.assertEqual(result["score"], 95)

    def test_parses_json_with_leading_text_and_fence(self):
        result = parse_judge_response(
            'Result:\n' + chr(96) * 3 + 'json\n'
            '{"verdict":"PASS","score":90,"summary":"OK","issues":[],"feedback":""}'
            '\n' + chr(96) * 3
        )
        self.assertEqual(result["verdict"], "PASS")

    def test_rejects_extra_data_after_json_object(self):
        with self.assertRaisesRegex(ValueError, "extra content"):
            parse_judge_response(
                '{"verdict":"PASS","score":95,"issues":[],"feedback":""} '
                '{"unexpected":true}'
            )

    def test_rejects_invalid_json(self):
        with self.assertRaisesRegex(ValueError, "invalid JSON"):
            parse_judge_response('{"verdict":"PASS",}')

    def test_rejects_invalid_schema(self):
        with self.assertRaisesRegex(ValueError, "invalid score"):
            parse_judge_response(
                '{"verdict":"PASS","score":true,"issues":[],"feedback":""}'
            )

    def test_reject_without_feedback_uses_issue_suggestions(self):
        result = parse_judge_response(
            '{"verdict":"REJECT","score":60,"issues":['
            '{"description":"Missing facts","suggestion":"Add source facts."}]}'
        )
        self.assertEqual(result["feedback"], "Add source facts.")


if __name__ == "__main__":
    unittest.main()
