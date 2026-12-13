import unittest
from unittest.mock import AsyncMock, patch

from news_research import (
    DEFAULT_FEEDS, clean_html, discover_feed_url, extract_article_content,
    canonical_article_url, fetch_feed, parse_feed, parse_hn_algolia, parse_published, _read_limited_body,
)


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
        self.assertEqual(items[0]["full_content"], "")
        self.assertEqual(items[0]["url"], "https://example.com/post")
        self.assertEqual(items[0]["source_name"], "Example")
        self.assertTrue(items[0]["item_key"])

    def test_canonical_url_removes_tracking_parameters_and_fragment(self):
        self.assertEqual(
            canonical_article_url("https://EXAMPLE.com/story/?utm_source=rss&fbclid=abc#top"),
            "https://example.com/story",
        )

    def test_different_tracking_urls_share_the_same_item_key(self):
        first = """<rss><channel><item><title>Story</title><link>https://example.com/story?utm_source=a</link></item></channel></rss>"""
        second = """<rss><channel><item><title>Story</title><link>https://example.com/story?utm_source=b</link></item></channel></rss>"""
        self.assertEqual(parse_feed(first)[0]["item_key"], parse_feed(second)[0]["item_key"])

    def test_parse_rss_full_content_for_article_fallback(self):
        body = " ".join(f"Full article detail {index} with concrete technical facts and implementation context." for index in range(30))
        feed = f"""<rss><channel><item><title>Full story</title>
        <link>https://example.com/full</link><content:encoded xmlns:content="urn:content">{body}</content:encoded>
        </item></channel></rss>"""
        item = parse_feed(feed)[0]
        self.assertGreater(len(item["full_content"]), 350)
        self.assertIn("Full article detail 19", item["full_content"])

    def test_parse_feed_recovers_unescaped_ampersand_in_xml_text(self):
        feed = """<rss><channel><item><title>Python & Go: what's new</title>
        <link>https://example.com/story</link><description>Tools & libraries</description>
        </item></channel></rss>"""
        item = parse_feed(feed)[0]
        self.assertEqual(item["title"], "Python & Go: what's new")
        self.assertEqual(item["summary"], "Tools & libraries")

    def test_parse_feed_reports_xml_error_location(self):
        with self.assertRaisesRegex(ValueError, r"line \d+, column \d+"):
            parse_feed("<rss><channel><item><title>Broken</channel></rss>")

    def test_parse_hacker_news_algolia_results(self):
        payload = """{
            "hits": [{
                "objectID": "123",
                "title": "Python 3.15 performance improvements",
                "url": "https://example.com/python-315",
                "created_at": "2026-12-12T10:00:00Z",
                "points": 42,
                "num_comments": 18
            }]
        }"""
        items = parse_hn_algolia(
            payload, "Hacker News · Python",
            "https://hn.algolia.com/api/v1/search_by_date?query=python"
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Python 3.15 performance improvements")
        self.assertEqual(items[0]["url"], "https://example.com/python-315")
        self.assertEqual(items[0]["discussion_url"], "https://news.ycombinator.com/item?id=123")
        self.assertIn("42 points", items[0]["summary"])
        self.assertIn("2026-12-12", items[0]["published_at"])

    def test_parse_hacker_news_uses_discussion_url_without_external_link(self):
        payload = """{"hits":[{"objectID":"456","title":"Show HN: Go tool","created_at":"2026-12-12T10:00:00Z"}]}"""
        item = parse_hn_algolia(payload)[0]
        self.assertEqual(item["url"], "https://news.ycombinator.com/item?id=456")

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


    def test_discover_atom_feed_from_html_page(self):
        page = """<html><head><link rel="alternate" type="application/atom+xml"
        title="Feed" href="/atom.xml"></head></html>"""
        self.assertEqual(
            discover_feed_url(page, "https://example.com/blog/"),
            "https://example.com/atom.xml",
        )

    def test_ignore_non_feed_links_and_insecure_discovery(self):
        page = """<link rel="stylesheet" href="/style.css">
        <link rel="alternate" type="application/rss+xml" href="http://example.com/feed.xml">"""
        self.assertEqual(discover_feed_url(page, "https://example.com/"), "")

    def test_empty_feed_is_valid_xml_but_contains_no_items(self):
        self.assertEqual(parse_feed("<rss><channel><title>Empty</title></channel></rss>"), [])


    def test_snake_and_gopher_defaults_cover_python_go_and_general_development(self):
        urls = {source["url"] for source in DEFAULT_FEEDS["snakeandgopher"]}
        self.assertIn("https://realpython.com/atom.xml", urls)
        self.assertIn("https://feed.infoq.com/development/", urls)
        self.assertIn("https://github.blog/all.atom", urls)
        self.assertTrue(any("hn.algolia.com/api/v1/search_by_date" in url for url in urls))
        self.assertFalse(any("hnrss.org" in url for url in urls))

    def test_pyqa_defaults_use_current_testing_news_not_archived_podcast(self):
        sources = DEFAULT_FEEDS["pyqa"]
        self.assertTrue(any(
            source["url"] == "https://feed.infoq.com/software_testing/news/"
            for source in sources
        ))
        self.assertFalse(any("testandcode_feed.xml" in source["url"] for source in sources))


    def test_extract_only_semantic_article_body_and_skip_page_chrome(self):
        body = " ".join(
            f"<p>Important source detail {index}: the project changed its behaviour.</p>"
            for index in range(12)
        )
        page = f"""<html><head><meta property="og:title" content="A real article"></head>
        <body><nav>Navigation and unrelated links</nav>
        <aside>Recommended stories that must not be included</aside>
        <article><h1>Article heading</h1><div class="article-body">{body}</div></article>
        <footer>Subscribe to our newsletter</footer></body></html>"""
        article = extract_article_content(page)
        self.assertEqual(article["title"], "A real article")
        self.assertIn("Important source detail 0", article["text"])
        self.assertIn("Important source detail 11", article["text"])
        self.assertNotIn("Navigation", article["text"])
        self.assertNotIn("Recommended stories", article["text"])
        self.assertNotIn("newsletter", article["text"].lower())
        self.assertEqual(article["extraction_method"], "semantic HTML")

    def test_extract_article_body_from_generic_paragraph_container(self):
        paragraphs = "".join(
            f"<p>Concrete technical detail {index}: a release changes runtime behaviour and documents compatibility.</p>"
            for index in range(8)
        )
        page = f"""<html><body><div id="page"><div class="wrapper">{paragraphs}</div></div></body></html>"""
        article = extract_article_content(page)
        self.assertEqual(article["extraction_method"], "heuristic HTML")
        self.assertIn("Concrete technical detail 0", article["text"])
        self.assertIn("Concrete technical detail 7", article["text"])

    def test_extract_article_body_from_json_ld_when_semantic_markup_is_absent(self):
        body = " ".join(
            f"Detailed report paragraph {index} with concrete technical facts."
            for index in range(10)
        )
        page = f'''<html><head><script type="application/ld+json">
        {{"@type":"NewsArticle","headline":"Structured headline","articleBody":"{body}"}}
        </script></head><body><nav>Site navigation</nav></body></html>'''
        article = extract_article_content(page)
        self.assertEqual(article["title"], "Structured headline")
        self.assertIn("Detailed report paragraph 0", article["text"])
        self.assertEqual(article["extraction_method"], "JSON-LD articleBody")

    def test_reject_page_without_a_sufficient_article_body(self):
        page = "<html><body><nav>Navigation only</nav><main><p>Too short.</p></main></body></html>"
        with self.assertRaisesRegex(ValueError, "No readable article body"):
            extract_article_content(page)

    def test_invalid_xml_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_feed("<not-xml")

    def test_html_cleanup_and_date_parsing(self):
        self.assertEqual(clean_html("<p>Hello&nbsp;<b>world</b></p>"), "Hello world")
        self.assertEqual(parse_published("not a date"), "")



class _ChunkedContent:
    def __init__(self, chunks):
        self.chunks = chunks

    async def iter_chunked(self, size):
        for chunk in self.chunks:
            yield chunk


class _ChunkedResponse:
    def __init__(self, chunks):
        self.content = _ChunkedContent(chunks)


class AsyncNewsResearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_limited_body_consumes_all_response_chunks(self):
        response = _ChunkedResponse([b"<feed><entry>", b"<title>Complete", b"</title></entry></feed>"])
        body = await _read_limited_body(response, max_bytes=1024)
        self.assertEqual(
            body,
            b"<feed><entry><title>Complete</title></entry></feed>",
        )

    async def test_read_limited_body_enforces_limit_across_chunks(self):
        response = _ChunkedResponse([b"1234", b"5678"])
        with self.assertRaisesRegex(ValueError, "safety limit"):
            await _read_limited_body(response, max_bytes=6)

    @patch("news_research.validate_feed_url", new_callable=AsyncMock)
    @patch("news_research._read_public_url", new_callable=AsyncMock)
    async def test_fetch_feed_parses_hacker_news_json(self, read_mock, validate_mock):
        url = "https://hn.algolia.com/api/v1/search_by_date?query=python&tags=story&hitsPerPage=100"
        validate_mock.return_value = url
        read_mock.return_value = (
            '{"hits":[{"objectID":"789","title":"Python tooling update",'
            '"url":"https://example.com/tooling","created_at":"2026-12-12T10:00:00Z"}]}',
            url,
            "application/json",
        )
        items = await fetch_feed(
            object(), {"url": url, "name": "Hacker News · Python"}
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Python tooling update")

    @patch("news_research.validate_feed_url", new_callable=AsyncMock)
    @patch("news_research._read_public_url", new_callable=AsyncMock)
    @patch("news_research.asyncio.sleep", new_callable=AsyncMock)
    async def test_python_blog_timeout_uses_python_releases_fallback(
        self, sleep_mock, read_mock, validate_mock
    ):
        url = "https://blog.python.org/rss.xml"
        fallback_url = "https://www.python.org/downloads/feed.rss"
        fallback_feed = (
            "<rss><channel><item><title>Python 3.15.3 released</title>"
            "<link>https://www.python.org/downloads/release/python-3153/</link>"
            "</item></channel></rss>"
        )
        validate_mock.side_effect = lambda value: asyncio.sleep(0, result=value)
        read_mock.side_effect = [
            asyncio.TimeoutError(),
            asyncio.TimeoutError(),
            (fallback_feed, fallback_url, "application/rss+xml"),
        ]
        items = await fetch_feed(object(), {"url": url, "name": "Python Insider"})
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source_name"], "Python Releases (fallback)")
        self.assertEqual(read_mock.await_count, 3)

    @patch("news_research.validate_feed_url", new_callable=AsyncMock)
    @patch("news_research._read_public_url", new_callable=AsyncMock)
    @patch("news_research.asyncio.sleep", new_callable=AsyncMock)
    async def test_fetch_feed_retries_truncated_xml_once(
        self, sleep_mock, read_mock, validate_mock
    ):
        url = "https://example.com/feed.xml"
        complete_feed = (
            "<rss><channel><item><title>Recovered story</title>"
            "<link>https://example.com/story</link></item></channel></rss>"
        )
        validate_mock.return_value = url
        read_mock.side_effect = [
            ("<rss><channel><item><title>Cut off", url, "application/xml"),
            (complete_feed, url, "application/xml"),
        ]

        items = await fetch_feed(object(), {"url": url, "name": "Example"})

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Recovered story")
        self.assertEqual(read_mock.await_count, 2)
        sleep_mock.assert_awaited_once_with(1.0)


if __name__ == "__main__":
    unittest.main()
