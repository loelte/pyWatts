import pytest

from pywatts.core.metrics import (
    average,
    effort_load,
    hr_load,
    kilojoules,
    normalized_power,
)


def test_empty():
    assert average([]) == normalized_power([]) == kilojoules([]) == 0.0


def test_basics():
    assert average([100, 200]) == 150
    assert kilojoules([200] * 3600) == pytest.approx(720)
    assert kilojoules([200, 200], 0.5) == pytest.approx(0.2)


def test_normalized_power():
    assert normalized_power([100, 200]) == 150
    assert normalized_power([200] * 100) == pytest.approx(200)
    values = [100] * 60 + [300] * 60
    rolling = [sum(values[i : i + 30]) / 30 for i in range(len(values) - 29)]
    expected = (sum(v**4 for v in rolling) / len(rolling)) ** 0.25
    assert normalized_power(values) == pytest.approx(expected)


def test_hr_load():
    hour = 3600
    assert hr_load([170] * hour, 170, 50) == pytest.approx(100)  # one hour at threshold
    assert hr_load([110] * hour, 170, 50) == pytest.approx(25)
    assert hr_load([40] * hour, 170, 50) == 0  # below resting
    assert hr_load([250] * hour, 170, 50) == pytest.approx(225)  # capped at 1.5
    # gaps count as the average of the rest, but most must be known
    assert hr_load([170, None] * (hour // 2), 170, 50) == pytest.approx(100)
    assert hr_load([170, None, None] * (hour // 3), 170, 50) is None
    assert hr_load([], 170, 50) is None and hr_load([170], 50, 60) is None


def test_effort_load():
    assert effort_load(3600, 10) == pytest.approx(100)
    assert effort_load(3600, 7) == pytest.approx(72.25)
    assert effort_load(7200, 1) == pytest.approx(2 * 0.55**2 * 100)
    assert effort_load(3600, 99) == effort_load(3600, 10)
