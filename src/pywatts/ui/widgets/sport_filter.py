"""A drop-down to choose all sports, some or a single one."""

from __future__ import annotations

from collections.abc import Iterable

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QIcon, QMouseEvent, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QMenu, QToolButton, QWidget

from pywatts.core.sport import LABELS, SPORTS
from pywatts.ui import theme

ALL = frozenset(SPORTS)


def sports_text(selected: Iterable[str]) -> str:
    """'All sports', 'Cycling', 'Cycling and running', '3 sports'."""
    chosen = [s for s in SPORTS if s in set(selected)]
    if len(chosen) == len(SPORTS) or not chosen:
        return "All sports"
    if len(chosen) == 1:
        return LABELS[chosen[0]]
    if len(chosen) == 2:
        return f"{LABELS[chosen[0]]} and {LABELS[chosen[1]].lower()}"
    return f"{len(chosen)} sports"


def sport_icon(sport: str, size: int = 12) -> QIcon:
    """A plain square in the sport's colour."""
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(theme.SPORT_COLORS[sport]))
    return QIcon(pixmap)


def _check_pixmap(color: QColor, size: int, on: bool) -> QPixmap:
    scale = 3  # sharp on high-DPI screens
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    box = QRectF(1, 1, size - 2, size - 2)
    radius = size / 5
    if on:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(box, radius, radius)
        mark = QColor(theme.ON_ZONE if color.lightnessF() > 0.7 else "#ffffff")
        pen = QPen(mark, size / 7)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolyline(
            [
                QPointF(size * 0.27, size * 0.52),
                QPointF(size * 0.43, size * 0.68),
                QPointF(size * 0.74, size * 0.34),
            ]
        )
    else:
        fill = QColor(color)
        fill.setAlphaF(0.18)
        painter.setBrush(fill)
        painter.setPen(QPen(color, 1.5))
        painter.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    painter.end()
    return pixmap


def check_icon(color: str, size: int = 14) -> QIcon:
    """A box in `color`: filled with a check mark when on, a dim outline when off."""
    icon = QIcon()
    qcolor = QColor(color)
    for state, on in ((QIcon.State.On, True), (QIcon.State.Off, False)):
        pixmap = _check_pixmap(qcolor, size, on)
        for mode in (QIcon.Mode.Normal, QIcon.Mode.Active, QIcon.Mode.Selected):
            icon.addPixmap(pixmap, mode, state)
    return icon


class _StayOpenMenu(QMenu):
    """Toggling a sport keeps the menu open, so that several can be chosen in one go."""

    def mouseReleaseEvent(self, event: QMouseEvent | None) -> None:
        action = self.activeAction()
        if action is not None and action.isEnabled() and action.isCheckable():
            action.trigger()
            return
        super().mouseReleaseEvent(event)


class SportFilter(QToolButton):
    """All sports, or the ones clicked: a click on a sport while all are shown shows only it,
    further clicks add or remove sports, and removing the last one shows all again."""

    changed = pyqtSignal(object)  # frozenset of core.sport names

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._selected = ALL
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setToolTip("Sports shown")
        self.setAccessibleName("Sports")
        menu = _StayOpenMenu(self)
        self.all_action = QAction(check_icon(theme.PRIMARY), "All sports", menu)
        self.all_action.setCheckable(True)
        self.all_action.triggered.connect(lambda _on=False: self.set_selected(ALL, emit=True))
        menu.addAction(self.all_action)
        menu.addSeparator()
        self.actions_by_sport: dict[str, QAction] = {}
        for sport in SPORTS:
            action = QAction(check_icon(theme.SPORT_COLORS[sport]), LABELS[sport], menu)
            action.setCheckable(True)
            action.triggered.connect(lambda _on=False, s=sport: self._clicked(s))
            menu.addAction(action)
            self.actions_by_sport[sport] = action
        self.setMenu(menu)
        self._show()

    def selected(self) -> frozenset[str]:
        return self._selected

    def set_selected(self, sports: Iterable[str], emit: bool = False) -> None:
        """Nothing at all means everything."""
        chosen = frozenset(s for s in sports if s in ALL) or ALL
        changed = chosen != self._selected
        self._selected = chosen
        self._show()
        if emit and changed:
            self.changed.emit(chosen)

    def _clicked(self, sport: str) -> None:
        if self._selected == ALL:
            chosen = frozenset({sport})
        elif sport in self._selected:
            chosen = self._selected - {sport}
        else:
            chosen = self._selected | {sport}
        self.set_selected(chosen, emit=True)

    def _show(self) -> None:
        everything = self._selected == ALL
        self.all_action.blockSignals(True)
        self.all_action.setChecked(everything)
        self.all_action.blockSignals(False)
        for sport, action in self.actions_by_sport.items():
            action.blockSignals(True)
            action.setChecked(not everything and sport in self._selected)
            action.blockSignals(False)
        self.setText(sports_text(self._selected))
