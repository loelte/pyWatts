import csv
import io
import zipfile
from datetime import UTC, datetime

import pytest

from pywatts.storage import db
from pywatts.storage import strava_export as se
from pywatts.storage.import_files import read_files
from pywatts.storage.repo import Repo

from .test_xml_import import gpx, point

# The German export: headers translated, some twice.
HEADER = [f"col{i}" for i in range(104)]
HEADER[:4] = ["Aktivitäts-ID", "Aktivitätsdatum", "Name der Aktivität", "Aktivitätsart"]
HEADER[5], HEADER[12], HEADER[15] = "Verstrichene Zeit", "Dateiname", "Verstrichene Zeit"


def row(activity_id, date, title, kind, file="", elapsed="", moving="", distance="", hr=""):
    cells = [""] * len(HEADER)
    cells[:4] = [activity_id, date, title, kind]
    cells[5], cells[6], cells[12] = elapsed.split(".")[0], "13,68", file
    cells[15], cells[16], cells[17], cells[31] = elapsed, moving, distance, hr
    return cells


def csv_bytes(rows):
    out = io.StringIO()
    csv.writer(out).writerows([HEADER, *rows])
    return out.getvalue().encode()


ROWS = [
    row("1", "14.11.2026, 11:02:54", "Felsklettern", "Klettern", "", "14400.0", "14400.0", "0.0"),
    row("2", "31.08.2026, 16:44:00", "Abendlauf", "Lauf", "activities/2.gpx", "40.0", "40.0"),
    row(
        "3",
        "27.09.2026, 08:02:05",
        "Wanderung",
        "Wandern",
        "activities/3.gpx",
        "16536.0",
        "15000.0",
        "13688.2",
        "121.5",
    ),
    row("4", "kaputt", "Broken", "Lauf", "", "60.0"),
]


def export(tmp_path, root=""):
    path = tmp_path / "export.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"{root}activities.csv", csv_bytes(ROWS))
        z.writestr(f"{root}activities/2.gpx", gpx([point(0), point(30)], ""))
        z.writestr(f"{root}activities/3.gpx", b"<gpx><metadata/></gpx>")  # no track
        z.writestr(f"{root}activities/9.fit", b"x")  # not listed
        z.writestr(f"{root}routes/1.gpx", gpx([point(0)]))
    return path


@pytest.mark.parametrize("root", ["", "export_85/"])
def test_export(tmp_path, root):
    results = {r.name: r for r in read_files([export(tmp_path, root)])}
    assert set(results) == {
        "Felsklettern (1)",
        f"{root}activities/2.gpx",
        f"{root}activities/3.gpx",
        "Broken (4)",
        f"{root}activities/9.fit",
    }
    climb = results["Felsklettern (1)"].ride
    assert (climb.sport, climb.title, climb.samples, climb.duration_s) == (
        "other",
        "Felsklettern",
        [],
        14400,
    )
    assert climb.started_at_utc == datetime(2026, 11, 14, 11, 2, 54, tzinfo=UTC)
    assert climb.distance_m is None
    run = results[f"{root}activities/2.gpx"].ride
    assert (run.sport, run.title, len(run.samples)) == ("running", "Abendlauf", 2)
    hike = results[f"{root}activities/3.gpx"].ride  # from the list
    assert (hike.sport, hike.duration_s, hike.distance_m, hike.avg_hr) == (
        "hiking",
        15000,
        13688.2,
        121.5,
    )
    assert (hike.ended_at_utc - hike.started_at_utc).total_seconds() == 16536
    assert "date" in results["Broken (4)"].error
    assert results[f"{root}activities/9.fit"].error


def test_export_folder_is_imported_once(tmp_path):
    with zipfile.ZipFile(export(tmp_path)) as z:
        z.extractall(tmp_path / "folder")
    conn = db.open_db(tmp_path / "t.db")
    repo = Repo(conn)
    try:
        for _ in range(2):
            outcomes = [
                repo.import_session(r.ride, r.source, r.external_id, r.sha256).result
                for r in read_files([tmp_path / "folder"])
                if r.ride is not None
            ]
        assert outcomes == ["duplicate"] * 3
        by_title = {s.workout.name: s for s in repo.list_sessions()}
        hike = by_title["Wanderung"]
        assert (hike.sport, hike.duration_s, hike.distance_m, hike.avg_hr) == (
            "hiking",
            15000,
            13688.2,
            121.5,
        )
        assert hike.load and hike.source == "file" and not repo.has_samples(hike.id)
        assert by_title["Felsklettern"].load is None
        assert repo.has_samples(by_title["Abendlauf"].id)
    finally:
        conn.close()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("14.11.2026, 11:02:54", (2026, 11, 14, 11, 2, 54)),
        ("Nov 14, 2026, 11:02:54 AM", (2026, 11, 14, 11, 2, 54)),
        ("Nov 14, 2026, 12:02:54 AM", (2026, 11, 14, 0, 2, 54)),
        ("Dec 1, 2026, 1:05:00 PM", (2026, 12, 1, 13, 5, 0)),
        ("14. Okt. 2026, 07:00:00", (2026, 10, 14, 7, 0, 0)),
        ("2026-11-14 11:02:54", (2026, 11, 14, 11, 2, 54)),
        ("11/14/2026, 11:02:54", (2026, 11, 14, 11, 2, 54)),
        ("14/11/2026, 11:02", (2026, 11, 14, 11, 2, 0)),
        ("", None),
        ("31.02.2026, 10:00:00", None),
        ("gestern", None),
    ],
)
def test_dates(text, expected):
    got = se.parse_date(text)
    assert got == (None if expected is None else datetime(*expected, tzinfo=UTC))


def test_not_an_export():
    with pytest.raises(ValueError):
        se.read_entries(b"a,b\n1,2\n")
