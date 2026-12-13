"""RSS/Atom collection helpers for the local News Research workflow."""
import asyncio
import hashlib
import difflib
import json
import html
import ipaddress
import re
import socket
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlparse, urljoin, urlunparse, parse_qsl, urlencode

import aiohttp


DEFAULT_FEEDS = {
    "pyqa": [
        {"name": "Python Blog", "url": "https://blog.python.org/rss.xml"},
        {"name": "Real Python", "url": "https://realpython.com/atom.xml"},
        {"name": "InfoQ Software Testing", "url": "https://feed.infoq.com/software_testing/news/"},
    ],
    "snakeandgopher": [
        {"name": "Python Insider", "url": "https://blog.python.org/rss.xml"},
        {"name": "Python Software Foundation", "url": "https://pyfound.blogspot.com/feeds/posts/default"},
        {"name": "Real Python", "url": "https://realpython.com/atom.xml"},
        {"name": "PyCoder's Weekly", "url": "https://pycoders.com/feed"},
        {"name": "Go Blog", "url": "https://go.dev/blog/feed.atom"},
        {"name": "InfoQ Development", "url": "https://feed.infoq.com/development/"},
        {"name": "GitHub Blog", "url": "https://github.blog/all.atom"},
        {"name": "Hacker News · Python", "url": "https://hn.algolia.com/api/v1/search_by_date?query=python&tags=story&hitsPerPage=100"},
        {"name": "Hacker News · Go", "url": "https://hn.algolia.com/api/v1/search_by_date?query=golang&tags=story&hitsPerPage=100"},
    ],
}


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"script", "style", "noscript", "svg"}:
            self.skip_depth += 1

    def handle_endtag(self, tag):
        if tag.lower() in {"script", "style", "noscript", "svg"} and self.skip_depth:
            self.skip_depth -= 1

    def handle_data(self, data):
        if self.skip_depth:
            return
        value = " ".join(data.split())
        if value:
            self.parts.append(value)


def clean_html(value, limit=2400):
    parser = _TextExtractor()
    try:
        parser.feed(value or "")
        text = " ".join(parser.parts)
    except Exception:
        text = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()[:limit]


def _local_name(tag):
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(element, names):
    for child in element.iter():
        if _local_name(child.tag) in names:
            value = "".join(child.itertext()).strip()
            if value:
                return value
    return ""


def _link(element):
    for child in element:
        if _local_name(child.tag) == "link":
            href = child.attrib.get("href")
            if href and child.attrib.get("rel", "alternate") in {"alternate", ""}:
                return href.strip()
            if child.text and child.text.strip():
                return child.text.strip()
    return ""


def parse_published(value):
    if not value:
        return ""
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return ""
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def canonical_article_url(url):
    """Normalize tracking parameters and fragments for stable cross-feed deduplication."""
    parsed = urlparse((url or "").strip())
    if not parsed.scheme or not parsed.netloc:
        return (url or "").strip().rstrip("/")
    tracking_prefixes = ("utm_", "mc_", "pk_")
    tracking_names = {"fbclid", "gclid", "ref", "source"}
    query = sorted(
        (key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in {"fbclid", "gclid"}
        and not key.lower().startswith(tracking_prefixes)
    )
    normalized = parsed._replace(
        scheme=parsed.scheme.lower(),
        netloc=parsed.netloc.lower(),
        path=parsed.path.rstrip("/") or "/",
        query=urlencode(query, doseq=True),
        fragment="",
    )
    return urlunparse(normalized)


def parse_feed(xml_text, source_name="", source_url=""):
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as original_error:
        # Recover common publisher mistakes: unescaped ampersands and illegal
        # XML 1.0 control characters in titles/descriptions.
        repaired = re.sub(
            r"&(?!#(?:[0-9]+|x[0-9a-fA-F]+);|amp;|lt;|gt;|quot;|apos;)",
            "&amp;",
            xml_text,
        )
        repaired = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", "", repaired)
        try:
            root = ET.fromstring(repaired)
        except ET.ParseError as repair_error:
            line, column = repair_error.position
            raise ValueError(
                "The feed is not valid RSS/Atom XML "
                f"(line {line}, column {column}; {repair_error}). "
                f"Initial parse error: {original_error}."
            ) from repair_error

    entries = [node for node in root.iter() if _local_name(node.tag) in {"item", "entry"}]
    result = []
    for entry in entries[:30]:
        title = _child_text(entry, {"title"})
        link = _link(entry) or _child_text(entry, {"link"})
        summary = _child_text(entry, {"encoded", "description", "summary", "content"})
        full_content = ""
        for child in entry.iter():
            if child is not entry and _local_name(child.tag) in {"encoded", "content"}:
                candidate = clean_html("".join(child.itertext()), limit=24000)
                if len(candidate) > len(full_content):
                    full_content = candidate
        if len(full_content) < 1200:
            full_content = ""
        published = _child_text(entry, {"pubdate", "published", "updated", "date", "created"})
        if not title or not link:
            continue
        link = html.unescape(link.strip())
        if not link.startswith(("https://", "http://")):
            continue
        identity = _child_text(entry, {"guid", "id"}) or link
        result.append({
            "title": clean_html(title, 300),
            "url": link,
            "summary": clean_html(summary),
            "full_content": full_content,
            "published_at": parse_published(published),
            "source_name": source_name or source_url,
            "source_url": source_url,
            "guid": identity[:500],
            "item_key": hashlib.sha256(canonical_article_url(link).encode("utf-8")).hexdigest(),
        })
    return result


def parse_hn_algolia(payload, source_name="", source_url=""):
    """Normalize public Hacker News Search API results into feed items."""
    try:
        document = json.loads(payload)
    except (TypeError, ValueError) as error:
        raise ValueError("Hacker News search returned invalid JSON.") from error
    hits = document.get("hits") if isinstance(document, dict) else None
    if not isinstance(hits, list):
        raise ValueError("Hacker News search response did not contain a hits list.")

    result = []
    for hit in hits[:100]:
        if not isinstance(hit, dict):
            continue
        title = clean_html(hit.get("title") or hit.get("story_title") or "", 300)
        item_id = hit.get("objectID") or hit.get("story_id")
        if not title or not item_id:
            continue
        article_url = (hit.get("url") or "").strip()
        discussion_url = f"https://news.ycombinator.com/item?id={item_id}"
        url = article_url if article_url.startswith(("https://", "http://")) else discussion_url
        story_text = clean_html(hit.get("story_text") or "", 2400)
        points = hit.get("points")
        comments = hit.get("num_comments")
        metadata = []
        if isinstance(points, int):
            metadata.append(f"{points} points")
        if isinstance(comments, int):
            metadata.append(f"{comments} comments")
        summary = story_text or (
            "Hacker News discussion" + (f" · {', '.join(metadata)}" if metadata else "")
        )
        result.append({
            "title": title,
            "url": url,
            "discussion_url": discussion_url,
            "summary": summary,
            "full_content": "",
            "published_at": parse_published(hit.get("created_at") or ""),
            "source_name": source_name or "Hacker News",
            "source_url": source_url,
            "guid": str(item_id)[:500],
            "item_key": hashlib.sha256(canonical_article_url(url).encode("utf-8")).hexdigest(),
        })
    return result


async def validate_feed_url(url):
    parsed = urlparse((url or "").strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Use a public HTTPS RSS/Atom URL without embedded credentials.")
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise ValueError("Local and private network feed URLs are not allowed.")
    try:
        literal = ipaddress.ip_address(host)
        addresses = [literal]
    except ValueError:
        try:
            loop = asyncio.get_running_loop()
            records = await loop.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
            addresses = [ipaddress.ip_address(record[4][0]) for record in records]
        except (OSError, ValueError):
            raise ValueError("The feed host could not be resolved.") from None
    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("Feed URLs must resolve only to public IP addresses.")
    return parsed.geturl()


class _FeedDiscovery(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "link":
            return
        values = {key.lower(): value for key, value in attrs}
        rel = (values.get("rel") or "").lower().split()
        media_type = (values.get("type") or "").lower()
        href = values.get("href")
        if href and "alternate" in rel and any(
            marker in media_type for marker in ("rss", "atom", "xml")
        ):
            self.links.append(href)


def discover_feed_url(html_text, page_url):
    parser = _FeedDiscovery()
    try:
        parser.feed(html_text[:200_000])
    except Exception:
        return ""
    for href in parser.links:
        candidate = urljoin(page_url, href)
        parsed = urlparse(candidate)
        if parsed.scheme == "https" and parsed.hostname:
            return candidate
    return ""


async def _read_limited_body(response, max_bytes):
    """Read a complete streamed response while enforcing a hard size limit."""
    body = bytearray()
    async for chunk in response.content.iter_chunked(64 * 1024):
        if len(body) + len(chunk) > max_bytes:
            raise ValueError(
                f"The response exceeds the {max_bytes // 1_000_000} MB safety limit."
            )
        body.extend(chunk)
    return bytes(body)


async def _read_public_url(session, url, *, max_bytes, timeout, resource_label="resource"):
    """Fetch with validated, manually-followed redirects to prevent SSRF."""
    current = await validate_feed_url(url)
    for redirect_count in range(4):
        async with session.get(
            current, timeout=timeout, allow_redirects=False
        ) as response:
            if response.status in {301, 302, 303, 307, 308}:
                location = response.headers.get("Location")
                if not location:
                    raise ValueError(f"Server returned HTTP {response.status} without a redirect target.")
                if redirect_count == 3:
                    raise ValueError("Too many redirects while fetching the feed.")
                current = await validate_feed_url(urljoin(current, location))
                continue
            if response.status != 200:
                raise ValueError(
                    f"{resource_label.capitalize()} returned HTTP {response.status} "
                    f"({response.headers.get('Content-Type', 'unknown content type')})."
                )
            # Stream until EOF: read(n) may return before the full body arrives.
            body = await _read_limited_body(response, max_bytes)
            charset = response.charset or "utf-8"
            content_type = response.headers.get("Content-Type", "").lower()
            try:
                decoded = body.decode(charset, errors="replace")
            except LookupError:
                decoded = body.decode("utf-8", errors="replace")
            return decoded, current, content_type
    raise ValueError("Could not fetch the feed.")


async def fetch_feed(session, source):
    url = await validate_feed_url(source.get("url", ""))
    timeout = aiohttp.ClientTimeout(total=25, connect=10, sock_read=15)
    last_error = None
    for attempt in range(2):
        try:
            body, final_url, content_type = await _read_public_url(
                session, url, max_bytes=2_000_000, timeout=timeout, resource_label="feed"
            )
            if urlparse(final_url).hostname == "hn.algolia.com":
                items = parse_hn_algolia(
                    body, source.get("name") or "Hacker News", final_url
                )
            else:
                try:
                    items = parse_feed(body, source.get("name") or urlparse(final_url).netloc, final_url)
                except ValueError as parse_error:
                    # Some publishers expose an HTML landing page with an advertised
                    # RSS/Atom URL instead of serving the feed at the supplied URL.
                    discovered = discover_feed_url(body, final_url) if (
                        "html" in content_type or "<html" in body[:1000].lower()
                    ) else ""
                    if not discovered:
                        # A truncated response can still look like a completed HTTP
                        # response to the client. Retry malformed XML once before
                        # reporting it as a persistent publisher/feed problem.
                        if "not valid RSS/Atom XML" in str(parse_error) and attempt == 0:
                            await asyncio.sleep(1.0)
                            continue
                        preview = re.sub(r"\s+", " ", body[:160]).strip()
                        tail = re.sub(r"\\s+", " ", body[-160:]).strip()
                        preview = "".join(char for char in preview if char.isprintable())[:120]
                        tail = "".join(char for char in tail if char.isprintable())[:120]
                        body_length = len(body)
                        detail = (
                            f" (response: {body_length} chars; tail: {tail or '[empty]'}; "
                            f"{content_type or 'unknown content type'}"
                        )
                        if preview:
                            detail += f"; start: {preview}"
                        detail += ")"
                        raise ValueError(str(parse_error) + detail) from parse_error
                    body, final_url, content_type = await _read_public_url(
                        session, discovered, max_bytes=2_000_000, timeout=timeout, resource_label="discovered feed"
                    )
                    items = parse_feed(
                        body, source.get("name") or urlparse(final_url).netloc, final_url
                    )
            if not items:
                raise ValueError(
                    f"No RSS/Atom entries found ({content_type or 'unknown content type'})."
                )
            return items
        except (aiohttp.ClientError, asyncio.TimeoutError) as error:
            last_error = error
            if attempt == 0:
                await asyncio.sleep(1.0)
                continue
            if isinstance(error, asyncio.TimeoutError):
                # The official Python releases feed is hosted separately from
                # the Python Insider blog and can keep useful release news
                # flowing when blog.python.org is unreachable from this host.
                if urlparse(url).hostname == "blog.python.org":
                    fallback_url = "https://www.python.org/downloads/feed.rss"
                    fallback_timeout = aiohttp.ClientTimeout(
                        total=12, connect=5, sock_read=8
                    )
                    try:
                        fallback_body, fallback_final_url, _ = await _read_public_url(
                            session, fallback_url, max_bytes=2_000_000,
                            timeout=fallback_timeout, resource_label="Python releases fallback"
                        )
                        fallback_items = parse_feed(
                            fallback_body, "Python Releases (fallback)", fallback_final_url
                        )
                        if fallback_items:
                            return fallback_items
                    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
                        pass
                raise ValueError("Connection timed out after retrying (25 seconds per attempt).") from error
            raise ValueError(f"Network error after retrying: {type(error).__name__}: {error}") from error
    raise ValueError(f"Could not fetch feed: {last_error}")




async def collect_news(sources):
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; ContentManager-NewsResearch/1.0; +RSS reader)",
        "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml, */*;q=0.8",
        "Accept-Language": "en-US,en;q=0.8",
    }
    connector = aiohttp.TCPConnector(limit=8)
    results, errors = [], []
    async with aiohttp.ClientSession(headers=headers, connector=connector) as session:
        tasks = [fetch_feed(session, source) for source in sources if source.get("enabled", True)]
        outcomes = await asyncio.gather(*tasks, return_exceptions=True)
    for source, outcome in zip([s for s in sources if s.get("enabled", True)], outcomes):
        if isinstance(outcome, Exception):
            errors.append({"source": source.get("name") or source.get("url", "RSS"), "error": str(outcome)[:500]})
        else:
            results.extend(outcome)
    unique = {}
    for item in results:
        unique.setdefault(item["item_key"], item)
    items = sorted(
        unique.values(),
        key=lambda item: item.get("published_at") or "",
        reverse=True,
    )
    deduplicated = []
    for item in items:
        normalized_title = re.sub(r"[^a-z0-9]+", " ", item.get("title", "").lower()).strip()
        duplicate = next(
            (
                existing for existing in deduplicated
                if normalized_title
                and difflib.SequenceMatcher(
                    None,
                    normalized_title,
                    re.sub(r"[^a-z0-9]+", " ", existing.get("title", "").lower()).strip(),
                ).ratio() >= 0.94
            ),
            None,
        )
        if duplicate:
            alternate_sources = set(duplicate.get("also_seen_in", []))
            alternate_sources.add(item.get("source_name", ""))
            duplicate["also_seen_in"] = sorted(value for value in alternate_sources if value)
            if len(item.get("summary", "")) > len(duplicate.get("summary", "")):
                duplicate["summary"] = item["summary"]
        else:
            deduplicated.append(item)
    return deduplicated[:80], errors



ARTICLE_MIN_TEXT_CHARS = 350
ARTICLE_MAX_TEXT_CHARS = 24000
_ARTICLE_SKIP_TAGS = {
    "aside", "button", "footer", "form", "header", "iframe", "nav",
    "noscript", "script", "style", "svg", "template",
}
_ARTICLE_SKIP_HINTS = {
    "advert", "breadcrumb", "cookie", "footer", "header", "menu",
    "nav", "newsletter", "promo", "recommend", "related", "share",
    "sidebar", "social", "subscribe", "toolbar",
}
_ARTICLE_BODY_HINTS = {
    "article-body", "article-content", "article__body", "article__content",
    "entry-content", "post-content", "post-body", "story-body",
    "story-content", "content-body", "prose",
}


class _ArticleHTMLParser(HTMLParser):
    """Build a small HTML tree and collect metadata/JSON-LD for article extraction."""

    VOID_TAGS = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = {"tag": "document", "attrs": {}, "children": []}
        self.stack = [self.root]
        self.metadata = {}
        self.json_ld = []
        self._json_ld_depth = 0
        self._json_ld_parts = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        values = {key.lower(): value or "" for key, value in attrs}
        if self._json_ld_depth:
            if tag == "script":
                self._json_ld_depth += 1
            return
        if tag == "script" and "ld+json" in values.get("type", "").lower():
            self._json_ld_depth = 1
            self._json_ld_parts = []
            return
        if tag == "meta":
            key = (values.get("property") or values.get("name") or values.get("itemprop") or "").lower()
            value = values.get("content", "").strip()
            if key and value:
                self.metadata[key] = value
        node = {"tag": tag, "attrs": values, "children": []}
        self.stack[-1]["children"].append(node)
        if tag not in self.VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.lower() not in self.VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self._json_ld_depth:
            if tag == "script":
                self._json_ld_depth -= 1
                if self._json_ld_depth == 0:
                    self.json_ld.append("".join(self._json_ld_parts))
                    self._json_ld_parts = []
            return
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index]["tag"] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        if self._json_ld_depth:
            self._json_ld_parts.append(data)
            return
        if data and data.strip():
            self.stack[-1]["children"].append(data)


def _node_text(node):
    parts = []

    def walk(current):
        if isinstance(current, str):
            value = " ".join(current.split())
            if value:
                parts.append(value)
            return
        tag = current["tag"]
        attrs = current["attrs"]
        if tag in _ARTICLE_SKIP_TAGS:
            return
        hints = " ".join((attrs.get("id", ""), attrs.get("class", ""))).lower()
        if any(hint in hints for hint in _ARTICLE_SKIP_HINTS):
            return
        if tag in {"p", "div", "section", "article", "h1", "h2", "h3", "h4", "li", "blockquote", "pre", "br"}:
            if parts and parts[-1] != "\n":
                parts.append("\n")
        for child in current["children"]:
            walk(child)
        if tag in {"p", "div", "section", "article", "h1", "h2", "h3", "h4", "li", "blockquote", "pre"}:
            if parts and parts[-1] != "\n":
                parts.append("\n")

    walk(node)
    lines = []
    for part in parts:
        if part == "\n":
            if lines and lines[-1] != "":
                lines.append("")
        else:
            lines.append(part)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _article_nodes(root):
    found = []

    def walk(node):
        if isinstance(node, str):
            return
        attrs = node["attrs"]
        tag = node["tag"]
        identity = (attrs.get("id", "") + " " + attrs.get("class", "")).lower()
        tokens = set(re.findall(r"[a-z0-9_-]+", identity))
        score = 0
        if tag == "article":
            score += 100
        if tag == "main" or attrs.get("role") == "main":
            score += 60
        if attrs.get("itemprop", "").lower() == "articlebody":
            score += 140
        if tokens & _ARTICLE_BODY_HINTS:
            score += 130
        if "content" in tokens or "article" in tokens or "post" in tokens:
            score += 20
        if score:
            text = _node_text(node)
            if len(text) >= ARTICLE_MIN_TEXT_CHARS:
                found.append((score, len(text), text))
        if tag not in _ARTICLE_SKIP_TAGS:
            for child in node["children"]:
                walk(child)

    walk(root)
    return found


def _fallback_article_nodes(root):
    """Find a substantial paragraph-rich container when publishers omit semantic markup."""
    found = []

    def walk_nodes(node):
        for child in node["children"]:
            if isinstance(child, str):
                continue
            yield child
            yield from walk_nodes(child)

    def walk(node):
        if isinstance(node, str):
            return
        tag = node["tag"]
        if tag in _ARTICLE_SKIP_TAGS:
            return
        attrs = node["attrs"]
        hints = " ".join((attrs.get("id", ""), attrs.get("class", ""))).lower()
        if any(hint in hints for hint in _ARTICLE_SKIP_HINTS):
            return
        if tag in {"div", "section", "body"}:
            text = _node_text(node)
            paragraph_count = sum(1 for child in walk_nodes(node) if child["tag"] == "p")
            if len(text) >= ARTICLE_MIN_TEXT_CHARS and paragraph_count >= 2:
                score = paragraph_count * 10 + min(len(text) // 100, 100)
                found.append((score, len(text), text))
        for child in node["children"]:
            walk(child)

    walk(root)
    found.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return found


def _article_body_from_json_ld(documents):
    def visit(value):
        if isinstance(value, dict):
            body = value.get("articleBody")
            if isinstance(body, str) and len(body.strip()) >= ARTICLE_MIN_TEXT_CHARS:
                return body.strip(), str(value.get("headline") or "")
            for child in value.values():
                found = visit(child)
                if found:
                    return found
        elif isinstance(value, list):
            for child in value:
                found = visit(child)
                if found:
                    return found
        return None

    for raw in documents:
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            continue
        found = visit(parsed)
        if found:
            return found
    return "", ""


def extract_article_content(html_text):
    """Extract the article body, not the page's navigation or surrounding chrome."""
    parser = _ArticleHTMLParser()
    try:
        parser.feed(html_text or "")
        parser.close()
    except Exception as error:
        raise ValueError("The article HTML could not be parsed.") from error

    json_body, json_title = _article_body_from_json_ld(parser.json_ld)
    candidates = _article_nodes(parser.root)
    extraction_method = "semantic HTML"
    if not candidates:
        candidates = _fallback_article_nodes(parser.root)
        extraction_method = "heuristic HTML"
    if candidates:
        # Prefer semantic article containers, then the most complete body at that level.
        candidates.sort(key=lambda item: (item[0], min(item[1], ARTICLE_MAX_TEXT_CHARS)), reverse=True)
        body = candidates[0][2]
        method = extraction_method
    elif json_body:
        body = clean_html(json_body, limit=ARTICLE_MAX_TEXT_CHARS)
        method = "JSON-LD articleBody"
    else:
        raise ValueError("No readable article body was found (no article/main/content container).")

    body = re.sub(r"[ \t]+\n", "\n", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    if len(body) < ARTICLE_MIN_TEXT_CHARS:
        raise ValueError(
            f"The extracted article body is too short ({len(body)} characters; "
            f"at least {ARTICLE_MIN_TEXT_CHARS} are required)."
        )
    title = (
        parser.metadata.get("og:title")
        or parser.metadata.get("twitter:title")
        or json_title
    )
    if not title:
        title_nodes = []

        def find_headings(node):
            if isinstance(node, str):
                return
            if node["tag"] == "h1":
                value = _node_text(node)
                if value:
                    title_nodes.append(value)
            for child in node["children"]:
                find_headings(child)

        find_headings(parser.root)
        title = title_nodes[0] if title_nodes else ""
    return {
        "title": clean_html(title, limit=300),
        "text": body[:ARTICLE_MAX_TEXT_CHARS],
        "extraction_method": method,
        "character_count": min(len(body), ARTICLE_MAX_TEXT_CHARS),
    }


async def fetch_article_excerpt(url):
    """Fetch and extract the main article body from a validated public HTTPS page."""
    timeout = aiohttp.ClientTimeout(total=35, connect=12, sock_read=20)
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; ContentManager-NewsResearch/1.0; +article reader)",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.8",
    }
    async with aiohttp.ClientSession(headers=headers) as session:
        body, final_url, content_type = await _read_public_url(
            session, url, max_bytes=2_000_000, timeout=timeout, resource_label="article page"
        )
    if "html" not in content_type and "<html" not in body[:1000].lower():
        raise ValueError(f"The source URL did not return an HTML article ({content_type or 'unknown content type'}).")
    article = extract_article_content(body)
    article["url"] = final_url
    return article
