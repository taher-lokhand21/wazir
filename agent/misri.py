"""Today's date in the Misri calendar the Dawoodi Bohra community uses.

It is worked out by arithmetic, never by moon sighting: months of 30 and 29 days, and 11 leap years in every 30.
Checked against dated events in tests/test_misri.py. The Misri day begins at Maghrib, so an evening message may
already belong to the next date; the agent is told so.
"""
from __future__ import annotations

from datetime import date

LEAP = frozenset((2, 5, 8, 10, 13, 16, 19, 21, 24, 27, 29))       # the kabeesa years, Sahifa juz 4, page 9
CYCLE_DAYS = 10_631
EPOCH = date(2026, 6, 15).toordinal()                                # 1 Muharram 1448H
MONTHS = ("Moharram al-Haraam", "Safar al-Muzaffar", "Rabi al-Awwal", "Rabi al-Aakhar", "Jumada al-Ula", "Jumada al-Ukhra",
          "Rajab al-Asab", "Shabaan al-Karim", "Ramadaan al-Moazzam", "Shawwal al-Mukarram", "Zilqadah al-Haraam",
          "Zilhaj al-Haraam")


def _before(year: int) -> int:
    """Days from the start of year 1 to the start of this year."""
    cycles, rest = divmod(year - 1, 30)
    return cycles * CYCLE_DAYS + sum(355 if y in LEAP else 354 for y in range(1, rest + 1))


def misri(day: date) -> tuple[int, int, int]:
    """(year, month, day of the month), by daylight."""
    n = day.toordinal() - EPOCH + _before(1448)
    year = n * 30 // CYCLE_DAYS + 1
    while _before(year) > n:
        year -= 1
    while _before(year + 1) <= n:
        year += 1
    left = n - _before(year)
    for month in range(1, 13):
        length = 30 if month % 2 or (month == 12 and (year - 1) % 30 + 1 in LEAP) else 29
        if left < length:
            return year, month, left + 1
        left -= length
    raise AssertionError("a year is at most 355 days")


def spoken(day: date) -> str:
    year, month, d = misri(day)
    return f"{d} {MONTHS[month - 1]} {year}H"
