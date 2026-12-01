"""FIT activity -> ImportedRide. Pure: bytes in, data out.

Only the wire layer of fit_tool is used: its message objects take ~3 ms per record (25 s for
a 2 h ride, holding the GIL that the GUI needs). The few fields used here are read directly."""

from __future__ import annotations

import math
import struct
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

from fit_tool.profile.profile_type import (
    Event,
    EventType,
    FileType,
    Manufacturer,
    Sport,
    SubSport,
)
from fit_tool.wire.decoder import decode_bytes
from fit_tool.wire.model import RawDataRecord, RawDefinitionRecord

from pywatts.core import sport as sports
from pywatts.storage import track
from pywatts.storage.repo import ImportedRide, Sample
from pywatts.storage.track import HOLD_S, MAX_POWER_W  # noqa: F401 (re-exported)

ZWIFT = Manufacturer.ZWIFT.value
GARMIN = Manufacturer.GARMIN.value
WAHOO = Manufacturer.WAHOO_FITNESS.value

_SPORTS = {
    Sport.CYCLING.value: "cycling",
    Sport.E_BIKING.value: "cycling",
    Sport.RUNNING.value: "running",
    Sport.HIKING.value: "hiking",
    Sport.WALKING.value: "hiking",
    Sport.MOUNTAINEERING.value: "hiking",
    Sport.SNOWSHOEING.value: "hiking",
    Sport.CROSS_COUNTRY_SKIING.value: "skiing",
    Sport.ALPINE_SKIING.value: "skiing",
}
_BIKE_MACHINES = {SubSport.INDOOR_CYCLING.value, SubSport.SPIN.value}
_TREADMILL = SubSport.TREADMILL.value
_UNKNOWN = {None, Sport.GENERIC.value}  # the hint of the service decides
_STOPS = {
    EventType.STOP.value,
    EventType.STOP_ALL.value,
    EventType.STOP_DISABLE.value,
    EventType.STOP_DISABLE_ALL.value,
}
_MAKERS = {ZWIFT: "Zwift", WAHOO: "Wahoo", GARMIN: "Garmin"}

# FIT profile: global message numbers and the fields read of them.
_FILE_ID, _SESSION, _RECORD, _EVENT = 0, 18, 20, 21
_TIMESTAMP = 253
_FIT_EPOCH_S = 631065600  # 1989-12-31 in Unix seconds
_FILE_TYPE, _MANUFACTURER = 0, 1  # file_id
_SPORT, _SUB_SPORT = 5, 6  # session
_EVENT_KIND, _EVENT_TYPE = 0, 1  # event
_ALTITUDE, _HEART_RATE, _CADENCE, _SPEED, _POWER = 2, 3, 4, 6, 7  # record
_COMPRESSED_SPEED_DISTANCE, _ENHANCED_SPEED, _ENHANCED_ALTITUDE = 8, 73, 78
_WANTED = {
    _FILE_ID: {_FILE_TYPE, _MANUFACTURER},
    _SESSION: {_SPORT, _SUB_SPORT},
    _EVENT: {_TIMESTAMP, _EVENT_KIND, _EVENT_TYPE},
    _RECORD: {
        _TIMESTAMP,
        _ALTITUDE,
        _HEART_RATE,
        _CADENCE,
        _SPEED,
        _POWER,
        _COMPRESSED_SPEED_DISTANCE,
        _ENHANCED_SPEED,
        _ENHANCED_ALTITUDE,
    },
}
# Base type number (low 5 bits) -> struct code and the value meaning "invalid".
_BASE_TYPES: dict[int, tuple[str, float | None]] = {
    0: ("B", 0xFF),  # enum
    1: ("b", 0x7F),
    2: ("B", 0xFF),
    3: ("h", 0x7FFF),
    4: ("H", 0xFFFF),
    5: ("i", 0x7FFFFFFF),
    6: ("I", 0xFFFFFFFF),
    8: ("f", None),  # invalid: NaN
    9: ("d", None),
    10: ("B", 0),  # uint8z
    11: ("H", 0),
    12: ("I", 0),
    13: ("B", 0xFF),  # byte
    14: ("q", 0x7FFFFFFFFFFFFFFF),
    15: ("Q", 0xFFFFFFFFFFFFFFFF),
    16: ("Q", 0),
}
_SPEED_BITS = struct.Struct("<3B")  # compressed_speed_distance: 12 bits speed, 12 distance
_Plan = list[tuple[int, int, struct.Struct, float | None]]  # field, offset, decoder, invalid


def sport_of(sport: int | None, sub_sport: int | None, hint: str | None = None) -> str:
    """core.sport name of a FIT sport. hint: of the service, for files that do not tell."""
    if sport in _UNKNOWN:
        return hint if hint in sports.SPORTS else "other" if sport is not None else "cycling"
    if sport == Sport.FITNESS_EQUIPMENT.value:
        if sub_sport in _BIKE_MACHINES:
            return "cycling"
        if sub_sport == _TREADMILL:
            return "running"
    return _SPORTS.get(sport, "other")


def title(manufacturer: int | None, sport: str) -> str:
    """E.g. "Garmin run", "Imported ride"."""
    return track.title(_MAKERS.get(manufacturer, "Imported"), sport)


def parse_fit(data: bytes, hint: str | None = None) -> ImportedRide:
    """ValueError for anything that is not a readable activity. hint: the sport a service
    reports, used if the file has none."""
    try:
        return _parse(data, hint)
    except ValueError:
        raise
    except Exception as e:  # fit-tool on damaged input
        raise ValueError(f"unreadable FIT file: {type(e).__name__}: {e}") from e


def _messages(data: bytes) -> Iterator[tuple[int, dict[int, float]]]:
    """(global message number, valid wanted fields by number) of the messages read here, in
    file order, all chained segments. A compressed timestamp is given as field 253, in Unix
    seconds like the other timestamps."""
    plans: dict[int, tuple[RawDefinitionRecord, int, _Plan]] = {}  # by id of the definition
    for segment in decode_bytes(data).segments:
        for raw in segment.records:
            if not isinstance(raw, RawDataRecord):
                continue
            definition = raw.definition
            known = plans.get(id(definition))
            if known is None or known[0] is not definition:
                known = plans[id(definition)] = (definition, *_plan(definition))
            _, number, plan = known
            if not plan:
                continue
            payload = raw.payload
            fields: dict[int, float] = {}
            for field, offset, decoder, invalid in plan:
                value = decoder.unpack_from(payload, offset)
                if field == _COMPRESSED_SPEED_DISTANCE:
                    if value != (0xFF, 0xFF, 0xFF):
                        fields[field] = (value[0] | (value[1] & 0x0F) << 8) / 100
                elif value[0] != invalid and not (invalid is None and math.isnan(value[0])):
                    fields[field] = value[0]
            if _TIMESTAMP in fields:
                fields[_TIMESTAMP] += _FIT_EPOCH_S
            elif raw.resolved_timestamp is not None:
                fields[_TIMESTAMP] = raw.resolved_timestamp + _FIT_EPOCH_S
            yield number, fields


def _plan(definition: RawDefinitionRecord) -> tuple[int, _Plan]:
    """How to read the wanted fields of the data messages of a definition. Arrays: the first
    value. Developer fields come after all native ones, so they never move them."""
    number = definition.global_id
    wanted = _WANTED.get(number, set())
    endian = "<" if definition.architecture == 0 else ">"
    plan: _Plan = []
    offset = 0
    for field in definition.field_definitions:
        if field.field_id in wanted:
            if field.field_id == _COMPRESSED_SPEED_DISTANCE:
                if field.size >= _SPEED_BITS.size:
                    plan.append((field.field_id, offset, _SPEED_BITS, None))
            elif (base := _BASE_TYPES.get(field.base_type & 0x1F)) is not None:
                decoder = struct.Struct(endian + base[0])
                if field.size >= decoder.size:
                    plan.append((field.field_id, offset, decoder, base[1]))
        offset += field.size
    return number, plan


def _parse(data: bytes, hint: str | None) -> ImportedRide:
    manufacturer = None
    session: dict[int, float] | None = None  # the first; multisport counts as its first sport
    records: dict[int, Sample] = {}  # by Unix second; the last one wins
    events: list[tuple[int, int]] = []
    for number, fields in _messages(data):
        at = fields.get(_TIMESTAMP)
        if number == _RECORD:
            if at is not None:
                records[round(at)] = _sample(fields)
        elif number == _EVENT:
            kind = fields.get(_EVENT_TYPE)
            if at is not None and fields.get(_EVENT_KIND) == Event.TIMER.value and kind is not None:
                events.append((round(at), int(kind)))
        elif number == _FILE_ID:
            kind = fields.get(_FILE_TYPE)
            if kind is not None and kind != FileType.ACTIVITY.value:
                raise ValueError("not an activity file")
            found = fields.get(_MANUFACTURER)
            manufacturer = None if found is None else int(found)
        elif number == _SESSION and session is None:
            session = fields
    if session is None:
        sport = hint if hint in sports.SPORTS else sports.CYCLING
    else:
        sport = sport_of(_enum(session.get(_SPORT)), _enum(session.get(_SUB_SPORT)), hint)

    if not records:
        raise ValueError("the file contains no records")
    samples = _resample(records, events)
    start = datetime.fromtimestamp(min(records), UTC)
    if start < track.OLDEST:
        raise ValueError("the file has no valid date")
    return ImportedRide(
        started_at_utc=start,
        ended_at_utc=datetime.fromtimestamp(max(records), UTC) + timedelta(seconds=1),
        title=title(manufacturer, sport),
        samples=samples,
        manufacturer=manufacturer,
        sport=sport,
    )


def _resample(records: dict[int, Sample], events: list[tuple[int, int]]) -> list[Sample]:
    """Timer events -> the stops and starts of track.resample."""
    stops: list[int] = []
    starts: list[int] = []
    running = True
    for at, kind in sorted(events, key=lambda e: e[0]):
        if running and kind in _STOPS:
            stops.append(at)
            running = False
        elif not running and kind == EventType.START.value:
            starts.append(at)
            running = True
    return track.resample(records, stops, starts)


def _sample(fields: dict[int, float]) -> Sample:
    """Of a record message; scales and offsets of the FIT profile."""
    power = _number(fields.get(_POWER))
    hr = _number(fields.get(_HEART_RATE))
    mm_per_s = fields.get(_ENHANCED_SPEED, fields.get(_SPEED))
    if mm_per_s is not None:
        speed = _number(mm_per_s / 1000)
    else:
        speed = _number(fields.get(_COMPRESSED_SPEED_DISTANCE))  # already in m/s
    altitude = fields.get(_ENHANCED_ALTITUDE, fields.get(_ALTITUDE))
    if altitude is not None:
        altitude = altitude / 5 - 500
    return Sample(
        t=0.0,
        power=round(power) if power is not None and power <= MAX_POWER_W else None,
        cadence=_number(fields.get(_CADENCE)),
        hr=round(hr) if hr else None,
        target_w=0,
        speed=None if speed is None else speed * 3.6,
        # unlike the others, below sea level is valid
        altitude=float(altitude) if altitude is not None and math.isfinite(altitude) else None,
    )


def _number(value: float | None) -> float | None:
    return float(value) if value is not None and math.isfinite(value) and value >= 0 else None


def _enum(value: float | None) -> int | None:
    return None if value is None else int(value)
