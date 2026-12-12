"""Small, local analytics helpers for Content Manager events."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import re


def record_event(table, event_type, *, post=None, **fields):
    """Append metadata-only telemetry. Never pass draft text, tokens, or message bodies."""
    post = post or {}
    event = {
        "event_type": event_type,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "post_id": fields.pop("post_id", None),
        "run_id": fields.pop("run_id", None),
        "prompt_id": post.get("prompt_id") or fields.pop("prompt_id", None),
        "prompt_title": post.get("prompt_title") or fields.pop("prompt_title", None),
        "platform": fields.pop("platform", "linkedin" if post.get("prompt_id") == "linkedin" else "telegram"),
        "channel_name": fields.pop("channel_name", post.get("channel_name")),
    }
    event.update(fields)
    try:
        table.insert(event)
    except Exception:
        import logging
        logging.exception("Could not write analytics event %s", event_type)


def filtered_events(events, period="30d", now=None):
    if period == "all":
        return list(events)
    days = {"7d": 7, "30d": 30, "90d": 90}.get(period, 30)
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    result = []
    for event in events:
        try:
            created = datetime.fromisoformat(event.get("created_at", ""))
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if created >= cutoff:
                result.append(event)
        except (TypeError, ValueError):
            continue
    return result


def summarize(events):
    counts = Counter(event.get("event_type") for event in events)
    reviews = [e for e in events if e.get("event_type") == "judge_review"]
    passes = sum(e.get("verdict") == "PASS" for e in reviews)
    rejects = sum(e.get("verdict") == "REJECT" for e in reviews)
    started = [e for e in events if e.get("event_type") == "generation_started"]
    finished = [e for e in events if e.get("event_type") == "generation_finished"]
    rewritten = sum(int(e.get("regenerations") or 0) > 0 for e in finished)
    scores = []
    for event in reviews:
        try:
            scores.append(float(event["score"]))
        except (KeyError, TypeError, ValueError):
            pass
    channels = defaultdict(Counter)
    for event in events:
        if event.get("event_type") == "published":
            channels[event.get("channel_name") or "Unknown channel"][event.get("platform") or "unknown"] += 1
    topics = [e for e in events if e.get("event_type") == "topic_suggested"]
    rejection_reasons = Counter(reason for event in reviews if event.get("verdict") == "REJECT"
                                for reason in event.get("reasons", []) if reason)
    duplicate_rejections = sum(bool(e.get("duplicate")) for e in topics) + counts["duplicate_topic_rejected"]
    published = [e for e in events if e.get("event_type") == "published"]
    news_collections = [e for e in events if e.get("event_type") == "news_collection_finished"]
    news_items_found = sum(int(e.get("items_found") or 0) for e in news_collections)
    return {
        "published": len(published),
        "telegram_published": sum(e.get("platform") == "telegram" for e in published),
        "linkedin_published": sum(e.get("platform") == "linkedin" for e in published),
        "judge_reviews": len(reviews), "judge_pass": passes, "judge_reject": rejects,
        "generation_runs_started": len(started),
        "generation_runs_finished": len(finished),
        "generation_runs_incomplete": max(0, len(started) - len(finished)),
        "judge_rewrite_runs": rewritten,
        "judge_rewrite_rate": rewritten / len(finished) * 100 if finished else 0.0,
        "average_regenerations": sum(int(e.get("regenerations") or 0) for e in finished) / len(finished) if finished else 0.0,
        "judge_exhausted": sum(e.get("judge_status") == "exhausted" for e in finished),
        "average_score": sum(scores) / len(scores) if scores else None,
        "topics_suggested": len(topics),
        "topics_duplicate": duplicate_rejections,
        "top_rejection_reasons": rejection_reasons.most_common(3),
        "drafts_cancelled": counts["draft_cancelled"],
        "generation_failures": counts["generation_failed"],
        "schedule_failures": counts["schedule_failed"],
        "news_collections": len(news_collections),
        "news_items_found": news_items_found,
        "news_feed_failures": counts["news_feed_failed"],
        "news_ranking_failures": counts["news_ranking_failed"],
        "news_extraction_failures": counts["news_article_extraction_failed"],
        "news_articles_generated": counts["news_article_generated"],
        "news_article_generation_failures": counts["news_article_generation_failed"],
        "channels": {name: dict(values) for name, values in sorted(channels.items())},
    }


def format_average_score(score):
    """Format the stored 0-100 Judge score on the UI's 0-10 scale."""
    if score is None:
        return "—"
    return f"{float(score) / 10:.1f}/10"


_SECRET_PATTERNS = (
    (re.compile(r"(?i)(authorization\\s*[:=]\\s*bearer\\s+)[^\\s,;]+"), r"\\1[REDACTED]"),
    (re.compile(r"(?i)(api[_ -]?key|access[_ -]?token|client[_ -]?secret|token)(\\s*[:=]\\s*)[^\\s,;]+"), r"\\1\\2[REDACTED]"),
    (re.compile(r"(?i)(x-api-key\\s*[:=]\\s*)[^\\s,;]+"), r"\\1[REDACTED]"),
)


def sanitize_error(error, limit=900):
    """Return bounded diagnostic text with common credential patterns redacted."""
    value = str(error or type(error).__name__).replace("\\r", " ").replace("\\n", " ")
    for pattern, replacement in _SECRET_PATTERNS:
        value = pattern.sub(replacement, value)
    value = re.sub(r"https?://[^\\s?]+\\?[^\\s]+", "[URL with query redacted]", value)
    return value[:limit]
