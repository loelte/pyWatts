"""Past rides and other activities: list, detail chart, delete, add and edit by hand, FIT
export and Strava upload (rides only)."""

from __future__ import annotations

import re
from pathlib import Path

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QShowEvent
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pywatts.core.metrics import average
from pywatts.core.sport import LABELS
from pywatts.storage.repo import (
    SERVICES,
    UNITS,
    ManualActivity,
    Peak,
    Repo,
    Sample,
    SessionRow,
)
from pywatts.sync.service import SyncService
from pywatts.sync.strava import activity_url
from pywatts.ui import theme
from pywatts.ui.ride import KM_PER_MILE, NO_VALUE, mmss
from pywatts.ui.widgets.activity_dialog import ActivityDialog
from pywatts.ui.widgets.common import GAP, card, page_layout, text_label
from pywatts.ui.widgets.ride_chart import RideChart
from pywatts.ui.widgets.ride_peaks import RidePeaksPanel
from pywatts.ui.widgets.sport_filter import SportFilter, sport_icon

COLUMNS = ["Date", "Sport", "Activity", "Duration", "Distance", "Avg W", "Load", "Status"]
_NUMERIC = (3, 4, 5, 6)
_TITLE = 2
ONLY_RIDES = "Only rides recorded with a device can be exported and uploaded."
_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
_RESERVED = re.compile(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?", re.IGNORECASE)
_MAX_NAME_BYTES = 120


def sanitize_filename(name: str) -> str:
    """File name (no extension) valid on Windows, macOS and Linux."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", name)
    name = name.encode("utf-8", "ignore")[:_MAX_NAME_BYTES].decode("utf-8", "ignore")
    name = name.strip(" .")
    if _RESERVED.fullmatch(name):
        name = f"_{name}"
    return name or "ride"


def suggested_filename(session: SessionRow) -> str:
    local = session.started_at_utc.astimezone()
    return sanitize_filename(f"{local:%Y-%m-%d_%H%M}_{session.workout.name}") + ".fit"


def _num(value: float | None, unit: str = "") -> str:
    return NO_VALUE if value is None else f"{value:.0f}{unit}"


def pace(seconds: float | None, distance: float | None, unit: str = "km") -> str:
    """Minutes per km (or mile), e.g. 5:12 /km."""
    if not seconds or not distance:
        return NO_VALUE
    per = round(seconds / distance)
    return f"{per // 60}:{per % 60:02d} /{unit}"


def is_ride(session: SessionRow) -> bool:
    """A ride that may have samples; only those can be exported and uploaded."""
    return session.cycling and not session.manual


class HistoryPage(QWidget):
    def __init__(
        self, repo: Repo, sync: SyncService | None = None, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._repo = repo
        self._sync = sync
        self._sessions: list[SessionRow] = []
        self._shown_id: int | None = None
        self._imperial = False
        # Built when first shown; a tab switch with the same rows keeps table and chart.
        self._stale = True
        self._rows: list[SessionRow] = []  # as last read, unfiltered
        self._best: dict[int, Peak] | None = None  # best_peaks of the rows shown

        self.sport_filter = SportFilter()
        self.add_button = QPushButton("Add activity…")
        self.add_button.setToolTip("Enter an activity by hand, e.g. a hike without a device")
        self.edit_button = QPushButton("Edit…")
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        assert header is not None
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(_TITLE, QHeaderView.ResizeMode.Stretch)
        vertical = self.table.verticalHeader()
        assert vertical is not None
        vertical.hide()
        vertical.setDefaultSectionSize(34)
        self.table.setShowGrid(False)
        for col in range(len(COLUMNS)):
            align = _RIGHT if col in _NUMERIC else _LEFT
            self.table.horizontalHeaderItem(col).setTextAlignment(align)

        self.summary_label = text_label("muted")
        self.summary_label.setWordWrap(True)
        self.chart = RideChart()
        self.power_curve = self.chart.curves["power"]
        self.peaks = RidePeaksPanel()
        self.strava_button = QPushButton("Upload to Strava")
        self.export_button = QPushButton("Export .fit")
        self.delete_button = QPushButton("Delete")
        theme.set_role(self.delete_button, "danger")
        buttons = QHBoxLayout()
        buttons.addWidget(self.summary_label, 1)
        buttons.addWidget(self.edit_button)
        buttons.addWidget(self.strava_button)
        buttons.addWidget(self.export_button)
        buttons.addWidget(self.delete_button)

        detail = QWidget()
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(0, 4, 0, 0)
        detail_layout.setSpacing(GAP)
        detail_layout.addLayout(buttons)
        charts = QSplitter(Qt.Orientation.Horizontal)
        charts.addWidget(card(self.chart))
        charts.addWidget(card(self.peaks))
        charts.setChildrenCollapsible(False)
        charts.setStretchFactor(0, 3)
        charts.setStretchFactor(1, 1)
        charts.setSizes([720, 300])
        detail_layout.addWidget(charts, 1)
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.table)
        splitter.addWidget(detail)
        splitter.setChildrenCollapsible(False)
        layout = QVBoxLayout(self)
        page_layout(self, layout)
        top = QHBoxLayout()
        top.setSpacing(GAP)
        top.addWidget(text_label("title", "History"), 1)
        top.addWidget(self.sport_filter)
        top.addWidget(self.add_button)
        layout.addLayout(top)
        layout.addWidget(splitter, 1)

        self.table.itemSelectionChanged.connect(self._show_selected)
        self.sport_filter.changed.connect(lambda _s: self.refresh())
        self.add_button.clicked.connect(lambda: self.add_activity())
        self.edit_button.clicked.connect(lambda: self.edit_selected())
        self.strava_button.clicked.connect(lambda: self.upload_selected())
        self.export_button.clicked.connect(lambda: self.export_selected())
        self.delete_button.clicked.connect(lambda: self.delete_selected())
        self.strava_button.setVisible(sync is not None)
        if sync is not None:
            sync.uploads_changed.connect(lambda _id: self._update_strava())
            sync.connected_changed.connect(lambda _on: self._update_strava())

    # --- public ---
    def refresh(self) -> None:
        """Always rebuilds the list (and the shown activity)."""
        rows = self._read()
        if rows is not None:
            self._fill(rows)

    def _read(self) -> list[SessionRow] | None:
        """Rows and units setting; None (after a message) if the history cannot be read."""
        try:
            rows = self._repo.list_sessions()
        except Exception as exc:
            self.show_error(f"Could not load the history: {exc}")
            return None
        try:
            self._imperial = self._repo.get_setting(UNITS) == "imperial"
        except Exception:
            self._imperial = False
        return rows

    def _fill(self, rows: list[SessionRow]) -> None:
        self._rows = rows
        self._stale = False
        self._best = None
        sports = self.sport_filter.selected()
        # No end time means the ride is still being recorded.
        self._sessions = [s for s in rows if s.ended_at_utc is not None and s.sport in sports]
        selected = self._shown_id
        header = self.table.horizontalHeader()
        assert header is not None
        # With ResizeToContents every setItem on a shown table measures all cells again
        # (~20 ms each): fill with fixed columns, measure once at the end.
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.setUpdatesEnabled(False)
        self.table.blockSignals(True)
        try:
            self.table.clearSelection()
            self.table.setRowCount(len(self._sessions))
            for row, session in enumerate(self._sessions):
                self._fill_row(row, session)
            ids = [s.id for s in self._sessions]
            if selected in ids:
                self.table.selectRow(ids.index(selected))
        finally:
            self.table.blockSignals(False)
            header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(_TITLE, QHeaderView.ResizeMode.Stretch)
            self.table.setUpdatesEnabled(True)
        self._show_selected()

    def _fill_row(self, row: int, session: SessionRow) -> None:
        cells = [
            f"{session.started_at_utc.astimezone():%Y-%m-%d %H:%M}",
            LABELS[session.sport],
            session.workout.name,
            NO_VALUE if session.duration_s is None else mmss(session.duration_s),
            self._distance(session.distance_m),
            _num(session.avg_power) if session.cycling else NO_VALUE,
            _num(session.load),
            "by hand" if session.manual else session.status,
        ]
        for col, text in enumerate(cells):
            item = QTableWidgetItem(text)
            item.setTextAlignment(_RIGHT if col in _NUMERIC else _LEFT)
            if col == 1:
                item.setIcon(sport_icon(session.sport))
                item.setForeground(QColor(theme.SPORT_COLORS[session.sport]))
            self.table.setItem(row, col, item)

    def selected_session(self) -> SessionRow | None:
        model = self.table.selectionModel()
        rows = model.selectedRows() if model else []
        return self._sessions[rows[0].row()] if rows else None

    def add_activity(self) -> None:
        activity = self.ask_activity(None)
        if activity is None:
            return
        try:
            self._shown_id = self._repo.add_manual(activity)
        except Exception as exc:
            self.show_error(f"Could not add the activity: {exc}")
        self._show_sport(activity.sport)
        self.refresh()

    def edit_selected(self) -> None:
        """Every value of an activity entered by hand; sport and title of an import."""
        session = self.selected_session()
        if session is None or session.source == "pywatts":
            return
        activity = self.ask_activity(session)
        if activity is None:
            return
        try:
            if session.manual:
                self._repo.update_manual(session.id, activity)
            else:
                self._repo.edit_imported(session.id, activity.title, activity.sport)
        except Exception as exc:
            self.show_error(f"Could not change the activity: {exc}")
        self._show_sport(activity.sport)
        self.refresh()

    def _show_sport(self, sport: str) -> None:
        """The added or changed activity stays in the list."""
        if sport not in self.sport_filter.selected():
            self.sport_filter.set_selected({*self.sport_filter.selected(), sport})

    def delete_selected(self) -> None:
        session = self.selected_session()
        if session is None or not self.confirm_delete(session):
            return
        try:
            self._repo.delete_session(session.id)
        except Exception as exc:
            self.show_error(f"Could not delete the ride: {exc}")
        self.refresh()

    def export_selected(self) -> None:
        session = self.selected_session()
        if session is None or not self._has_file(session):
            return
        path = self.choose_export_path(suggested_filename(session))
        if path is None:
            return
        try:
            from pywatts.storage.fit_export import export_fit  # slow to load

            export_fit(session, self._repo.get_samples(session.id), path)
        except Exception as exc:
            self.show_error(f"Export failed: {exc}")

    def upload_selected(self) -> None:
        """Upload, or open the activity if it is on Strava already."""
        session = self.selected_session()
        if session is None or self._sync is None or not self._has_file(session):
            return
        try:
            upload = self._repo.get_upload(session.id)
            if upload is not None and upload.activity_id:
                self.open_url(activity_url(upload.activity_id))
            elif not self._sync.needs_confirmation(session) or self.confirm_upload(session):
                self._sync.upload(session.id)
        except Exception as exc:
            self.show_error(f"Upload failed: {exc}")
        self._update_strava()

    def _update_strava(self) -> None:
        session = self.selected_session()
        text, tip, enabled = "Upload to Strava", "", False
        if session is not None and not self._has_file(session):
            tip = ONLY_RIDES
        elif session is not None and self._sync is not None:
            try:
                upload = self._repo.get_upload(session.id)
            except Exception as exc:  # no dialog: this also runs in the background
                self.strava_button.setToolTip(str(exc))
                self.strava_button.setEnabled(False)
                return
            enabled = self._sync.connected
            tip = "" if enabled else "Connect to Strava on the Sync page first."
            if upload is not None and upload.activity_id:
                text, tip, enabled = "View on Strava", "", True
            elif upload is not None and upload.state == "failed":
                text, tip = "Retry upload", tip or upload.error or ""
            elif upload is not None:
                text, tip, enabled = "Uploading…", upload.error or "", False
        self.strava_button.setText(text)
        self.strava_button.setToolTip(tip)
        self.strava_button.setEnabled(enabled)

    def _has_file(self, session: SessionRow) -> bool:
        """A ride with samples: it can be exported and uploaded."""
        return is_ride(session) and self._repo.has_samples(session.id)

    # --- overridable dialogs ---
    def ask_activity(self, session: SessionRow | None) -> ManualActivity | None:
        """A new activity (session None) or the changed one. Of an import only sport and
        title count."""
        dialog = ActivityDialog(session, self._imperial, self)
        try:
            if dialog.exec() != ActivityDialog.DialogCode.Accepted:
                return None
            if session is not None and not session.manual:
                return ManualActivity(
                    dialog.chosen_sport(),
                    dialog.title.text(),
                    session.started_at_utc,
                    max(1.0, session.duration_s or 1.0),
                )
            return dialog.activity()
        finally:
            dialog.deleteLater()

    def confirm_upload(self, session: SessionRow) -> bool:
        answer = QMessageBox.question(
            self,
            "Upload ride",
            "This ride was imported and may be on Strava already. Upload it anyway?",
        )
        return answer == QMessageBox.StandardButton.Yes

    def open_url(self, url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))

    def confirm_delete(self, session: SessionRow) -> bool:
        what = "ride" if session.cycling else "activity"
        answer = QMessageBox.question(
            self, f"Delete {what}", f"Delete the selected {what}? This cannot be undone."
        )
        return answer == QMessageBox.StandardButton.Yes

    def choose_export_path(self, suggested: str) -> Path | None:
        dialog = QFileDialog(self, "Export ride", str(Path.home()), "FIT files (*.fit)")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setDefaultSuffix("fit")
        dialog.selectFile(suggested)
        accepted = dialog.exec() == QFileDialog.DialogCode.Accepted
        files = dialog.selectedFiles()
        dialog.deleteLater()
        return Path(files[0]) if accepted and files else None

    def show_error(self, text: str) -> None:
        QMessageBox.warning(self, "History", text)

    # --- detail ---
    def showEvent(self, event: QShowEvent | None) -> None:
        """Rebuilt only if something changed: a tab switch must not reload the ride."""
        super().showEvent(event)
        imperial = self._imperial
        rows = self._read()  # cheap: no samples
        if rows is not None and (self._stale or rows != self._rows or imperial != self._imperial):
            self._fill(rows)

    def _show_selected(self) -> None:
        session = self.selected_session()
        self.export_button.setEnabled(session is not None and self._has_file(session))
        self.export_button.setToolTip(
            ONLY_RIDES if session is not None and not self._has_file(session) else ""
        )
        self.delete_button.setEnabled(session is not None)
        own = session is not None and session.source == "pywatts"
        self.edit_button.setEnabled(session is not None and not own)
        self.edit_button.setToolTip("Rides recorded here cannot be changed." if own else "")
        self._update_strava()
        self.peaks.setVisible(session is None or session.cycling)
        if session is None:
            self._shown_id = None
            self.summary_label.setText("Select an activity to see its details.")
            self._plot([])
            return
        self._shown_id = session.id
        if not self._has_file(session):
            self._show_activity(session)
            return
        try:
            samples = self._repo.get_samples(session.id)
        except Exception as exc:
            self.summary_label.setText("")
            self._plot([])
            self.show_error(f"Could not load the ride: {exc}")
            return
        power = [s.power for s in samples if s.power is not None]
        hr = [s.hr for s in samples if s.hr is not None]
        stats = [
            session.workout.name,
            f"FTP {session.ftp_w} W",
            f"NP {_num(session.np, ' W')}",
            f"Load {_num(session.load)}",
            f"Avg {_num(average(power) if power else None, ' W')}",
            f"Max {_num(max(power, default=None), ' W')}",
            f"Avg HR {_num(average(hr) if hr else None, ' bpm')}",
            f"Max HR {_num(max(hr, default=None), ' bpm')}",
        ]
        if session.source in SERVICES:
            stats.append(f"Data from {session.source.capitalize()}")
        self.summary_label.setText("   ·   ".join(stats))
        self._plot(samples, has_target=session.source == "pywatts", session=session)

    def _show_activity(self, session: SessionRow) -> None:
        """Another sport, or entered by hand: no power, FTP or peaks."""
        samples: list[Sample] = []
        if not session.manual:
            try:
                samples = self._repo.get_samples(session.id)
            except Exception as exc:
                self.show_error(f"Could not load the activity: {exc}")
        hr = [s.hr for s in samples if s.hr is not None]
        unit = "mi" if self._imperial else "km"
        distance = (session.distance_m or 0) / 1000 / (KM_PER_MILE if self._imperial else 1)
        stats = [session.workout.name, LABELS[session.sport]]
        if session.distance_m:
            stats.append(self._distance(session.distance_m))
            if session.sport == "running":
                stats.append(pace(session.duration_s, distance, unit))
            elif session.duration_s:
                speed = distance / (session.duration_s / 3600)
                stats.append(f"{speed:.1f} {'mph' if self._imperial else 'km/h'}")
        stats.append(f"Load {_num(session.load)}")
        stats.append(f"Avg HR {_num(average(hr) if hr else session.avg_hr, ' bpm')}")
        if hr:
            stats.append(f"Max HR {_num(max(hr), ' bpm')}")
        if session.manual:
            stats.append("Entered by hand")
            if session.effort is not None:
                stats.append(f"Effort {session.effort}/10")
        elif session.source in SERVICES:
            stats.append(f"Data from {session.source.capitalize()}")
        self.summary_label.setText("   ·   ".join(stats))
        self._plot(samples, has_target=False)

    def _distance(self, meters: float | None) -> str:
        if not meters:
            return NO_VALUE
        if self._imperial:
            return f"{meters / 1000 / KM_PER_MILE:.1f} mi"
        return f"{meters / 1000:.1f} km"

    def _plot(
        self, samples: list[Sample], has_target: bool = True, session: SessionRow | None = None
    ) -> None:
        self.chart.set_samples(samples, has_target)
        ride: dict[int, float] = {}
        best = {}
        if session is not None:
            try:
                ride = self._repo.session_peaks(session.id)
                if self._best is None:
                    self._best = self._repo.best_peaks()
                best = self._best
            except Exception as exc:
                self.show_error(f"Could not load the best power: {exc}")
        self.peaks.set_peaks(ride, best, session.weight_kg if session else None)
