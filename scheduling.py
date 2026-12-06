"""Pure helpers for local-time publication schedules."""
from datetime import datetime, timedelta

WEEKDAYS = (
    "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday",
)


def next_run_at(frequency, run_time, weekday=None, now=None):
    """Return the next scheduled local datetime strictly after *now*."""
    now = now or datetime.now().astimezone()
    try:
        hour_text, minute_text = run_time.split(":", 1)
        hour, minute = int(hour_text), int(minute_text)
    except (AttributeError, TypeError, ValueError) as error:
        raise ValueError("Schedule time must use HH:MM format.") from error
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("Schedule time must use HH:MM format.")

    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if frequency == "daily":
        if candidate <= now:
            candidate += timedelta(days=1)
        return candidate
    if frequency == "weekly":
        if weekday is None or not 0 <= int(weekday) <= 6:
            raise ValueError("A weekly schedule requires a weekday from 0 to 6.")
        candidate += timedelta(days=(int(weekday) - now.weekday()) % 7)
        if candidate <= now:
            candidate += timedelta(days=7)
        return candidate
    raise ValueError("Schedule frequency must be daily or weekly.")



def judge_approved_for_auto_publish(post):
    """Return whether a generated post passed the AI Judge."""
    return bool(post) and post.get("judge_status") == "passed"
