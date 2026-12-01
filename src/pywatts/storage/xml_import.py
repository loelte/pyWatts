"""GPX and TCX activity -> ImportedRide. Pure: bytes in, data out.

Read tolerantly: any namespace, extensions by their local names (Garmin's TrackPointExtension,
Strava's, others). Speed comes from the distance, else from the positions, else from a speed
extension."""

from __future__ import annotations

import io
import math
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from pywatts.core import sport as sports
from pywatts.storage import track
from pywatts.storage.repo import ImportedRide, Sample

_EARTH_M = 6_371_000
_MAX_SPEED_MS = 100  # faster: a GPS jump
_HR = {"hr", "heartrate", "heartratebpm"}
_CADENCE = {"cad", "cadence", "runcadence"}
_POWER = {"power", "watts"}
_SPEED = {"speed"}
_TCX_SPORTS = {"running": "running", "biking": sports.CYCLING}  # else the hint, or other


@dataclass
class _Point:
    at: float  # Unix seconds
    lat: float | None = None
    lon: float | None = None
    altitude: float | None = None
    distance: float | None = None  # m since the start
    speed: float | None = None  # m/s
    hr: float | None = None
    cadence: float | None = None
    power: float | None = None


def parse_gpx(data: bytes, hint: str | None = None) -> ImportedRide:
    """ValueError for anything that is not a readable track. hint: the sport if the file has
    none."""
    sport: str | None = None
    points: list[_Point] = []
    for _, path, element in _elements(data):
        tag = path[-1]
        if tag == "trkpt":
            point = _point(element, _time(_child(element, "time")))
            if point is not None:
                point.lat = _number(element.get("lat"))
                point.lon = _number(element.get("lon"))
                point.altitude = _number(_child(element, "ele"))
                points.append(point)
            element.clear()
        elif tag == "type" and path[-2:-1] == ["trk"] and sport is None:
            sport = sports.from_name(element.text)
    return _ride(points, sport if sport not in (None, "other") else hint or sport)


def parse_tcx(data: bytes, hint: str | None = None) -> ImportedRide:
    """ValueError for anything that is not a readable activity. The first activity counts."""
    sport: str | None = None
    points: list[_Point] = []
    activities = 0
    for started, path, element in _elements(data, starts=True):
        tag = path[-1]
        if started:
            if tag == "Activity":
                activities += 1
                if activities == 1:
                    sport = _TCX_SPORTS.get((element.get("Sport") or "").lower())
        elif tag == "Trackpoint" and activities == 1:
            point = _point(element, _time(_child(element, "Time")))
            if point is not None:
                position = next((e for e in element if _local(e.tag) == "Position"), None)
                if position is not None:
                    point.lat = _number(_child(position, "LatitudeDegrees"))
                    point.lon = _number(_child(position, "LongitudeDegrees"))
                point.altitude = _number(_child(element, "AltitudeMeters"))
                point.distance = _number(_child(element, "DistanceMeters"))
                points.append(point)
            element.clear()
    return _ride(points, sport or (hint if hint in sports.SPORTS else "other"))


def _elements(data: bytes, starts: bool = False) -> Iterator[tuple[bool, list[str], ET.Element]]:
    """(started, path of local tag names, element) at the end of each element; with starts also
    at its start (then only its attributes are known)."""
    data = data.lstrip()  # Strava's TCX files start with blanks, which XML does not allow
    if b"<!ENTITY" in data:
        raise ValueError("XML with entity declarations is not read")
    path: list[str] = []
    try:
        for event, element in ET.iterparse(io.BytesIO(data), ("start", "end")):
            if event == "start":
                path.append(_local(element.tag))
                if starts:
                    yield True, path, element
            else:
                yield False, path, element
                path.pop()
    except ET.ParseError as e:
        raise ValueError(f"unreadable XML: {e}") from None


def _point(element: ET.Element, at: float | None) -> _Point | None:
    """A point with the values of its extensions; None without a time."""
    if at is None:
        return None
    point = _Point(at)
    for child in element.iter():
        name = _local(child.tag).lower()
        if name in _HR:
            point.hr = _positive(_child(child, "Value") if len(child) else child.text)
        elif name in _CADENCE:
            point.cadence = _positive(child.text)
        elif name in _POWER:
            point.power = _positive(child.text)
        elif name in _SPEED:
            point.speed = _positive(child.text)
    return point


def _ride(points: list[_Point], sport: str | None) -> ImportedRide:
    sport = sport if sport in sports.SPORTS else "other"
    by_second: dict[int, _Point] = {}
    for point in sorted(points, key=lambda p: p.at):
        by_second[round(point.at)] = point  # the last one wins
    if not by_second:
        raise ValueError("the file contains no track points")
    times = sorted(by_second)
    records: dict[int, Sample] = {}
    for i, at in enumerate(times):
        point = by_second[at]
        following = by_second[times[i + 1]] if i + 1 < len(times) else None
        records[at] = _sample(point, following)
    samples = track.resample(records)
    start = datetime.fromtimestamp(times[0], UTC)
    if start < track.OLDEST:
        raise ValueError("the file has no valid date")
    return ImportedRide(
        started_at_utc=start,
        ended_at_utc=datetime.fromtimestamp(times[-1], UTC) + timedelta(seconds=1),
        title=track.title("Imported", sport),
        samples=samples,
        sport=sport,
    )


def _sample(point: _Point, following: _Point | None) -> Sample:
    """Speed towards the next point: resample holds a point until the next one, so the
    distance adds up."""
    speed = point.speed
    if following is not None:
        seconds = following.at - point.at
        if 0 < seconds <= track.HOLD_S:
            if point.distance is not None and following.distance is not None:
                speed = (following.distance - point.distance) / seconds
            elif None not in (point.lat, point.lon, following.lat, following.lon):
                speed = _metres(point, following) / seconds
        elif seconds > track.HOLD_S:
            speed = None  # a pause
    if speed is not None and not 0 <= speed <= _MAX_SPEED_MS:
        speed = None
    power = point.power
    return Sample(
        t=0.0,
        power=round(power) if power is not None and power <= track.MAX_POWER_W else None,
        cadence=point.cadence,
        hr=round(point.hr) if point.hr else None,
        target_w=0,
        speed=None if speed is None else speed * 3.6,
        altitude=point.altitude,
    )


def _metres(a: _Point, b: _Point) -> float:
    """Haversine."""
    assert a.lat is not None and a.lon is not None and b.lat is not None and b.lon is not None
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dp, dl = p2 - p1, math.radians(b.lon - a.lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * _EARTH_M * math.asin(min(1.0, math.sqrt(h)))


def _local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child(element: ET.Element, name: str) -> str | None:
    for child in element:
        if _local(child.tag) == name:
            return child.text
    return None


def _time(text: str | None) -> float | None:
    try:
        at = datetime.fromisoformat((text or "").strip())
    except ValueError:
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    return at.timestamp()


def _number(text: object) -> float | None:
    try:
        value = float(text)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _positive(text: object) -> float | None:
    value = _number(text)
    return value if value is not None and value >= 0 else None
