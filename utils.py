"""Parsing/formatting helpers. Times are UTC; Discord <t:...> renders them
in each viewer's local timezone."""

import re
from datetime import datetime, time, timedelta, timezone

_HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_DATETIME = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})$")

UTC_NOW_FMT = "%Y-%m-%d %H:%M"


def parse_hhmm(text: str) -> time | None:
    m = _HHMM.match(text.strip())
    if not m:
        return None
    return time(int(m.group(1)), int(m.group(2)))


def parse_utc_datetime(text: str) -> datetime | None:
    m = _DATETIME.match(text.strip())
    if not m:
        return None
    try:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)),
                        int(m.group(4)), int(m.group(5)), tzinfo=timezone.utc)
    except ValueError:
        return None


def fmt_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime(UTC_NOW_FMT)


def now_utc_str() -> str:
    return datetime.now(timezone.utc).strftime(UTC_NOW_FMT)


def to_epoch(dt: datetime) -> int:
    return int(dt.timestamp())


def parse_event_dt(scheduled_at: str) -> datetime:
    return datetime.strptime(scheduled_at, UTC_NOW_FMT).replace(tzinfo=timezone.utc)


def next_occurrences(day_of_week: int, hhmm: str, count: int, after: datetime) -> list[datetime]:
    """Next `count` UTC datetimes on the given weekday (0=Mon) at HH:MM that
    fall strictly after `after`."""
    t = parse_hhmm(hhmm)
    if t is None:
        raise ValueError(f"bad time: {hhmm!r}")
    after_utc = after.astimezone(timezone.utc)
    d = after_utc.date()
    d += timedelta(days=(day_of_week - d.weekday()) % 7)
    out: list[datetime] = []
    while len(out) < count:
        dt = datetime.combine(d, t, tzinfo=timezone.utc)
        if dt > after_utc:
            out.append(dt)
        d += timedelta(days=7)
    return out


WEEKDAY_CHOICES = [
    ("Monday", 0), ("Tuesday", 1), ("Wednesday", 2), ("Thursday", 3),
    ("Friday", 4), ("Saturday", 5), ("Sunday", 6),
]