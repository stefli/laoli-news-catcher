from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")
US_EASTERN = ZoneInfo("America/New_York")


def now_shanghai() -> datetime:
    return datetime.now(SHANGHAI)


def to_shanghai(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(SHANGHAI)


def to_eastern(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(US_EASTERN)


def parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if not text:
        return None
    # ISO-8601 and common variants
    iso = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso)
        return to_shanghai(dt)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(text)
        if dt is not None:
            return to_shanghai(dt)
    except (TypeError, ValueError, OverflowError):
        pass
    fmts = (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y/%m/%d %H:%M:%S",
        "%a, %d %b %Y %H:%M:%S %z",
        "%a, %d %b %Y %H:%M:%S %Z",
        "%Y-%m-%d",
    )
    for fmt in fmts:
        try:
            dt = datetime.strptime(text, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return to_shanghai(dt)
        except ValueError:
            continue
    return None


def fmt_shanghai(dt: datetime) -> str:
    return to_shanghai(dt).strftime("%Y-%m-%d %H:%M")


def fmt_clock(dt: datetime) -> str:
    return to_shanghai(dt).strftime("%H:%M")


def fmt_eastern_label(dt: datetime) -> str:
    east = to_eastern(dt)
    # EST or EDT from tzname
    abbr = east.tzname() or "ET"
    return f"{east.strftime('%m/%d %H:%M')} {abbr}"


def fmt_eastern_clock(dt: datetime) -> str:
    east = to_eastern(dt)
    abbr = east.tzname() or "ET"
    return f"{east.strftime('%H:%M')} {abbr}"


def window(end: datetime | None = None, hours: float = 24) -> tuple[datetime, datetime]:
    end_dt = to_shanghai(end) if end else now_shanghai()
    start_dt = end_dt - timedelta(hours=hours)
    return start_dt, end_dt


def in_window(dt: datetime | None, start: datetime, end: datetime, slack_minutes: int = 15) -> bool:
    if dt is None:
        return False
    dt = to_shanghai(dt)
    # allow slight future skew
    from datetime import timedelta as _td

    return (start - _td(minutes=slack_minutes)) <= dt <= (end + _td(minutes=slack_minutes))
