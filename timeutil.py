"""Timestamps. The database stores UTC (SQLite CURRENT_TIMESTAMP, set by the server, never by the browser);
pages show them in the institution's local timezone, e.g.  Reported on: 08 December 2026 / Time: 03:45 PM."""
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:          # pragma: no cover
    ZoneInfo = None

DEFAULT_TZ = "Asia/Kolkata"
_FALLBACK = {"Asia/Kolkata": timezone(timedelta(hours=5, minutes=30), "IST"), "UTC": timezone.utc}


def get_tz(name):
    """tzinfo for an IANA name. On Windows without the 'tzdata' package India still works through a fixed-offset fallback."""
    if ZoneInfo is not None:
        try:
            return ZoneInfo(name or DEFAULT_TZ)
        except Exception:
            pass
    return _FALLBACK.get(name or DEFAULT_TZ, _FALLBACK[DEFAULT_TZ])


def utc_now_str():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def parse_utc(value):
    """'YYYY-MM-DD HH:MM:SS' (UTC, as stored by SQLite) -> aware datetime, or None."""
    if not value:
        return None
    text = str(value).replace("T", " ").split(".")[0].strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def to_local(value, tzname=DEFAULT_TZ):
    dt = parse_utc(value)
    return dt.astimezone(get_tz(tzname)) if dt else None


def local_date(value, tzname=DEFAULT_TZ):
    dt = to_local(value, tzname)
    return dt.strftime("%d %B %Y") if dt else "—"


def local_time(value, tzname=DEFAULT_TZ):
    dt = to_local(value, tzname)
    return dt.strftime("%I:%M %p") if dt else "—"


def local_dt(value, tzname=DEFAULT_TZ):
    dt = to_local(value, tzname)
    return dt.strftime("%d %b %Y, %I:%M %p") if dt else "—"


def short_day(value, tzname=DEFAULT_TZ):
    dt = to_local(value, tzname)
    return dt.strftime("%d %b") if dt else "—"


def event_date(value):
    """The item's own date (lost/found date) is a plain calendar date, never converted between timezones."""
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").strftime("%d %B %Y")
    except ValueError:
        return str(value or "—")


def event_clock(value):
    try:
        return datetime.strptime(str(value), "%H:%M").strftime("%I:%M %p")
    except ValueError:
        return ""
