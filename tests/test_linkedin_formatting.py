import unittest

from linkedin_formatting import linkedin_plain_text


class LinkedInFormattingTests(unittest.TestCase):
    def test_bold_and_italic_are_rendered_as_unicode(self):
        self.assertEqual(
            linkedin_plain_text("**Python Development** and *Important*"),
            "𝗣𝘆𝘁𝗵𝗼𝗻 𝗗𝗲𝘃𝗲𝗹𝗼𝗽𝗺𝗲𝗻𝘁 and 𝘐𝘮𝘱𝘰𝘳𝘵𝘢𝘯𝘵",
        )

    def test_heading_and_bullets_keep_visual_structure(self):
        self.assertEqual(
            linkedin_plain_text("# Engineering Update\n\n- First item\n- **Second item**"),
            "𝗘𝗻𝗴𝗶𝗻𝗲𝗲𝗿𝗶𝗻𝗴 𝗨𝗽𝗱𝗮𝘁𝗲\n\n• First item\n• 𝗦𝗲𝗰𝗼𝗻𝗱 𝗶𝘁𝗲𝗺",
        )

    def test_code_is_not_stylized(self):
        tick = chr(96)
        source = "Use **bold** and " + tick + "print('Hello')" + tick + ".\n\n"
        source += tick * 3 + "python\nprint('Python')\n" + tick * 3
        self.assertEqual(
            linkedin_plain_text(source),
            "Use 𝗯𝗼𝗹𝗱 and print('Hello').\n\nprint('Python')",
        )

    def test_hashtags_and_links_are_preserved(self):
        source = "Read [the release notes](https://example.com/release).\n\n#Python #Golang"
        self.assertEqual(
            linkedin_plain_text(source),
            "Read the release notes (https://example.com/release).\n\n#Python #Golang",
        )

    def test_combined_bold_italic(self):
        self.assertEqual(linkedin_plain_text("***Python***"), "𝙋𝙮𝙩𝙝𝙤𝙣")


if __name__ == "__main__":
    unittest.main()
