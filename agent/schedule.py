"""When a scheduled job runs next. Rules are short fixed phrases the model writes and the owner can read back:

    in 30 minutes · on 2026-12-24 at 15:00 · every 2 hours · every day at 08:00 · every weekday at 09:00
    every monday and thursday at 18:30 · every month on the 1st at 10:00

Times are the Mac's local time.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MOST = 20                       # schedules at once
LEAST_GAP_S = 15 * 60           # each run costs a model call
EXAMPLES = ("in 30 minutes; on 2026-12-24 at 15:00; every 2 hours; every day at 08:00; every weekday at 09:00; "
            "every monday and thursday at 18:30; every month on the 1st at 10:00")

_AT = r"\s+at\s+(?P<h>\d{1,2}):(?P<m>\d{2})"
_IN = re.compile(r"in\s+(?P<n>\d{1,4})\s+(?P<unit>minute|hour|day|week)s?")
_ON = re.compile(r"on\s+(?P<date>\d{4}-\d{2}-\d{2})" + _AT)
_EVERY_N = re.compile(r"every\s+(?P<n>\d{1,4})\s+(?P<unit>minute|hour)s?")
_EVERY_DAY = re.compile(r"(?:every\s+(?P<days>day|weekday|weekend|(?:[a-z]+day)(?:(?:\s*,\s*|\s+and\s+|\s*,\s*and\s+)[a-z]+day)*)|daily)" + _AT)
_MONTHLY = re.compile(r"every\s+month\s+on\s+the\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?" + _AT)
_UNIT = {"minute": 60, "hour": 3600, "day": 86400, "week": 7 * 86400}


class BadRule(ValueError):
    pass


def _clock(m: re.Match) -> tuple[int, int]:
    h, minute = int(m["h"]), int(m["m"])
    if h > 23 or minute > 59:
        raise BadRule("Times are 24-hour, like 08:00 or 18:30.")
    return h, minute


def _days(m: re.Match) -> set[int]:
    names = m["days"] or "day"
    if names == "day":
        return set(range(7))
    if names in ("weekday", "weekend"):
        return set(range(5)) if names == "weekday" else {5, 6}
    found = re.findall(r"[a-z]+day", names)
    if any(n not in DAYS for n in found):
        raise BadRule(f"I don't know the day in {names!r}.")
    return {DAYS.index(n) for n in found}


def settle(text: str, now: float) -> tuple[str, float]:
    """(the rule to store, first run). "in 30 minutes" becomes a fixed time."""
    rule = " ".join(text.lower().split()).rstrip(".")
    m = _IN.fullmatch(rule)
    if m:
        due = datetime.fromtimestamp(now + int(m["n"]) * _UNIT[m["unit"]])
        rule = f"on {due:%Y-%m-%d} at {due:%H:%M}"
        return rule, due.timestamp()
    first = after(rule, now)
    if first is None:
        raise BadRule("That time has already passed.")
    return rule, first


def after(rule: str, t: float) -> float | None:
    """The first run later than t, or None when a one-off has had its turn."""
    now = datetime.fromtimestamp(t)
    if m := _ON.fullmatch(rule):
        h, minute = _clock(m)
        try:
            due = datetime.strptime(m["date"], "%Y-%m-%d").replace(hour=h, minute=minute).timestamp()
        except ValueError:
            raise BadRule(f"{m['date']} isn't a real date.") from None
        return due if due > t else None
    if m := _EVERY_N.fullmatch(rule):
        gap = int(m["n"]) * _UNIT[m["unit"]]
        if gap < LEAST_GAP_S:
            raise BadRule("Every 15 minutes is the most often it can run.")
        return t + gap
    if m := _EVERY_DAY.fullmatch(rule):
        h, minute = _clock(m)
        days = _days(m)
        for ahead in range(8):                         # built from the wall clock, so daylight saving can't shift it
            due = (now + timedelta(days=ahead)).replace(hour=h, minute=minute, second=0, microsecond=0)
            if due.weekday() in days and due.timestamp() > t:
                return due.timestamp()
    if m := _MONTHLY.fullmatch(rule):
        h, minute = _clock(m)
        if not 1 <= int(m["day"]) <= 31:
            raise BadRule("Pick a day of the month from 1 to 31.")
        for ahead in range(14):
            y, mo = divmod(now.year * 12 + now.month - 1 + ahead, 12)
            try:
                due = datetime(y, mo + 1, int(m["day"]), h, minute)
            except ValueError:
                continue                               # no 31st that month
            if due.timestamp() > t:
                return due.timestamp()
    raise BadRule(f"I couldn't read {rule!r}. Use one of these forms: {EXAMPLES}.")


def spoken(at: float) -> str:
    return datetime.fromtimestamp(at).strftime("%a %d %b, %H:%M")
