"""Sports of an activity. Everything about trainers, workouts and power is cycling only."""

from __future__ import annotations

import re

CYCLING = "cycling"
SPORTS = (CYCLING, "running", "hiking", "skiing", "other")
LABELS = {
    CYCLING: "Cycling",
    "running": "Running",
    "hiking": "Hiking",
    "skiing": "Skiing",
    "other": "Other",
}
# "4 rides, 2 runs, 1 hike"
NOUNS = {
    CYCLING: ("ride", "rides"),
    "running": ("run", "runs"),
    "hiking": ("hike", "hikes"),
    "skiing": ("ski tour", "ski tours"),
    "other": ("other activity", "other activities"),
}


def check(sport: object) -> str:
    """The sport, or ValueError."""
    if sport not in SPORTS:
        raise ValueError(f"sport must be one of {', '.join(SPORTS)}")
    return sport  # type: ignore[return-value]


def known(sport: object) -> str:
    """Unknown values (e.g. of a newer version) count as other."""
    return sport if sport in SPORTS else "other"  # type: ignore[return-value]


# Names that files and exports give a sport, English and German (Strava writes the language of
# the account). In this order: "Skilanglauf" is skiing, "Schneeschuhwandern" hiking, water
# and jet skiing other.
_NAMES = (
    ("other", re.compile(r"water|wasser|jet")),
    (CYCLING, re.compile(r"ride|bik|cycl|velo|radfahrt|gravel")),
    ("hiking", re.compile(r"hik|walk|wander|spazier|gehen|snow_?shoe|schneeschuh|mountaineer")),
    ("skiing", re.compile(r"ski|langlauf")),
    ("running", re.compile(r"run|lauf")),
)


def from_name(name: str | None) -> str | None:
    """The sport of a name such as "Trail Run", "Radfahrt" or "hiking"; "other" for any other
    name, None without one."""
    text = (name or "").strip().lower()
    if not text:
        return None
    return next((sport for sport, words in _NAMES if words.search(text)), "other")


def count_text(sport: str, count: int) -> str:
    one, many = NOUNS[known(sport)]
    return f"{count} {one if count == 1 else many}"
