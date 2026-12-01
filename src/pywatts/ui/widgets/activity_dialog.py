"""Enter an activity by hand, or change sport and title of an imported one."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from PyQt6.QtCore import QDateTime, QTime
from PyQt6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from pywatts.core.metrics import MAX_EFFORT, MIN_EFFORT
from pywatts.core.sport import LABELS, SPORTS
from pywatts.storage.repo import ManualActivity, SessionRow
from pywatts.ui import theme
from pywatts.ui.ride import KM_PER_MILE
from pywatts.ui.widgets.common import pad_spin_boxes
from pywatts.ui.widgets.sport_filter import sport_icon

MAX_TITLE = 120
EFFORT_HINT = "1 very easy · 4 steady · 7 hard · 10 all out. Used without heart rate."


def sport_combo() -> QComboBox:
    combo = QComboBox()
    for sport in SPORTS:
        combo.addItem(sport_icon(sport), LABELS[sport], sport)
    return combo


class ActivityDialog(QDialog):
    """New or manual: every field. imported: only sport and title."""

    def __init__(
        self,
        session: SessionRow | None = None,
        imperial: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._imperial = imperial
        self._imported = session is not None and not session.manual
        self.setWindowTitle(
            "Add activity" if session is None else f"Edit {session.workout.name}"[:80]
        )
        self.sport = sport_combo()
        self.title = QLineEdit()
        self.title.setMaxLength(MAX_TITLE)
        self.title.setPlaceholderText("e.g. Morning run")
        self.start = QDateTimeEdit()
        self.start.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.start.setCalendarPopup(True)
        self.start.setMaximumDateTime(QDateTime.currentDateTime().addDays(1))
        self.duration = QTimeEdit()
        self.duration.setDisplayFormat("H:mm")
        self.duration.setMinimumTime(QTime(0, 1))
        self.distance = QDoubleSpinBox()
        self.distance.setDecimals(1)
        self.distance.setRange(0, 9999)
        self.distance.setSuffix(" mi" if imperial else " km")
        self.distance.setSpecialValueText("not set")
        self.hr = QSpinBox()
        self.hr.setRange(0, 250)
        self.hr.setSuffix(" bpm")
        self.hr.setSpecialValueText("not set")
        self.effort = QSpinBox()
        self.effort.setRange(MIN_EFFORT - 1, MAX_EFFORT)
        self.effort.setSpecialValueText("not set")
        hint = QLabel(EFFORT_HINT)
        theme.set_role(hint, "muted")
        hint.setWordWrap(True)
        self.message = QLabel()
        self.message.setStyleSheet(f"color: {theme.ERROR}")
        self.message.setWordWrap(True)

        self.form = QFormLayout()
        self.form.addRow("Sport", self.sport)
        self.form.addRow("Title", self.title)
        for label, widget in (
            ("Start", self.start),
            ("Duration", self.duration),
            ("Distance", self.distance),
            ("Avg heart rate", self.hr),
            ("Effort", self.effort),
        ):
            self.form.addRow(label, widget)
            self.form.setRowVisible(widget, not self._imported)
        self.form.addRow("", hint)
        self.form.setRowVisible(hint, not self._imported)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(self.form)
        layout.addWidget(self.message)
        layout.addWidget(self.buttons)
        pad_spin_boxes(self)
        self._fill(session)

    def _fill(self, session: SessionRow | None) -> None:
        now = datetime.now().replace(second=0, microsecond=0)
        if session is None:
            self.start.setDateTime(QDateTime(now - timedelta(hours=1)))
            self.duration.setTime(QTime(1, 0))
            self.effort.setValue(5)
            return
        self.sport.setCurrentIndex(max(0, self.sport.findData(session.sport)))
        self.title.setText(session.workout.name)
        self.start.setDateTime(QDateTime(session.started_at_utc.astimezone().replace(tzinfo=None)))
        minutes = round((session.duration_s or 60) / 60)
        self.duration.setTime(QTime(min(23, minutes // 60), minutes % 60))
        km = (session.distance_m or 0) / 1000
        self.distance.setValue(km / KM_PER_MILE if self._imperial else km)
        self.hr.setValue(round(session.avg_hr or 0))
        self.effort.setValue(session.effort or 0)

    def chosen_sport(self) -> str:
        return self.sport.currentData()

    def activity(self) -> ManualActivity:
        """ValueError if a value is not valid."""
        start = self.start.dateTime().toPyDateTime().astimezone(UTC)
        time = self.duration.time()
        seconds = time.hour() * 3600 + time.minute() * 60
        distance = self.distance.value() * (KM_PER_MILE if self._imperial else 1.0)
        return ManualActivity(
            self.chosen_sport(),
            self.title.text(),
            start,
            float(seconds),
            distance * 1000 if distance else None,
            float(self.hr.value()) if self.hr.value() else None,
            self.effort.value() or None,
        )

    def _accept(self) -> None:
        if not self._imported:
            try:
                self.activity()
            except ValueError as e:
                self.message.setText(str(e).capitalize())
                return
        self.accept()
