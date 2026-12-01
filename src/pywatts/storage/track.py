"""Shared by the readers of recorded activities (FIT, GPX, TCX). Pure."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from datetime import UTC, datetime

from pywatts.storage.repo import Sample

HOLD_S = 10  # longer gaps between records are pauses
MAX_POWER_W = 2500
MAX_SAMPLES = 200_000
OLDEST = datetime(2000, 1, 1, tzinfo=UTC)  # earlier: the device clock was not set
_NOUNS = {"cycling": "ride", "running": "run", "hiking": "hike", "skiing": "ski tour"}


def title(maker: str, sport: str) -> str:
    """E.g. "Garmin run", "Imported ride"."""
    return f"{maker} {_NOUNS.get(sport, 'activity')}"


def resample(
    records: dict[int, Sample], stops: list[int] | None = None, starts: list[int] | None = None
) -> list[Sample]:
    """records by Unix second -> 1 Hz ride time. A timer stop (a later start ends it) or a long
    gap starts a new segment and is not counted. stops/starts: sorted, paired in order."""
    stops, starts = stops or [], starts or []
    times = [t for t in sorted(records) if not _paused(t, stops, starts)] or sorted(records)

    samples: list[Sample] = []
    segment = 0
    for i, at in enumerate(times):
        seconds, pause = 1, False
        if i + 1 < len(times):
            following = times[i + 1]
            stop = bisect_left(stops, at)
            # A stop without a later start ends the file; records after it are kept.
            pause = stop < len(starts) and stops[stop] < following
            end = stops[stop] if pause else following
            if end - at <= HOLD_S:
                seconds = max(1, end - at)
            else:
                pause = True
        source = records[at]
        for _ in range(seconds):
            samples.append(
                Sample(
                    t=float(len(samples)),
                    power=source.power,
                    cadence=source.cadence,
                    hr=source.hr,
                    target_w=0,
                    speed=source.speed,
                    segment=segment,
                    altitude=source.altitude,
                )
            )
        if len(samples) > MAX_SAMPLES:
            raise ValueError("the activity is too long")
        segment += pause
    return samples


def _paused(t: int, stops: list[int], starts: list[int]) -> bool:
    """Strictly inside a stop/start pair."""
    i = bisect_right(starts, t)  # first start after t
    return i < len(starts) and stops[i] < t
