import unittest

from news_research import clean_html, parse_feed, parse_published


class NewsResearchTests(unittest.TestCase):
    def test_parse_rss_and_strip_markup(self):
        feed = """<?xml version="1.0"?><rss version="2.0"><channel><item>
        <title>Python &amp; Go</title><link>https://example.com/post</link>
        <description><![CDATA[<p>Useful <b>release</b> notes</p>]]></description>
        <pubDate>Mon, 07 Dec 2026 10:00:00 GMT</pubDate><guid>post-1</guid>
        </item></channel></rss>"""
        items = parse_feed(feed, "Example", "https://example.com/feed.xml")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Python & Go")
        self.assertEqual(items[0]["summary"], "Useful release notes")
        self.assertEqual(items[0]["url"], "https://example.com/post")
        self.assertEqual(items[0]["source_name"], "Example")
        self.assertTrue(items[0]["item_key"])

    def test_parse_atom_link_and_date(self):
        feed = """<feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <title>Go release</title><link href="https://go.dev/blog/release"/>
        <summary>Runtime updates</summary><updated>2026-12-07T10:00:00Z</updated>
        </entry></feed>"""
        items = parse_feed(feed, "Go Blog", "https://go.dev/blog/feed.atom")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Go release")
        self.assertEqual(items[0]["summary"], "Runtime updates")
        self.assertIn("2026-12-07", items[0]["published_at"])

    def test_duplicate_links_have_the_same_identity_across_sources(self):
        first = """<rss><channel><item><title>Story</title><link>https://example.com/story</link><guid>feed-a</guid></item></channel></rss>"""
        second = """<rss><channel><item><title>Story</title><link>https://example.com/story</link><guid>feed-b</guid></item></channel></rss>"""
        a = parse_feed(first, "Feed A", "https://a.example/feed.xml")[0]
        b = parse_feed(second, "Feed B", "https://b.example/feed.xml")[0]
        self.assertEqual(a["item_key"], b["item_key"])

    def test_invalid_xml_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_feed("<not-xml")

    def test_html_cleanup_and_date_parsing(self):
        self.assertEqual(clean_html("<p>Hello&nbsp;<b>world</b></p>"), "Hello world")
        self.assertEqual(parse_published("not a date"), "")


if __name__ == "__main__":
    unittest.main()
