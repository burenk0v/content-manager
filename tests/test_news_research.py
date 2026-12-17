import unittest
from unittest.mock import AsyncMock, patch

from news_research import (
    canonical_article_url,
    clean_html,
    extract_article_content,
    is_article_candidate,
    search_news,
)


class NewsDiscoveryTests(unittest.TestCase):
    def test_canonical_url_removes_tracking_parameters_and_fragment(self):
        self.assertEqual(
            canonical_article_url("https://EXAMPLE.com/story/?utm_source=search&fbclid=abc#top"),
            "https://example.com/story",
        )

    def test_clean_html_removes_markup_and_entities(self):
        self.assertEqual(clean_html("<p>Hello&nbsp;<b>world</b></p>"), "Hello world")

    def test_extract_article_body_and_skip_page_chrome(self):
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

    def test_reject_page_without_a_sufficient_article_body(self):
        with self.assertRaisesRegex(ValueError, "No readable article body"):
            extract_article_content("<html><body><nav>Navigation only</nav></body></html>")




class ArticleCandidateValidationTests(unittest.TestCase):
    def test_rejects_homepage(self):
        accepted, reason = is_article_candidate({
            "title": "Welcome to Python.org", "url": "https://python.org/",
        })
        self.assertFalse(accepted)
        self.assertIn("homepage", reason)

    def test_rejects_blog_landing_page(self):
        accepted, reason = is_article_candidate({
            "title": "Blog | Python Insider", "url": "https://blog.python.org/",
        })
        self.assertFalse(accepted)
        self.assertIn("index", reason)

    def test_rejects_year_archive(self):
        accepted, reason = is_article_candidate({
            "title": "2026 Posts", "url": "https://blog.example.com/2026/",
        })
        self.assertFalse(accepted)
        self.assertIn("archive", reason)

    def test_keeps_specific_article_url_and_title(self):
        accepted, reason = is_article_candidate({
            "title": "Python 3.14 improves annotation support",
            "url": "https://blog.python.org/2026/12/python-314-annotations.html",
        })
        self.assertTrue(accepted)
        self.assertEqual(reason, "")


class AsyncNewsDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_snake_and_gopher_runs_separate_python_and_go_searches(self):
        python_results = [{
            "title": "Python release announcement",
            "url": "https://python.org/blog/release",
            "content": "A useful Python release excerpt.",
            "published_date": "2026-12-13",
        }]
        go_results = [{
            "title": "Go toolchain update",
            "url": "https://go.dev/blog/toolchain",
            "content": "A useful Go excerpt.",
            "published_date": "2026-12-12",
        }]
        with patch("news_research._tavily_search", new_callable=AsyncMock) as search:
            search.side_effect = [python_results, go_results]
            with patch("news_research.fetch_article_excerpt", new_callable=AsyncMock) as fetch:
                fetch.side_effect = [
                    {"title": "Python release announcement", "text": "x" * 500, "url": python_results[0]["url"], "extraction_method": "semantic HTML", "character_count": 500},
                    {"title": "Go toolchain update", "text": "y" * 500, "url": go_results[0]["url"], "extraction_method": "semantic HTML", "character_count": 500},
                ]
                items, errors = await search_news("tvly-test-key", "snakeandgopher")

        self.assertEqual(search.await_count, 2)
        self.assertEqual(
            [call.kwargs.get("time_range") for call in search.await_args_list],
            ["week", "week"],
        )
        self.assertEqual(errors, [])
        self.assertEqual({item["discovery_query"] for item in items}, {"Python", "Go"})
        self.assertEqual(items[0]["source_name"], "python.org")
        self.assertTrue(all(item["item_key"] for item in items))

    async def test_duplicate_urls_are_merged(self):
        same_url_a = {
            "title": "Python performance update",
            "url": "https://example.com/story?utm_source=a",
            "content": "Short excerpt",
            "published_date": "2026-12-13",
        }
        same_url_b = {
            "title": "Python performance update",
            "url": "https://example.com/story?utm_source=b",
            "content": "A longer and more useful excerpt from the same story.",
            "published_date": "2026-12-13",
        }
        with patch("news_research._tavily_search", new_callable=AsyncMock) as search:
            search.side_effect = [[same_url_a], [same_url_b]]
            with patch("news_research.fetch_article_excerpt", new_callable=AsyncMock) as fetch:
                fetch.return_value = {"title": "Python performance update", "text": "article " * 100, "url": "https://example.com/story", "extraction_method": "semantic HTML", "character_count": 800}
                items, errors = await search_news("tvly-test-key", "snakeandgopher")

        self.assertEqual(errors, [])
        self.assertEqual(len(items), 1)
        self.assertIn("longer", items[0]["summary"])

    async def test_partial_query_failure_keeps_successful_results_and_diagnostic(self):
        result = [{
            "title": "Python release announcement",
            "url": "https://python.org/blog/release",
            "content": "Release excerpt",
            "published_date": "2026-12-13",
        }]
        with patch("news_research._tavily_search", new_callable=AsyncMock) as search:
            search.side_effect = [result, ValueError("HTTP 429: rate limit")]
            with patch("news_research.fetch_article_excerpt", new_callable=AsyncMock) as fetch:
                fetch.return_value = {"title": "Python release announcement", "text": "article " * 100, "url": result[0]["url"], "extraction_method": "semantic HTML", "character_count": 800}
                items, errors = await search_news("tvly-test-key", "snakeandgopher")

        self.assertEqual(len(items), 1)
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["source"], "Go search")
        self.assertIn("429", errors[0]["error"])


    async def test_rejects_candidates_without_readable_article_bodies(self):
        result = [{
            "title": "Python security update",
            "url": "https://example.com/security/python-update",
            "content": "A search snippet that is not a full article.",
            "published_date": "2026-12-13",
        }]
        with patch("news_research._tavily_search", new_callable=AsyncMock) as search:
            search.side_effect = [result, []]
            with patch("news_research.fetch_article_excerpt", new_callable=AsyncMock) as fetch:
                fetch.side_effect = ValueError("No readable article body was found")
                items, errors = await search_news("tvly-test-key", "snakeandgopher")

        self.assertEqual(items, [])
        self.assertEqual(errors[0]["source"], "Article validation")
        self.assertIn("no readable article pages remained", errors[0]["error"])

    async def test_api_key_is_required(self):
        with self.assertRaisesRegex(ValueError, "Tavily Search API key"):
            await search_news("", "snakeandgopher")


if __name__ == "__main__":
    unittest.main()
