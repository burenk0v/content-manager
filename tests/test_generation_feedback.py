import unittest

from generation_feedback import build_regeneration_prompt


class RegenerationPromptTests(unittest.TestCase):
    def test_preserves_previous_draft_and_limits_changes_to_blockers(self):
        prompt = build_regeneration_prompt(
            "Write one concise Telegram post.",
            "Correct introduction.\n\nCorrect example.",
            "The version number in the second paragraph is incorrect.",
        )
        self.assertIn("Correct introduction.", prompt)
        self.assertIn("Correct example.", prompt)
        self.assertIn("targeted correction, not a fresh rewrite", prompt)
        self.assertIn("version number", prompt)
        self.assertIn("LATEST UNRESOLVED JUDGE FEEDBACK", prompt)

    def test_without_feedback_keeps_base_prompt(self):
        self.assertEqual(
            build_regeneration_prompt("Base prompt", "Previous draft", ""),
            "Base prompt",
        )


if __name__ == "__main__":
    unittest.main()
