import pytest

from pywatts.core.sport import from_name
from pywatts.storage.xml_import import parse_gpx, parse_tcx

GPX = """<?xml version="1.0" encoding="UTF-8"?>
<gpx creator="StravaGPX" version="1.1" xmlns="http://www.topografix.com/GPX/1/1"
 xmlns:gpxtpx="http://www.garmin.com/xmlschemas/TrackPointExtension/v1">
 <metadata><time>2026-08-31T16:44:00Z</time></metadata>
 <wpt lat="0" lon="0"><type>cafe</type></wpt>
 <trk>
  <name>Abendlauf</name>
  {type}
  <trkseg>
   {points}
  </trkseg>
 </trk>
</gpx>"""


def point(t, lat=51.0, ele=60.0, hr=None, extra=""):
    ext = f"<gpxtpx:hr>{hr}</gpxtpx:hr>" if hr is not None else ""
    return (
        f'<trkpt lat="{lat}" lon="7.0"><ele>{ele}</ele>'
        f"<time>2026-08-31T16:{44 + t // 60:02d}:{t % 60:02d}Z</time>"
        f"<extensions><gpxtpx:TrackPointExtension>{ext}{extra}"
        f"</gpxtpx:TrackPointExtension></extensions></trkpt>"
    )


def gpx(points, kind="<type>running</type>"):
    return GPX.format(type=kind, points="\n".join(points)).encode()


DEG_M = 111_195  # metres per degree of latitude


def test_gpx_track():
    # 10 m every 2 s, then 30 s without a point: a pause, whose 10 m do not count
    points = [point(t, 51 + i * 10 / DEG_M, hr=140) for i, t in enumerate((0, 2, 4))]
    points.append(point(34, 51 + 30 / DEG_M, hr=150))
    ride = parse_gpx(gpx(points))
    assert ride.sport == "running" and ride.title == "Imported run"
    assert ride.started_at_utc.isoformat() == "2026-08-31T16:44:00+00:00"
    assert [s.segment for s in ride.samples] == [0] * 5 + [1]
    assert [s.hr for s in ride.samples] == [140] * 5 + [150]
    assert sum(s.speed or 0 for s in ride.samples) / 3.6 == pytest.approx(20, abs=0.1)
    assert ride.samples[0].altitude == 60.0 and ride.samples[0].power is None


def test_gpx_sport_and_hint():
    points = [point(0), point(1)]
    assert parse_gpx(gpx(points, "<type>hiking</type>"), "running").sport == "hiking"
    assert parse_gpx(gpx(points, ""), "running").sport == "running"
    assert parse_gpx(gpx(points, "")).sport == "other"
    assert parse_gpx(gpx(points, "<type>9</type>"), "hiking").sport == "hiking"


def test_gpx_values_from_extensions():
    extra = "<gpxtpx:cad>80</gpxtpx:cad><power>250</power><gpxtpx:speed>5</gpxtpx:speed>"
    ride = parse_gpx(gpx([point(0, hr=0, extra=extra)], "<type>cycling</type>"))
    (sample,) = ride.samples
    assert (sample.cadence, sample.power, sample.hr, sample.speed) == (80, 250, None, 18.0)


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"<gpx",
        GPX.format(type="", points="").encode(),
        GPX.format(type="", points="<trkpt lat='1' lon='1'></trkpt>").encode(),
        b'<!DOCTYPE g [<!ENTITY a "aaaa">]><gpx>&a;</gpx>',
    ],
)
def test_gpx_rejected(data):
    with pytest.raises(ValueError):
        parse_gpx(data)


TCX = """   <?xml version="1.0" encoding="UTF-8"?>
<TrainingCenterDatabase xmlns="http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2"
 xmlns:ns3="http://www.garmin.com/xmlschemas/ActivityExtension/v2">
 <Activities>
  <Activity Sport="{sport}">
   <Id>2026-08-31T16:44:00Z</Id>
   <Lap StartTime="2026-08-31T16:44:00Z"><Cadence>99</Cadence><Track>
    <Trackpoint><Time>2026-08-31T16:44:00Z</Time><DistanceMeters>0</DistanceMeters>
     <HeartRateBpm><Value>120</Value></HeartRateBpm><Cadence>85</Cadence>
     <Extensions><ns3:TPX><ns3:Watts>210</ns3:Watts></ns3:TPX></Extensions></Trackpoint>
    <Trackpoint><Time>2026-08-31T16:44:04Z</Time><DistanceMeters>40</DistanceMeters>
     <Position><LatitudeDegrees>51</LatitudeDegrees><LongitudeDegrees>7</LongitudeDegrees>
     </Position><AltitudeMeters>-2</AltitudeMeters></Trackpoint>
   </Track></Lap>
  </Activity>
  <Activity Sport="Running"><Lap><Track><Trackpoint><Time>2026-09-01T10:00:00Z</Time>
  </Trackpoint></Track></Lap></Activity>
 </Activities>
</TrainingCenterDatabase>"""


def test_tcx():
    ride = parse_tcx(TCX.format(sport="Biking").encode())
    assert ride.sport == "cycling" and len(ride.samples) == 5  # the second activity is left out
    first, last = ride.samples[0], ride.samples[-1]
    assert (first.hr, first.cadence, first.power, first.speed) == (120, 85, 210, 36.0)
    assert last.altitude == -2 and last.speed is None
    assert parse_tcx(TCX.format(sport="Other").encode(), "hiking").sport == "hiking"
    assert parse_tcx(TCX.format(sport="Other").encode()).sport == "other"


@pytest.mark.parametrize(
    ("name", "sport"),
    [
        ("Ride", "cycling"),
        ("Virtuelle Radfahrt", "cycling"),
        ("E-Mountain Bike Ride", "cycling"),
        ("Trail Run", "running"),
        ("Lauf", "running"),
        ("Hike", "hiking"),
        ("Wandern", "hiking"),
        ("Schneeschuhwandern", "hiking"),
        ("Walk", "hiking"),
        ("Nordic Ski", "skiing"),
        ("Skilanglauf", "skiing"),
        ("Water ski", "other"),
        ("Klettern", "other"),
        ("Weight Training", "other"),
        ("", None),
        (None, None),
    ],
)
def test_sport_from_name(name, sport):
    assert from_name(name) == sport
