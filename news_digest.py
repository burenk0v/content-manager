"""Helpers for selecting source items for the Weekly Signal digest."""

from datetime import datetime, timedelta, timezone


def filter_recent_unpublished_items(items, now=None, lookback_days=7, max_items=15):
    """Return recent, not-yet-selected or published items, newest first."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    cutoff = now - timedelta(days=lookback_days)
    eligible = []
    for item in items:
        if item.get("selected_at") or item.get("published_at_use"):
            continue
        value = item.get("published_at")
        if not value:
            continue
        try:
            published_at = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (AttributeError, TypeError, ValueError):
            continue
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=timezone.utc)
        if cutoff <= published_at <= now + timedelta(minutes=10):
            eligible.append(item)
    eligible.sort(key=lambda item: item.get("published_at") or "", reverse=True)
    return eligible[:max_items]
