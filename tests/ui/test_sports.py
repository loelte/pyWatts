"""Other sports on the progress charts and the sport drop-down."""

from datetime import UTC, date, datetime, timedelta

import pytest

from pywatts.core.metrics import fitness_form
from pywatts.core.workout import Steady, Workout
from pywatts.storage.db import open_db
from pywatts.storage.repo import ManualActivity, Repo, Sample
from pywatts.ui import theme
from pywatts.ui.progress import ProgressPage, _daily
from pywatts.ui.widgets.power_curve import FormPlot, LoadPlot
from pywatts.ui.widgets.sport_filter import ALL, SportFilter, sports_text

TODAY = date(2026, 3, 8)  # a Sunday: 14 days are two whole weeks


@pytest.fixture
def repo(tmp_path):
    conn = open_db(tmp_path / "t.db")
    yield Repo(conn)
    conn.close()


def days(n=14):
    return [TODAY - timedelta(days=n - 1 - i) for i in range(n)]


def series(values):
    return {"load": values, "hours": [v / 100 for v in values], "distance": [0.0] * len(values)}


def test_filter_text_and_choice(qtbot):
    box = SportFilter()
    qtbot.addWidget(box)
    actions = box.actions_by_sport

    def checked():
        return [s for s, a in actions.items() if a.isChecked()]

    assert box.text() == "All sports" and box.selected() == ALL
    assert box.all_action.isChecked() and checked() == []  # all, not every single sport
    with qtbot.waitSignal(box.changed) as signal:
        actions["running"].trigger()  # from all: only this one
    assert signal.args == [frozenset({"running"})] and box.text() == "Running"
    assert not box.all_action.isChecked() and checked() == ["running"]
    actions["hiking"].trigger()  # adds
    assert box.selected() == {"running", "hiking"} and checked() == ["running", "hiking"]
    actions["running"].trigger()  # removes
    assert box.selected() == {"hiking"} and checked() == ["hiking"]
    with qtbot.waitSignal(box.changed) as signal:
        actions["hiking"].trigger()  # never nothing
    assert signal.args == [ALL] and box.selected() == ALL
    assert box.all_action.isChecked() and checked() == []
    with qtbot.assertNotEmitted(box.changed):
        box.set_selected({"cycling"})
    assert box.text() == "Cycling" and checked() == ["cycling"]
    assert not box.all_action.isChecked()
    box.set_selected({"running", "cycling"})
    assert box.text() == "Cycling and running"
    with qtbot.waitSignal(box.changed) as signal:
        box.all_action.trigger()
    assert signal.args == [ALL] and box.selected() == ALL and box.all_action.isChecked()
    box.all_action.trigger()  # again: stays all, stays checked
    assert box.selected() == ALL and box.all_action.isChecked() and checked() == []
    assert sports_text(["hiking"]) == "Hiking"


def test_load_bars_are_stacked_by_sport(qtbot):
    plot = LoadPlot()
    qtbot.addWidget(plot)
    n = 14
    plot.set_sport_days(
        days(n), {"cycling": series([10.0] * n), "running": series([5.0] * n)}, "km"
    )
    plot.set_period("week")
    assert plot.bars()[1] == [70.0 + 35.0, 70.0 + 35.0]
    assert plot.sport_bars() == {"cycling": [70.0, 70.0], "running": [35.0, 35.0]}
    run_bars = plot._bars["running"].opts
    assert list(run_bars["y0"]) == [70.0, 70.0] and list(run_bars["height"]) == [35.0, 35.0]
    texts = [e.text for e in plot.legend_entries()]
    assert texts[:2] == ["Cycling", "Running"]
    plot.sport_filter.set_selected({"running"}, emit=True)
    assert plot.sports == {"running"} and plot.bars()[1] == [35.0, 35.0]
    assert list(plot._bars["running"].opts["y0"]) == [0.0, 0.0]
    assert len(plot._bars["cycling"].opts["height"]) == 0
    assert plot.daily()[2] == [5.0] * n  # the FFT follows the choice
    assert "running" in plot.subtitle()
    assert plot.legend_entries()[0].color == theme.SCREEN_CHART.sports["running"]
    copy = plot.clone(theme.PRINT_CHART)
    assert copy.sports == {"running"} and copy.bars() == plot.bars()
    assert copy.legend_entries()[0].color == theme.PRINT_SPORT_COLORS["running"]


def test_form_follows_the_chosen_sports(qtbot):
    plot = FormPlot()
    qtbot.addWidget(plot)
    n = 14
    loads = {"cycling": [50.0] * n, "hiking": [20.0] * n}
    plot.set_loads(days(n), loads)
    assert plot._values == fitness_form([70.0] * n)
    plot.set_sports(frozenset({"cycling"}))
    assert plot._values == fitness_form([50.0] * n)
    assert "Cycling only" in plot.summary.text() and plot.sport_filter.text() == "Cycling"
    assert [e.text for e in plot.legend_entries()][-1] == "Form (fitness - fatigue)"
    copy = plot.clone(theme.PRINT_CHART)
    assert copy._values == plot._values and len(copy.plots()) == 1


def test_export_of_form(qtbot):
    from pywatts.ui.widgets.chart_export import HEIGHT, WIDTH, render_chart

    plot = FormPlot()
    qtbot.addWidget(plot)
    plot.set_loads(days(), {"cycling": [50.0] * 14, "running": [30.0] * 14})
    image = render_chart(plot, "Alex")
    assert (image.width(), image.height()) == (WIDTH, HEIGHT)


def test_daily_by_sport():
    def row(sport, day, load):
        start = datetime.combine(day, datetime.min.time()).astimezone(UTC) + timedelta(hours=12)
        return type(
            "S",
            (),
            {
                "sport": sport,
                "started_at_utc": start,
                "load": load,
                "duration_s": 3600,
                "distance_m": 10000,
            },
        )()

    rides = [row("cycling", TODAY - timedelta(days=2), 80), row("running", TODAY, 40)]
    all_days, by_sport = _daily(rides, TODAY)
    assert len(all_days) == 3
    assert by_sport["cycling"]["load"] == [80, 0, 0]
    assert by_sport["running"]["load"] == [0, 0, 40]
    assert by_sport["running"]["distance"] == [0, 0, 10]


def test_progress_page_with_other_sports(repo, qtbot):
    page = ProgressPage(repo)
    qtbot.addWidget(page)
    sid = repo.start_session(Workout("W", [Steady(600, 1)]), 200)
    repo.add_samples(sid, [Sample(float(t), 200, None, None, 0, 36.0) for t in range(600)])
    repo.finish_session(sid, "completed")
    now = datetime.now(UTC)
    repo.add_manual(
        ManualActivity("running", "Run", now - timedelta(hours=3), 3600, 10000, None, 7)
    )
    repo.add_manual(ManualActivity("hiking", "", now - timedelta(days=1), 7200, None, None, 3))
    page.show()
    page.refresh()
    text = page.volume.text()
    assert "1 ride, 1 run, 1 hike" in text and "120 kJ" in text  # kJ of rides only
    assert set(page.load.shown_sports()) == {"cycling", "running", "hiking"}
    assert sum(page.load.bars()[1]) == pytest.approx(sum(s.load for s in repo.list_sessions()))
    # the power curve stays cycling only
    assert set(page.curve._best) and all(p.watts == 200 for p in page.curve._best.values())
