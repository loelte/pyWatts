from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from pywatts.core.workout import Steady, Workout
from pywatts.storage.db import open_db
from pywatts.storage.repo import ImportedRide, ManualActivity, Repo, Sample
from pywatts.ui.history import HistoryPage, sanitize_filename


@pytest.fixture
def repo(tmp_path):
    conn = open_db(tmp_path / "t.db")
    yield Repo(conn)
    conn.close()


@pytest.fixture
def page(repo, qtbot):
    p = HistoryPage(repo)
    p.errors = []
    p.show_error = p.errors.append
    qtbot.addWidget(p)
    return p


def add(repo, name="A/B: test", n=60, finish=True, power=200, hr=None):
    sid = repo.start_session(Workout(name, [Steady(60, 1.0)]), 200)
    repo.add_samples(sid, [Sample(float(t), power, 90.0, hr, 200, 30.0) for t in range(n)])
    if finish:
        repo.finish_session(sid, "completed")
    return sid


def test_list_and_detail(repo, page):
    add(repo)
    add(repo, "in progress", finish=False)
    page.refresh()
    assert page.table.rowCount() == 1
    cells = [page.table.item(0, c).text() for c in range(8)]
    assert cells[1:3] == ["Cycling", "A/B: test"]
    assert cells[4:] == ["0.5 km", "200", "2", "completed"]
    assert cells[3] in ("00:59", "01:00")
    assert not page.export_button.isEnabled()
    page.table.selectRow(0)
    text = page.summary_label.text()
    assert "NP 200 W" in text and "Avg 200 W" in text and "Max 200 W" in text
    assert len(page.power_curve.getData()[0]) == 60
    page.refresh()
    assert page.selected_session() is not None


def test_missing_data(repo, page):
    add(repo, power=None)
    page.refresh()
    page.table.selectRow(0)
    assert "NP --" in page.summary_label.text()


def test_delete(repo, page):
    add(repo)
    page.refresh()
    page.table.selectRow(0)
    page.confirm_delete = lambda _s: False
    page.delete_button.click()
    assert page.table.rowCount() == 1
    page.confirm_delete = lambda _s: True
    page.delete_button.click()
    assert page.table.rowCount() == 0 and repo.list_sessions() == []
    assert not page.delete_button.isEnabled()


def test_export(repo, page, tmp_path):
    add(repo)
    page.refresh()
    page.table.selectRow(0)
    seen = []

    def choose(name):
        seen.append(name)
        return tmp_path / name

    page.choose_export_path = choose
    page.export_button.click()
    assert page.errors == []
    assert seen[0].endswith("_A_B_ test.fit") and (tmp_path / seen[0]).stat().st_size > 0
    page.choose_export_path = lambda _n: Path(tmp_path / "missing" / "x.fit")
    page.export_button.click()
    assert len(page.errors) == 1
    page.choose_export_path = lambda _n: None
    page.export_button.click()
    assert len(page.errors) == 1


def test_sanitize():
    assert sanitize_filename('a<>:"/\\|?*\n b. ') == "a__________ b"
    assert sanitize_filename("CON") == "_CON"
    assert sanitize_filename("...") == "ride"
    assert len(sanitize_filename("ü" * 500).encode()) <= 120


def _add_rich(repo, altitude=None, cadence=90.0, speed=30.0, hr=140):
    sid = repo.start_session(Workout("rich", [Steady(60, 1.0)]), 200)
    repo.add_samples(
        sid,
        [
            Sample(
                float(t),
                200,
                cadence,
                hr,
                200,
                speed,
                0,
                None if altitude is None else altitude + t,
            )
            for t in range(60)
        ],
    )
    repo.finish_session(sid, "completed")
    return sid


def test_chart_only_offers_channels_with_data(repo, page):
    _add_rich(repo, cadence=None, speed=None, hr=None)
    page.refresh()
    page.table.selectRow(0)
    assert page.chart.available() == ["target", "power"]
    assert page.chart._cells["hr"].isHidden()
    assert page.chart._cells["power"].isVisibleTo(page.chart)
    assert page.chart._cells["altitude"].isHidden()


def test_chart_channels_and_axes(repo, page):
    _add_rich(repo, altitude=-5.0)
    page.refresh()
    page.table.selectRow(0)
    chart = page.chart
    assert set(chart.available()) == {"target", "power", "hr", "cadence", "speed", "altitude"}
    assert chart.curves["altitude"].getData()[1][0] == -5.0
    chart.checkboxes["speed"].setChecked(False)
    assert "speed" not in chart.shown() and not chart.curves["speed"].isVisible()
    assert chart.side("power") == "left" and chart.side("hr") == "right"
    chart.set_side("hr", "left")
    chart.set_side("power", "right")
    assert chart.side("hr") == "left"
    assert chart.curves["hr"] in chart._left.addedItems
    assert chart.curves["power"] in chart._right.addedItems
    # choices survive the next ride
    page.refresh()
    assert chart.side("hr") == "left" and not chart.checkboxes["speed"].isChecked()


def test_best_power_panel(repo, page):
    _add_rich(repo)
    page.refresh()
    page.table.selectRow(0)
    table = page.peaks.table
    assert table.rowCount() > 0
    assert table.item(0, 0).text() == "3 s" and table.item(0, 1).text() == "200"
    assert table.item(0, 3).text() == "100%"
    assert len(page.peaks._ride.getData()[0]) == table.rowCount()
    page.table.clearSelection()
    assert page.peaks.table.rowCount() == 0


def test_width_does_not_depend_on_the_channels(repo, page, qtbot):
    from PyQt6.QtWidgets import QApplication, QSplitter

    _add_rich(repo, altitude=1234.0)  # all channels
    add(repo)
    page.refresh()
    page.resize(900, 700)
    with qtbot.waitExposed(page):
        page.show()
    charts = next(
        s
        for s in page.findChildren(QSplitter)
        if s.isAncestorOf(page.chart) and s.count() == 2 and not s.isAncestorOf(page.table)
    )
    seen = set()
    channels = set()
    for row in (0, 1, 0):
        page.table.selectRow(row)
        QApplication.processEvents()
        channels.add(len(page.chart.available()))
        seen.add((page.width(), page.minimumSizeHint().width() <= 900, *charts.sizes()))
    assert len(channels) == 2
    assert len(seen) == 1 and next(iter(seen))[1]


def test_flow_layout(qtbot):
    from PyQt6.QtWidgets import QLabel, QWidget

    from pywatts.ui.widgets.common import FlowLayout

    box = QWidget()
    qtbot.addWidget(box)
    flow = FlowLayout(spacing=10)
    box.setLayout(flow)
    labels = [QLabel() for _ in range(3)]
    for label in labels:
        label.setFixedSize(100, 20)
        flow.addWidget(label)
    box.resize(250, 100)
    box.show()
    assert [(w.x(), w.y()) for w in labels] == [(0, 0), (110, 0), (0, 30)]
    assert flow.heightForWidth(250) == 50 and flow.heightForWidth(320) == 20
    assert flow.minimumSize().width() == 100
    labels[0].hide()  # takes no room
    flow.activate()
    assert [(w.x(), w.y()) for w in labels[1:]] == [(0, 0), (110, 0)]
    assert flow.itemAt(5) is None and flow.takeAt(5) is None


def test_window_never_covers_the_taskbar():
    from PyQt6.QtCore import QMargins, QRect, QSize

    from pywatts.ui.main_window import SIZE, fitted

    frame = QMargins(7, 30, 7, 7)
    small = QRect(0, 0, 1280, 752)
    rect = fitted(SIZE, frame, small)
    assert small.contains(rect.marginsAdded(frame))
    assert rect.width() == SIZE.width() and rect.height() == 752 - 37
    beside = QRect(60, 0, 2500, 1400)  # taskbar on the left: full size
    rect = fitted(SIZE, frame, beside)
    assert rect.size() == SIZE and beside.contains(rect.marginsAdded(frame))
    assert fitted(QSize(400, 300), frame, small).size() == QSize(400, 300)


START = datetime(2026, 3, 1, 9, tzinfo=UTC)


def import_run(repo, sport="running", seconds=600):
    samples = [Sample(float(t), 250, 85.0, 150, 0, 12.0) for t in range(seconds)]
    ride = ImportedRide(
        START, START + timedelta(seconds=seconds), "Garmin run", samples, sport=sport
    )
    return repo.import_session(ride, "garmin", "1", "sha").session_id


def test_other_sports_and_filter(repo, page):
    add(repo)
    run = import_run(repo)
    page.refresh()
    assert page.table.rowCount() == 2
    row = [s.id for s in page._sessions].index(run)
    assert page.table.item(row, 1).text() == "Running"
    assert page.table.item(row, 5).text() == "--"  # running power is not shown as watts
    page.table.selectRow(row)
    text = page.summary_label.text()
    assert "Running" in text and "2.0 km" in text and "5:00 /km" in text
    assert "Avg HR 150 bpm" in text and "FTP" not in text
    assert not page.export_button.isEnabled() and not page.peaks.isVisibleTo(page)
    assert page.edit_button.isEnabled()
    page.sport_filter.set_selected({"cycling"}, emit=True)
    assert page.table.rowCount() == 1 and page._sessions[0].cycling
    page.table.selectRow(0)
    assert page.export_button.isEnabled() and not page.edit_button.isEnabled()
    page.sport_filter.set_selected({"hiking"}, emit=True)
    assert page.table.rowCount() == 0


def test_change_sport_of_an_import(repo, page):
    run = import_run(repo, sport="other")
    page.refresh()
    page.table.selectRow(0)
    page.ask_activity = lambda s: ManualActivity("skiing", "Tour", s.started_at_utc, 60)
    page.edit_button.click()
    row = repo.get_session(run)
    assert (row.sport, row.workout.name) == ("skiing", "Tour")
    assert page.table.item(0, 1).text() == "Skiing"


def test_import_without_samples(repo, page):
    """E.g. listed in a Strava export without a file: no export, its numbers are shown."""
    ride = ImportedRide(
        START,
        START + timedelta(hours=2),
        "Ride",
        [],
        duration_s=3600,
        distance_m=30000,
        avg_hr=150,
    )
    sid = repo.import_session(ride, "file", "sha256:x", "x").session_id
    load = repo.get_session(sid).load
    assert load and repo.get_session(sid).duration_s == 3600
    page.refresh()
    page.table.selectRow(0)
    text = page.summary_label.text()
    assert "30.0 km" in text and "30.0 km/h" in text and "Avg HR 150 bpm" in text
    assert not page.export_button.isEnabled() and page.edit_button.isEnabled()
    page.ask_activity = lambda s: ManualActivity("running", "Run", s.started_at_utc, 60)
    page.edit_button.click()
    row = repo.get_session(sid)
    assert (row.sport, row.load, row.duration_s) == ("running", load, 3600)
    assert page.errors == []


def test_add_and_edit_by_hand(repo, page):
    page.sport_filter.set_selected({"cycling"}, emit=True)
    hike = ManualActivity("hiking", "Hill", START, 5400, 12000, None, 6)
    page.ask_activity = lambda _s: hike
    page.add_button.click()
    assert "hiking" in page.sport_filter.selected()  # the new one is shown
    (session,) = page._sessions
    assert page.selected_session() == session and session.manual
    assert page.table.item(0, 7).text() == "by hand"
    text = page.summary_label.text()
    assert "Entered by hand" in text and "Effort 6/10" in text and "12.0 km" in text
    assert not page.export_button.isEnabled() and page.edit_button.isEnabled()
    page.ask_activity = lambda s: ManualActivity("running", "Run", s.started_at_utc, 1800)
    page.edit_button.click()
    assert repo.get_session(session.id).sport == "running"
    assert repo.get_session(session.id).load is None  # neither heart rate nor effort
    page.ask_activity = lambda _s: None
    page.edit_button.click()
    assert repo.get_session(session.id).workout.name == "Run"


def test_activity_dialog(qtbot):
    from pywatts.ui.widgets.activity_dialog import ActivityDialog

    dialog = ActivityDialog(imperial=True)
    qtbot.addWidget(dialog)
    dialog.sport.setCurrentIndex(dialog.sport.findData("running"))
    dialog.distance.setValue(5)
    dialog.hr.setValue(150)
    activity = dialog.activity()
    assert activity.sport == "running" and activity.duration_s == 3600
    assert activity.distance_m == pytest.approx(5 * 1609.344)
    assert (activity.avg_hr, activity.effort) == (150, 5)
    dialog.hr.setValue(10)
    dialog.buttons.accepted.emit()
    assert dialog.message.text() and dialog.result() == 0


# --- loading ---


class _Spy:
    """Counts the calls of some repo methods."""

    def __init__(self, repo, *names):
        self.calls = {name: 0 for name in names}
        for name in names:
            real = getattr(repo, name)

            def wrapped(*args, _real=real, _name=name, **kwargs):
                self.calls[_name] += 1
                return _real(*args, **kwargs)

            setattr(repo, name, wrapped)


def test_built_only_when_shown(repo, qtbot):
    add(repo)
    spy = _Spy(repo, "list_sessions", "get_samples", "best_peaks")
    page = HistoryPage(repo)
    qtbot.addWidget(page)
    assert spy.calls == {"list_sessions": 0, "get_samples": 0, "best_peaks": 0}
    assert page.table.rowCount() == 0
    with qtbot.waitExposed(page):
        page.show()
    assert page.table.rowCount() == 1 and spy.calls["list_sessions"] == 1


def test_tab_switch_keeps_the_shown_ride(repo, qtbot):
    from PyQt6.QtWidgets import QHeaderView

    add(repo)
    add(repo, "second")
    spy = _Spy(repo, "get_samples", "best_peaks")
    page = HistoryPage(repo)
    qtbot.addWidget(page)
    with qtbot.waitExposed(page):
        page.show()
    page.table.selectRow(0)
    page.table.selectRow(1)
    assert spy.calls == {"get_samples": 2, "best_peaks": 1}  # best power read once
    item = page.table.item(1, 0)
    page.hide()
    page.show()  # same rows: nothing is read again
    assert spy.calls["get_samples"] == 2 and page.table.item(1, 0) is item
    header = page.table.horizontalHeader()
    assert header.sectionResizeMode(0) == QHeaderView.ResizeMode.ResizeToContents
    assert header.sectionResizeMode(2) == QHeaderView.ResizeMode.Stretch
    page.hide()
    add(repo, "third")  # e.g. imported meanwhile
    spy.calls = dict.fromkeys(spy.calls, 0)  # finishing the ride reads its samples
    page.show()
    assert page.table.rowCount() == 3 and spy.calls["get_samples"] == 1
    assert page.selected_session().workout.name == "A/B: test"
    page.hide()
    repo.set_setting("units", "imperial")
    page.show()
    assert page.table.item(0, 4).text() == "0.3 mi"
    page.refresh()  # always rebuilds
    assert spy.calls == {"get_samples": 3, "best_peaks": 3}


# --- chart range ---


def _chart_samples(power):
    return [Sample(float(t), power, None, 140, 0, 30.0) for t in range(0, 3601, 10)]


@pytest.mark.parametrize("power", [None, 200])
def test_chart_x_covers_the_ride(qtbot, power):
    from PyQt6.QtWidgets import QApplication

    from pywatts.ui.widgets.ride_chart import RideChart

    chart = RideChart()
    qtbot.addWidget(chart)
    chart.resize(800, 400)
    with qtbot.waitExposed(chart):
        chart.show()
    chart.set_samples(_chart_samples(power), has_target=False)
    QApplication.processEvents()

    def covered():
        lo, hi = chart._left.viewRange()[0]
        return lo <= 0 and 60 <= hi < 65 and lo > -5

    assert covered()
    if power is not None:
        chart.set_side("power", "right")
        QApplication.processEvents()
        assert all(chart.side(k) == "right" for k in chart.shown())
        assert covered()
    chart._left.setXRange(10, 20, padding=0)  # zoomed in, then the "A" button
    chart.plot.getPlotItem().autoBtn.clicked.emit(chart.plot.getPlotItem().autoBtn)
    assert covered()
    lo, hi = chart._right.viewRange()[1]
    assert lo <= 30 <= hi  # speed fitted on the right
