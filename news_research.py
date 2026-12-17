"""Tavily-powered news discovery and safe article extraction."""
import asyncio
import difflib
import hashlib
import html
import ipaddress
import json
import re
import socket
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlparse, urljoin, urlunparse, parse_qsl, urlencode

import aiohttp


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
        if not self.skip_depth:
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


def canonical_article_url(url):
    parsed = urlparse((url or "").strip())
    if not parsed.scheme or not parsed.netloc:
        return (url or "").strip().rstrip("/")
    query = sorted(
        (key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in {"fbclid", "gclid"}
        and not key.lower().startswith(("utm_", "mc_", "pk_"))
    )
    return urlunparse(parsed._replace(
        scheme=parsed.scheme.lower(), netloc=parsed.netloc.lower(),
        path=parsed.path.rstrip("/") or "/", query=urlencode(query, doseq=True),
        fragment="",
    ))


def _published_date(value):
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError):
        return ""


async def validate_public_url(url):
    parsed = urlparse((url or "").strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Only public HTTPS article URLs are allowed.")
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise ValueError("Local and private network URLs are not allowed.")
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            loop = asyncio.get_running_loop()
            records = await loop.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
            addresses = [ipaddress.ip_address(record[4][0]) for record in records]
        except (OSError, ValueError):
            raise ValueError("The article host could not be resolved.") from None
    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("Article URLs must resolve only to public IP addresses.")
    return parsed.geturl()


async def _read_public_url(session, url, *, max_bytes, timeout, resource_label="resource"):
    current = await validate_public_url(url)
    for redirect_count in range(4):
        async with session.get(current, timeout=timeout, allow_redirects=False) as response:
            if response.status in {301, 302, 303, 307, 308}:
                location = response.headers.get("Location")
                if not location:
                    raise ValueError(f"Server returned HTTP {response.status} without a redirect target.")
                if redirect_count == 3:
                    raise ValueError("Too many redirects while fetching the article.")
                current = await validate_public_url(urljoin(current, location))
                continue
            if response.status != 200:
                raise ValueError(
                    f"{resource_label.capitalize()} returned HTTP {response.status} "
                    f"({response.headers.get('Content-Type', 'unknown content type')})."
                )
            body = bytearray()
            async for chunk in response.content.iter_chunked(64 * 1024):
                if len(body) + len(chunk) > max_bytes:
                    raise ValueError("The article response exceeds the 2 MB safety limit.")
                body.extend(chunk)
            charset = response.charset or "utf-8"
            try:
                decoded = bytes(body).decode(charset, errors="replace")
            except LookupError:
                decoded = bytes(body).decode("utf-8", errors="replace")
            return decoded, current, response.headers.get("Content-Type", "").lower()
    raise ValueError("Could not fetch the article.")


async def _tavily_search(api_key, query, time_range="week"):
    timeout = aiohttp.ClientTimeout(total=35, connect=10, sock_read=25)
    headers = {"Authorization": "Bearer " + api_key, "Content-Type": "application/json"}
    payload = {
        "query": query, "search_depth": "basic", "topic": "general",
        "time_range": time_range, "max_results": 15,
        "include_published_date": True, "filter_by_published_date": False,
        "include_answer": False, "include_raw_content": False,
    }
    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        async with session.post("https://api.tavily.com/search", json=payload) as response:
            body = await response.text()
            if response.status != 200:
                try:
                    detail = json.loads(body).get("detail", {}).get("error") or body
                except (ValueError, AttributeError):
                    detail = body
                raise ValueError(f"Tavily returned HTTP {response.status}: {str(detail)[:350]}")
    try:
        document = json.loads(body)
    except ValueError as error:
        raise ValueError("Tavily returned invalid JSON.") from error
    results = document.get("results")
    if not isinstance(results, list):
        raise ValueError("Tavily response did not contain a results list.")
    return results


async def search_news(api_key, profile_id, time_range="week"):
    """Search the web for fresh stories and normalize them for the existing editorial pipeline."""
    if not api_key:
        raise ValueError("Configure a Tavily Search API key in Settings before searching for news.")
    if profile_id == "snakeandgopher":
        queries = [
            ("Python", "Python programming language ecosystem latest news releases security libraries tooling developer announcements"),
            ("Go", "Go Golang programming language ecosystem latest news releases security libraries tooling developer announcements"),
        ]
    elif profile_id == "pyqa":
        queries = [
            ("Software Testing", "software testing quality engineering test automation latest news tools releases Python testing"),
        ]
    else:
        queries = [(profile_id, f"{profile_id} software developer engineering latest news releases tools")]
    outcomes = await asyncio.gather(
        *(_tavily_search(api_key, query, time_range=time_range) for _, query in queries),
        return_exceptions=True,
    )
    items, errors = [], []
    for (label, _), outcome in zip(queries, outcomes):
        if isinstance(outcome, Exception):
            errors.append({"source": label + " search", "error": str(outcome)[:500]})
            continue
        for result in outcome:
            if not isinstance(result, dict):
                continue
            url = str(result.get("url") or "").strip()
            title = clean_html(result.get("title") or "", 300)
            if not title or urlparse(url).scheme != "https" or not urlparse(url).netloc:
                continue
            domain = urlparse(url).netloc.lower()
            published = _published_date(result.get("published_date"))
            summary = clean_html(result.get("content") or "", 2400)
            items.append({
                "title": title, "url": url, "summary": summary, "full_content": "",
                "published_at": published, "source_name": domain,
                "source_url": url, "guid": url,
                "item_key": hashlib.sha256(canonical_article_url(url).encode("utf-8")).hexdigest(),
                "discovery_query": label,
            })
    unique = {}
    for item in sorted(items, key=lambda row: row.get("published_at") or "", reverse=True):
        existing = unique.get(item["item_key"])
        if existing is None:
            unique[item["item_key"]] = item
        elif len(item.get("summary", "")) > len(existing.get("summary", "")):
            existing["summary"] = item["summary"]
    deduplicated = []
    for item in unique.values():
        normalized = re.sub(r"[^a-z0-9]+", " ", item["title"].lower()).strip()
        duplicate = next((existing for existing in deduplicated if normalized and
            difflib.SequenceMatcher(None, normalized,
                re.sub(r"[^a-z0-9]+", " ", existing["title"].lower()).strip()).ratio() >= 0.94), None)
        if duplicate:
            if len(item["summary"]) > len(duplicate["summary"]):
                duplicate["summary"] = item["summary"]
            duplicate.setdefault("also_seen_in", []).append(item["source_name"])
        else:
            deduplicated.append(item)
    # Only real, readable article pages should reach the AI relevance ranker.
    candidates = deduplicated[:15]
    validated, rejected = await validate_news_candidates(candidates)
    if not validated and rejected:
        reasons = {}
        for reason in rejected:
            reasons[reason] = reasons.get(reason, 0) + 1
        details = "; ".join(f"{reason} ({count})" for reason, count in sorted(reasons.items()))
        errors.append({
            "source": "Article validation",
            "error": f"Rejected {len(rejected)} search results; no readable article pages remained. {details}",
        })
    return validated, errors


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



_NON_ARTICLE_TITLE_PATTERNS = (
    re.compile(r"^(?:blog|news|posts|archive|all posts)(?:\s*[|:–—-].*)?$", re.I),
    re.compile(r"^20\d{2}\s+posts$", re.I),
)
_NON_ARTICLE_PATHS = {
    "/blog", "/blogs", "/news", "/posts", "/archive", "/archives",
    "/category", "/categories", "/tag", "/tags", "/page",
}


def is_article_candidate(item):
    """Reject obvious site indexes and archive pages before downloading them."""
    title = " ".join(str(item.get("title") or "").split()).strip()
    parsed = urlparse(str(item.get("url") or ""))
    path = re.sub(r"/+", "/", parsed.path or "/").rstrip("/") or "/"
    lowered_path = path.lower()
    if not title:
        return False, "missing title"
    if any(pattern.fullmatch(title) for pattern in _NON_ARTICLE_TITLE_PATTERNS):
        return False, "blog, news, or archive index title"
    if path == "/":
        return False, "homepage URL"
    segments = [segment for segment in lowered_path.split("/") if segment]
    if lowered_path in _NON_ARTICLE_PATHS:
        return False, "blog, category, tag, or archive index URL"
    if segments and re.fullmatch(r"20\d{2}", segments[-1]):
        return False, "year archive URL"
    if len(segments) >= 2 and segments[-2] in {"category", "categories", "tag", "tags", "archive", "archives"}:
        return False, "category, tag, or archive URL"
    if len(segments) >= 2 and segments[-2] == "page" and segments[-1].isdigit():
        return False, "pagination URL"
    return True, ""


async def validate_news_candidates(items):
    """Keep only candidates whose public URL contains an extractable article body."""
    semaphore = asyncio.Semaphore(8)

    async def validate(item):
        allowed, reason = is_article_candidate(item)
        if not allowed:
            return None, reason
        async with semaphore:
            try:
                article = await asyncio.wait_for(fetch_article_excerpt(item["url"]), timeout=15)
            except Exception as error:
                return None, f"article body unavailable ({type(error).__name__}: {str(error)[:100]})"
        validated = dict(item)
        validated["full_content"] = article["text"]
        validated["article_title"] = article.get("title") or item.get("title", "")
        validated["article_extraction_method"] = article.get("extraction_method", "")
        validated["article_character_count"] = article.get("character_count", len(article["text"]))
        validated["url"] = article.get("url") or item["url"]
        validated["source_url"] = validated["url"]
        return validated, ""

    results = await asyncio.gather(*(validate(item) for item in items))
    accepted, rejected = [], []
    for item, reason in results:
        if item is not None:
            accepted.append(item)
        elif reason:
            rejected.append(reason)
    return accepted, rejected
