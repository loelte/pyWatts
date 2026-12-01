"""activities.csv of a Strava data export ("Download your data"). Pure.

Strava writes the headers in the language of the account, and some of them twice (the first
"Elapsed Time" in whole seconds, the second as a decimal), so the columns are found by their
place, which is the same in every language. Dates are UTC."""

from __future__ import annotations

import csv
import hashlib
import io
import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from pywatts.core import sport as sports
from pywatts.storage.repo import ImportedRide

NAME = "activities.csv"
_ID, _DATE, _TITLE, _TYPE, _ELAPSED_INT, _FILE = 0, 1, 2, 3, 5, 12
_ELAPSED, _MOVING, _DISTANCE_M, _AVG_HR = 15, 16, 17, 31  # newer exports; plain decimals
_MONTHS = {  # English and German, first three letters
    **dict.fromkeys(("jan", "jän"), 1),
    "feb": 2,
    **dict.fromkeys(("mar", "mär", "mrz"), 3),
    "apr": 4,
    **dict.fromkeys(("may", "mai"), 5),
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    **dict.fromkeys(("oct", "okt"), 10),
    "nov": 11,
    **dict.fromkeys(("dec", "dez"), 12),
}
_MAX_S = 7 * 86400


@dataclass(frozen=True)
class Entry:
    activity_id: str
    title: str
    sport: str | None  # core.sport name; None if the type is empty
    file: str  # path within the export, "" if Strava has none (entered by hand)
    started_at_utc: datetime | None
    elapsed_s: float | None
    moving_s: float | None
    distance_m: float | None
    avg_hr: float | None

    @property
    def sha256(self) -> str:
        """Stands in for the hash of a file: the same entry is known again."""
        return hashlib.sha256(f"strava-export:{self.activity_id}".encode()).hexdigest()


def read_entries(data: bytes) -> list[Entry]:
    """ValueError if this is not an activities.csv of Strava."""
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig", errors="replace"))))
    if not rows or len(rows[0]) <= _FILE or "id" not in rows[0][_ID].lower():
        raise ValueError("not an activities.csv of a Strava export")
    return [_entry(row) for row in rows[1:] if len(row) > _FILE and row[_ID].strip()]


def _entry(row: list[str]) -> Entry:
    def cell(i: int) -> str:
        return row[i].strip() if i < len(row) else ""

    elapsed = _number(cell(_ELAPSED)) or _number(cell(_ELAPSED_INT))
    return Entry(
        activity_id=cell(_ID),
        title=" ".join(cell(_TITLE).split()),
        sport=sports.from_name(cell(_TYPE)),
        file=cell(_FILE),
        started_at_utc=parse_date(cell(_DATE)),
        elapsed_s=elapsed,
        moving_s=_number(cell(_MOVING)),
        distance_m=_number(cell(_DISTANCE_M)),
        avg_hr=_number(cell(_AVG_HR)),
    )


def activity(entry: Entry) -> ImportedRide:
    """The activity as the export lists it, without samples. ValueError without a date or a
    duration."""
    if entry.started_at_utc is None:
        raise ValueError("the activity has no readable date")
    duration = entry.moving_s or entry.elapsed_s
    if not duration or duration > _MAX_S:
        raise ValueError("the activity has no duration")
    elapsed = max(entry.elapsed_s or 0, duration)
    sport = entry.sport or "other"
    hr = entry.avg_hr if entry.avg_hr is not None and 20 <= entry.avg_hr <= 250 else None
    return ImportedRide(
        started_at_utc=entry.started_at_utc,
        ended_at_utc=entry.started_at_utc + timedelta(seconds=elapsed),
        title=entry.title or sports.LABELS[sport],
        samples=[],
        sport=sport,
        duration_s=duration,
        distance_m=entry.distance_m or None,
        avg_hr=hr,
    )


def parse_date(text: str) -> datetime | None:
    """E.g. "14.11.2026, 11:02:54", "Nov 14, 2026, 11:02:54 AM", "2026-11-14 11:02:54"."""
    clock = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([ap]\.?\s?m\.?)?", text, re.I)
    if clock is None:
        return None
    day_part = text[: clock.start()]
    numbers = [int(n) for n in re.findall(r"\d+", day_part)]
    word = re.search(r"[^\W\d_]{3,}", day_part)
    month = _MONTHS.get(word.group()[:3].lower()) if word else None
    try:
        if month is not None and len(numbers) >= 2:  # Nov 14, 2026 / 14. Nov. 2026
            year = next(n for n in numbers if n > 31)
            day = next(n for n in numbers if n != year)
        elif len(numbers) >= 3 and numbers[0] > 31:  # 2026-11-14
            year, month, day = numbers[:3]
        elif len(numbers) >= 3 and "." in day_part:  # 14.11.2026
            day, month, year = numbers[:3]
        elif len(numbers) >= 3:  # 11/14/2026, unless the first cannot be a month
            first, second, year = numbers[:3]
            month, day = (second, first) if first > 12 else (first, second)
        else:
            return None
        hour, minute, second_ = int(clock[1]), int(clock[2]), int(clock[3] or 0)
        if clock[4]:
            hour = hour % 12 + (12 if clock[4].lower().startswith("p") else 0)
        return datetime(year, month, day, hour, minute, second_, tzinfo=UTC)
    except (StopIteration, ValueError):
        return None


def _number(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) and value > 0 else None
