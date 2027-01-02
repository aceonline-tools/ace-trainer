"""The window. It shows what the worker says and passes on what the player asks."""
from __future__ import annotations

import json
import os
import re
import signal
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QMenu, QMessageBox, QPushButton, QScrollArea, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from acetrainer.farm_fields import FarmFields
from acetrainer.overlay import PLACES, Labels, Overlay, time_text, won_text
from acetrainer.route import RouteError, Store, continues
from acetrainer.shop import PRICE
from acetrainer.store import FULL, KEEP
from acetrainer.streets import CITIES
from acetrainer.zoom import CHANGED

VERSION = "0.24.0"
ACCENT = "#4f46e5"
GOOD, WAIT, BAD, QUIET = "#16a34a", "#d97706", "#e11d48", "#808080"      # readable on light and dark
LEAST = 120             # pixels of a tab that stay in view however low the window is
LINGER = 100            # refreshes (10 s) a result stays above the game when nothing is going on

STYLE = f"""
QFrame#card {{ background: palette(base); border: 1px solid rgba(128, 128, 128, 70); border-radius: 10px; }}
QLabel#head {{ font-size: 18px; font-weight: 600; }}
QLabel#order {{ font-weight: 600; }}
QLabel#quiet {{ color: {QUIET}; }}
QPushButton {{ padding: 6px 14px; }}
QPushButton#main {{ font-size: 15px; font-weight: 600; padding: 10px; border-radius: 8px;
                    border: 1px solid rgba(128, 128, 128, 120); }}
QPushButton#main:hover {{ background: rgba(128, 128, 128, 40); }}
QPushButton#main[start="true"] {{ background: {ACCENT}; border-color: {ACCENT}; color: white; }}
QPushButton#main[start="true"]:hover {{ background: #6366f1; }}
QPushButton#main[start="true"]:disabled {{ background: rgba(128, 128, 128, 60); border-color: transparent;
                                           color: {QUIET}; }}
QPushButton#step {{ border: none; border-radius: 6px; padding: 0; text-align: left; }}
QPushButton#step:hover, QPushButton#step:focus {{ background: rgba(128, 128, 128, 30); }}
"""


def data_folder():
    return Path(os.environ.get("APPDATA") or Path.home() / ".config") / "AceTrainer"


def report_text(status, report, log=(), walk=()):
    """Text for Copy report: what is needed to see why a flight went wrong. No name, ID or paths."""
    lines = [f"AceTrainer {VERSION}", f"Game: {status.game}", f"Now: {status.mode}, training {'on' if status.watching else 'off'}. {status.text}"]
    if status.state:
        s = status.state
        lines.append(f"Ship: position {[round(v) for v in s.pos]}, map {s.map}, nation {s.nation or 'unknown'}, HP {s.hp:.0f}/{s.hp_max}, shield {s.shield:.0f}, state {s.phase}")
    if status.gear:
        gear = status.gear
        lines.append(f"Gear: {gear.weapons}, in use {sorted(gear.using)}, quick slots {[n for n in gear.slots if n]}, "
                     f"page {gear.page + 1}, {status.boxes} ammo boxes")
    if status.view:
        lines.append(f"Camera view: {status.view}")
    lines += [f"{at - log[0][0]:7.1f} s  {what}" for at, what in log]
    if report:
        route, trace = report["route"], report["trace"]
        lines += [f"Last flight: {report['ended']}",
                  f"Route: {len(route.points)} points, {route.length:.0f} m, map {route.map}, "
                  f"from {[round(v) for v in route.points[0]]} to {[round(v) for v in route.points[-1]]}",
                  "time x y z | direction | cursor x y | brake | along | off"]
        every = max(1, len(trace) // 100)
        rows = trace[:-20:every] + trace[-20:]          # the whole flight thinned out, and the end in full
        lines += [" ".join(map(str, row)) for row in rows]
    if walk:
        start = log[0][0] if log else 0.0
        lines += ["Last walk in the city:", "time x y z | direction x z | towards x z | left | misses | clicked at"]
        lines += [" ".join(map(str, (round(at - start, 1), *row))) for at, *row in walk[-150:]]
    return "\n".join(lines)


def headline(s):
    """A few words for what is going on, and their colour."""
    if not s.connected:
        return "Not connected", WAIT
    if s.good is False:
        return "Needs you", BAD
    if s.mode == "flying":
        return ("At your spot", GOOD) if s.good else ("Flying to your spot", GOOD)
    return {"recording": ("Recording the route", ACCENT),
            "respawning": ("Respawning", WAIT), "leaving": ("Going to the warehouse", GOOD), "city": ("Going back in from the city", GOOD),
            "farming": ("Farming", GOOD), "waiting": ("Click into the game", WAIT)}.get(
                s.mode, ("Training is on", GOOD) if s.watching or s.going_back else ("Ready", QUIET))


def missile_text(missiles):
    """'3 missiles   behind left   240 m   1.1 s': how many, and the most urgent one."""
    if not missiles:
        return ""
    first = missiles[0]
    parts = [f"{len(missiles)} missile{'s' if len(missiles) > 1 else ''}", first.where, f"{first.away:.0f} m"]
    return "   ".join(parts + ([f"{first.seconds:.1f} s"] if first.seconds is not None else []))


def label(text="", wrap=True, name="quiet"):
    out = QLabel(text)
    out.setObjectName(name)
    out.setWordWrap(wrap)
    return out


def row(*widgets, stretch=True):
    out = QHBoxLayout()
    out.setSpacing(8)
    for widget in widgets:
        out.addWidget(widget)
    if stretch:
        out.addStretch(1)
    return out


class Page(QWidget):
    """A tab that asks for as much room as it was given, so the tab that is not shown does not count."""
    room = 0

    def minimumSizeHint(self):
        return QSize(0, self.room)

    sizeHint = minimumSizeHint

    def hasHeightForWidth(self):
        return False                    # else Windows keeps the window high enough for the tab that is not shown


class Scroll(QScrollArea):
    """A tab that is as high as its Page needs, and scrolls where the screen has less room than that."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidget(page)
        page.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)
        for field in page.findChildren(QWidget):
            if isinstance(field, (QComboBox, QAbstractSpinBox)):
                field.setFocusPolicy(Qt.FocusPolicy.StrongFocus)        # not by the wheel
                field.installEventFilter(self)

    def sizeHint(self):
        return QSize(0, self.page.room)

    def minimumSizeHint(self):
        return QSize(0, min(self.page.room, LEAST))

    def eventFilter(self, field, event):
        """The wheel scrolls the tab. It changes a field only after a click into it."""
        if event.type() == QEvent.Type.Wheel and not field.hasFocus():
            event.ignore()
            return True
        return super().eventFilter(field, event)


class Step(QWidget):
    """One step of the setup: a line with its state, and what to do when it is open."""

    def __init__(self, number, title, *content):
        super().__init__()
        self.number, self.done = number, None
        self.line = QPushButton()
        self.line.setObjectName("step")
        self.line.setAccessibleName(title)
        self.line.setMinimumHeight(36)
        self.mark, self.about, self.arrow = QLabel(), label(wrap=False), label(wrap=False)
        self.mark.setFixedWidth(18)
        self.mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name = QLabel(title)
        name.setStyleSheet("font-weight: 600")
        inside = QHBoxLayout(self.line)
        inside.setContentsMargins(8, 0, 10, 0)
        inside.setSpacing(8)
        self.arrow.setStyleSheet("font-size: 16px")
        for widget in (self.mark, name):
            inside.addWidget(widget)
        inside.addStretch(1)
        inside.addWidget(self.about)
        inside.addWidget(self.arrow)
        for widget in (self.mark, name, self.about, self.arrow):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.body = QWidget()
        box = QVBoxLayout(self.body)
        box.setContentsMargins(34, 2, 10, 12)
        box.setSpacing(10)
        for part in content:
            box.addWidget(part) if isinstance(part, QWidget) else box.addLayout(part)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(self.line)
        box.addWidget(self.body)
        self.open(False)

    def open(self, on):
        self.body.setVisible(on)
        self.arrow.setText("▴" if on else "▾")
        self.updateGeometry()                   # else the tab goes on with the old height

    def show_state(self, done, about, colour=QUIET):
        self.about.setText(about)
        self.about.setStyleSheet(f"color: {colour}")
        if done != self.done:
            self.done = done
            self.mark.setText("✓" if done else str(self.number))
            self.mark.setStyleSheet(f"color: {GOOD if done else QUIET}; font-weight: 600")


class Order(QWidget):
    """Something to do in the game: what it is and how, with its button at the right."""

    def __init__(self, title="", hint="", button=""):
        super().__init__()
        self.title, self.hint, self.button = label(title, name="order"), label(hint), QPushButton(button)
        self.hint.setMinimumHeight(self.hint.fontMetrics().height() * 2 + 2)        # so the window does not jump
        self.hint.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.button.setMinimumWidth(116)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(self.title)
        words.addWidget(self.hint)
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        box.addLayout(words, 1)
        box.addWidget(self.button, 0, Qt.AlignmentFlag.AlignTop)

    def say(self, title, hint, button):
        self.title.setText(title)
        self.hint.setText(hint)
        self.button.setText(button)


class Window(QWidget):
    def __init__(self, worker, folder, put_over=None):
        super().__init__()
        self.worker, self.store, self.settings_file = worker, Store(folder), Path(folder) / "settings.json"
        self.message = self.nation = ""         # nation: of the character seen last; only its routes are in the list
        self.picked = {}                        # nation -> file name of the route chosen last
        self.next_step = self.shown = None
        self.quiet_for = LINGER
        self.over, self.labels = Overlay(put_over), Labels(put_over)
        self.setWindowTitle(f"AceTrainer {VERSION}")
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(480)
        self.resize(480, 480)
        self.tabs = QTabWidget()
        self.tabs.addTab(Scroll(self._train_tab()), "Train")
        self.tabs.addTab(Scroll(self._setup_tab()), "Setup")
        self.copy = QPushButton("Copy report")
        self.copy.setToolTip("Copies what happened, to send when something went wrong. No name or ID.")
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 16, 16, 12)
        box.setSpacing(12)
        box.addWidget(self._status_card())
        box.addWidget(self.tabs, 1)
        box.addWidget(self.copy, 0, Qt.AlignmentFlag.AlignRight)

        settings = self._load_settings()
        self.limit.setValue(settings["returns"] if isinstance(settings.get("returns"), int) else 3)
        self.use.setChecked(settings.get("use cards") is not False)
        self.buy.setChecked(settings.get("buy cards") is True)
        self.bank.setChecked(settings.get("store spi") is True)
        self.place.setCurrentText(settings["overlay"] if settings.get("overlay") in PLACES else "Top centre")
        self.view_changed = settings.get("view changed") is True        # still True: the app was killed meanwhile
        if self.view_changed:
            worker.restore_view()
        self.farm.set_values(settings.get("farm"))
        if isinstance(settings.get("routes"), dict):
            self.picked = settings["routes"]
        self._show_routes(settings.get("route"))
        self.ident.setText(str(settings.get("id") or ""))
        self.ident.editingFinished.connect(self._ident_entered)
        self.routes.currentIndexChanged.connect(self._route_chosen)
        self.saved.currentIndexChanged.connect(self.routes.setCurrentIndex)
        self.limit.valueChanged.connect(self._plan)
        self.use.toggled.connect(self._plan)
        self.buy.toggled.connect(self._plan)
        self.bank.toggled.connect(self._plan)
        self.place.currentIndexChanged.connect(self._save_settings)
        self.farm.changed.connect(self._plan)
        self.farm.resized.connect(self._fit)
        self.main.clicked.connect(lambda: self.action())
        self.record.clicked.connect(worker.record)
        self.move_spot.clicked.connect(worker.move_spot)
        self.rename.triggered.connect(self._rename)
        self.export.triggered.connect(self._export)
        self.take.triggered.connect(self._import)
        self.delete.triggered.connect(self._delete)
        self.copy.clicked.connect(self._copy)
        for number, step in enumerate(self.steps):
            step.line.clicked.connect(lambda _=False, n=number: self._open_step(n))
        self._plan()
        self._ident_entered()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(100)
        self.quick = QTimer(self)
        self.quick.timeout.connect(self.follow)
        self.quick.start(30)
        self.refresh()
        self.tabs.setCurrentIndex(0 if self._ready() else 1)
        self.tabs.currentChanged.connect(self._fit)

    # the parts of the window
    def _status_card(self):
        self.dot, self.head = label("●", False), label(name="head")
        self.text, self.facts = label(name="text"), label(wrap=False)
        self.text.setMinimumHeight(self.text.fontMetrics().height() * 2 + 4)        # so the window does not jump
        self.text.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.main = QPushButton()
        self.main.setObjectName("main")
        self.action = self.worker.start
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(16, 14, 16, 16)
        box.setSpacing(8)
        line = row(self.dot, self.head, stretch=False)
        line.setStretch(1, 1)
        box.addLayout(line)
        box.addWidget(self.text)
        box.addWidget(self.facts)
        box.addSpacing(4)
        box.addWidget(self.main)
        return card

    def _train_tab(self):
        self.routes, self.length = QComboBox(), label()
        self.use, self.limit, self.place = QCheckBox("Use the next one when the time runs out"), QSpinBox(), QComboBox()
        self.buy, self.use_note = QCheckBox("Buy one when the bag has none"), label()
        self.buy.setToolTip(f"One at a time, for {PRICE} SP Points each. It never pays with DP.")
        self.bank, self.bank_note = QCheckBox("Take it to the warehouse when nearly full"), label()
        self.bank.setToolTip(f"At {FULL:,} SPI it uses a portal item to the city, fills the warehouses of all characters one "
                             f"after the other, and goes back to farming. {KEEP:,} SPI stay in the bag.")
        self.limit.setRange(1, 99)
        self.limit.setSuffix(" deaths in a row")
        self.limit.setToolTip("After 5 minutes of hunting the count starts again.")
        self.place.addItems(PLACES)
        for field in (self.limit, self.place):
            field.setMinimumWidth(150)
        page = Page()
        form = QFormLayout(page)
        form.setContentsMargins(16, 16, 16, 16)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.addRow("Route", self.routes)
        form.addRow("", self.length)
        self.farm = FarmFields(form, WAIT)
        form.addRow("Access cards", self.use)
        form.addRow("", self.buy)
        form.addRow("", self.use_note)
        form.addRow("SPI", self.bank)
        form.addRow("", self.bank_note)
        form.addRow("Stop after", row(self.limit))
        form.addRow("Status on the game", row(self.place))
        return page

    def _setup_tab(self):
        self.ident = QLineEdit()
        self.ident.setValidator(QIntValidator(1, 2_147_483_647))
        self.ident.setPlaceholderText("Mã nhân vật")
        self.ident.setMaximumWidth(160)
        self.game = label()
        self.saved = QComboBox()
        self.saved.setModel(self.routes.model())
        for field in (self.routes, self.saved):         # a long name does not make the window wider
            field.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            field.setPlaceholderText("No route yet")
        self.more, menu = QPushButton("More"), QMenu(self)
        self.more.setMenu(menu)
        self.rename, self.export = menu.addAction("Rename…"), menu.addAction("Export to a file…")
        self.take = menu.addAction("Import from a file…")
        menu.addSeparator()
        self.delete = menu.addAction("Delete…")
        chosen = row(self.saved, self.more, stretch=False)
        chosen.setStretch(0, 1)
        self.moving, self.recording = Order("Move the spot", button="Set here   F7"), Order()
        self.move_spot, self.record = self.moving.button, self.recording.button
        self.steps = [
            Step(1, "Character ID", row(self.ident), self.game),
            Step(2, "Route to your spot", chosen, self.moving, self.recording)]
        page = Page()
        box = QVBoxLayout(page)
        box.setContentsMargins(8, 8, 8, 8)
        box.setSpacing(2)
        for step in self.steps:
            box.addWidget(step)
        box.addStretch(1)
        return page

    def _fit(self, *_):
        """Make the window as high as the open tab and step need, but not higher than the screen."""
        for n in range(self.tabs.count()):
            tab, here = self.tabs.widget(n), n == self.tabs.currentIndex()
            page = tab.page
            inside = page.layout()
            inside.invalidate()
            # Without text that wraps, as with all steps closed, Qt has no height for a width and answers -1
            need = (inside.totalHeightForWidth(self.width() - 40) if inside.hasHeightForWidth()
                    else inside.totalSizeHint().height())
            page.room = need if here else 0
            page.updateGeometry()
            tab.updateGeometry()
        QTimer.singleShot(0, self, self._shrink)        # once the tabs have noticed

    def _shrink(self):
        self.tabs.updateGeometry()              # else the window may go on with their old height
        self.layout().invalidate()
        self.layout().activate()
        room, frame = self._room(), self.frameGeometry()
        border = frame.height() - self.height()                 # the title bar
        high = max(self.minimumSizeHint().height(), min(self.sizeHint().height(), room.height() - border))
        self.resize(self.width(), high)
        below = frame.top() + high + border - 1 - room.bottom()
        if self.isVisible() and below > 0:      # it grew past the taskbar
            self.move(self.x(), max(room.top(), self.y() - below))

    def _room(self):
        """The part of the screen that the taskbar leaves free."""
        return self.screen().availableGeometry()

    def showEvent(self, event):
        super().showEvent(event)
        self._fit()

    def _open_step(self, number):
        """Open this step and close the others; an open one closes."""
        for n, step in enumerate(self.steps):
            step.open(n == number and step.body.isHidden())
        self._fit()

    def _ready(self):
        return self.ident.hasAcceptableInput() and self.routes.count() > 0

    # settings and files
    def _load_settings(self):
        try:
            settings = json.loads(self.settings_file.read_text("utf-8"))
            return settings if isinstance(settings, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_settings(self, *_):
        route = self.routes.currentData()
        settings = {"id": int(self.ident.text() or 0), "route": route.path.name if route else None, "routes": self.picked,
                    "returns": self.limit.value(), "use cards": self.use.isChecked(),
                    "buy cards": self.buy.isChecked(), "store spi": self.bank.isChecked(), "overlay": self.place.currentText(),
                    "view changed": self.view_changed, "farm": self.farm.values()}
        try:
            self.settings_file.parent.mkdir(parents=True, exist_ok=True)
            self.settings_file.write_text(json.dumps(settings), "utf-8")
        except OSError as e:
            self.message = f"Could not save the settings: {e.strerror}."

    def _plan(self, *_):
        self.worker.plan(self.limit.value(), self.use.isChecked(), self.buy.isChecked(), self.bank.isChecked())
        self.worker.farm(self.farm.plan())
        self._save_settings()

    def _ident_entered(self):
        if self.ident.hasAcceptableInput():
            self.worker.set_ident(int(self.ident.text()))
            self._save_settings()

    def _show_routes(self, select=None):
        """Fill the list from the files, with the routes for this nation. select is a file name."""
        routes, bad = self.store.load()
        now = self.routes.currentData()
        if bad:
            self.message = f"Could not read {len(bad)} route file(s): {', '.join(bad)}."
        self.routes.blockSignals(True)
        self.saved.blockSignals(True)
        self.routes.clear()
        routes = [route for route in routes if route.suits(self.nation)]
        for route in routes:
            self.routes.addItem(route.name, route)
        names = [route.path.name for route in routes]
        wanted = (select, now.path.name if now else None, self.picked.get(self.nation))
        self.routes.setCurrentIndex(next((names.index(name) for name in wanted if name in names), 0 if names else -1))
        self.routes.blockSignals(False)
        self.saved.blockSignals(False)
        self._route_chosen()

    def _route_chosen(self, *_):
        route = self.routes.currentData()
        self.saved.setCurrentIndex(self.routes.currentIndex())
        self.worker.choose(route, [self.routes.itemData(i) for i in range(self.routes.count())])
        self.length.setText(f"{route.length:,.0f} m, map {route.map}"
                            if route else f"No {self.nation + ' ' if self.nation else ''}route yet. Record one in Setup.")
        if route and self.nation:
            self.picked[self.nation] = route.path.name
        self._save_settings()

    def _rename(self):
        route = self.routes.currentData()
        name, ok = QInputDialog.getText(self, "Rename route", "Name", text=route.name)
        if ok and name.strip():
            route.name = name.strip()
            self._save_route(route)

    def _delete(self):
        route = self.routes.currentData()
        if QMessageBox.question(self, "Delete route", f"Delete “{route.name}”? This cannot be undone.") \
                == QMessageBox.StandardButton.Yes:
            try:
                self.store.delete(route)
            except OSError as e:
                self.message = f"Could not delete the route: {e.strerror}."
            self._show_routes()

    def _export(self):
        route = self.routes.currentData()
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", route.name)
        path, _ = QFileDialog.getSaveFileName(self, "Export route", str(Path.home() / f"{name}.json"), "Route (*.json)")
        if path:
            try:
                self.store.write(route, path)
            except OSError as e:
                self.message = f"Could not export the route: {e.strerror}."

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import route", str(Path.home()), "Route (*.json)")
        if path:
            try:
                route = self.store.read(path)
                if self._save_route(route) and not route.suits(self.nation):
                    self.message = f"Imported “{route.name}”. It is for {route.nation}, so only {route.nation} characters see it."
            except OSError as e:
                self.message = f"Could not read the file: {e.strerror}."
            except RouteError as e:
                self.message = str(e)

    def _save_route(self, route):
        try:
            self.store.save(route)
        except OSError as e:
            self.message = f"Could not save the route: {e.strerror}."
            return False
        self._show_routes(route.path.name)
        return True

    def _copy(self):
        QApplication.clipboard().setText(report_text(self.worker.status, self.worker.report, list(self.worker.log),
                                                      self.worker.walk))
        self.copy.setText("Copied")
        QTimer.singleShot(1500, lambda: self.copy.setText("Copy report"))

    # ten times a second
    def refresh(self):
        self._collect()
        s = self.worker.status
        idle, training = s.mode == "idle", s.watching or s.going_back
        if not idle:
            self.message = ""
        elif not training and s.connected and s.state and s.state.nation not in ("", self.nation):
            self.nation = s.state.nation
            self._show_routes()
        head, colour = ("Needs you", BAD) if self.message else headline(s)
        text = self.message or (s.text if s.connected else s.game)
        if not self._ready() and idle and not self.message and (not text or not s.connected):
            if not self.ident.hasAcceptableInput():
                head, colour, text = "Not set up yet", QUIET, "First enter your character ID."
            elif s.connected:
                head, colour, text = "Not set up yet", QUIET, "Next: record a route to your spot."
        self.head.setText(head)
        self.dot.setStyleSheet(f"font-size: 14px; color: {colour}")
        self.text.setText(text or ("Start flies to your spot, lands and fires." if self.farm.on.isChecked()
                                   else "Start flies to your spot.") + " If the gear dies, it comes back by itself.")
        facts = []
        if training:
            facts.append(f"Deaths {s.returns} of {self.limit.value()}")
            if s.going_back and s.cards is not None:
                facts.append(f"Cards {s.cards}" + (" + 1 in use" if s.card_worn else ""))
        life = [f"HP {s.state.hp:,.0f} / Shield {s.state.shield:,.0f}", f"Map {CITIES.get(s.state.map, s.state.map)}"] if s.connected and s.state else []
        self.facts.setText("     ".join(life + facts))
        self._show_main(s, idle, training)
        self._show_fields(s, idle, training)
        self._show_steps(s, idle, training)
        if s.view == CHANGED and not self.view_changed:
            self.view_changed = True
            self._save_settings()
        self._show_over(s, idle, training, head, colour, text, facts)

    def _collect(self):
        """Save what the worker has recorded."""
        while not self.worker.recorded.empty():
            self._save_route(self.worker.recorded.get())

    def _show_main(self, s, idle, training):
        if s.mode == "recording":
            text, self.action = "Save route   F8", self.worker.record
        elif training or not idle:
            text, self.action = "Stop   End", self.worker.stop
        else:
            text, self.action = "Start   Home", self.worker.start
        start = self.action == self.worker.start
        self.main.setText(text)
        self.main.setEnabled(not start or s.connected and self._ready())
        if self.main.property("start") != start:
            self.main.setProperty("start", start)
            self.main.style().unpolish(self.main)
            self.main.style().polish(self.main)

    def _show_fields(self, s, idle, training):
        free, some = idle and not training, self.routes.count() > 0
        for field in (self.routes, self.saved, self.rename, self.export, self.delete):
            field.setEnabled(free and some)
        self.ident.setEnabled(free)
        self.limit.setEnabled(free)
        self.use.setEnabled(free)
        self.buy.setEnabled(free and self.use.isChecked())
        self.bank.setEnabled(free and self.use.isChecked())
        self.farm.show_state(s, free)
        count = ("Found in the bag by themselves, in any cell." if not s.connected
                 else "The bag cannot be read, so cards cannot be used." if s.cards is None
                 else f"{s.cards} in the bag, in any cell." if s.cards else "None in the bag.")
        count += " One is in use." if s.connected and s.card_worn else ""
        if s.connected and s.points is not None and self.use.isChecked() and self.buy.isChecked():
            more = s.points // PRICE
            count += f" {s.points} SP Points, enough to buy {more or 'none'}{' more' if more else ''}."
        self.use_note.setText(count)
        money = ("Needs the access cards above to get back in." if not self.use.isChecked()
                 else "Shown here once the game is connected." if not s.connected
                 else "The SPI in the bag cannot be read." if s.spi is None else f"{s.spi:,} in the bag.")
        if s.connected and s.portals == 0 and self.use.isChecked() and self.bank.isChecked():
            money += " There is no portal item in the bag, so it cannot go."
        self.bank_note.setText(money)

    def _show_steps(self, s, idle, training):
        free = s.connected and idle and not training
        self.game.setText(s.game if s.connected or self.ident.hasAcceptableInput() else "Enter it and press Enter.")
        first, second = self.steps
        first.show_state(s.connected, "Connected" + (f", {self.nation}" if self.nation else "") if s.connected else
                         "Not connected" if self.ident.hasAcceptableInput() else "", GOOD if s.connected else QUIET)
        count = self.routes.count()
        second.show_state(count > 0, f"{count} {self.nation + ' ' if self.nation else ''}route{'s' if count > 1 else ''}" if count else "")
        if self.moving.isHidden() != (count == 0):
            self.moving.setVisible(count > 0)
            self._fit()
        route, here = self.routes.currentData(), s.state.map if s.connected and s.state else None
        other = route and here is not None and here != route.map
        self.moving.hint.setText(f"This route is for map {CITIES.get(route.map, route.map)}. You are on {CITIES.get(here, here)}."
                                 if other else "Land at the new place first. The old route is kept.")
        self.move_spot.setEnabled(bool(free and route and here is not None and not other))
        if s.mode == "recording":
            self.recording.say("Recording", "Fly to your spot, then press F8 again.", "Save   F8")
        elif free and s.state and continues(route, s.state):
            self.recording.say("Make this route longer", "You are at its spot. Fly on, and press F8 again at the new one.",
                               "Record   F8")
        else:
            self.recording.say("Record a new route", "Start where your gear respawns. Press F8 again at your spot.",
                               "Record   F8")
        self.more.setEnabled(idle and not training)
        self.record.setEnabled(free or s.mode == "recording")
        todo = [not self.ident.hasAcceptableInput(), not count]
        step = todo.index(True) if True in todo else -1
        if step != self.next_step:              # a step was done: show what comes next
            self.next_step = step
            for n, one in enumerate(self.steps):
                one.open(n == step)
            self._fit()

    def _show_over(self, s, idle, training, head, colour, text, facts):
        """Above the game while something is going on, and a while after something was said."""
        if (head, text) != self.shown:
            self.shown, self.quiet_for = (head, text), 0
        self.quiet_for += 1
        busy = training or not idle or self.quiet_for <= LINGER and bool(text)
        alarm = missile_text(s.missiles) if self.worker.marks() is None else ""     # else they are at the arrows
        area = self.worker.area() if (busy or alarm) and self.place.currentIndex() else None
        key = "F8 saves" if s.mode == "recording" else "End stops" if training or not idle else "Home starts"
        said = (head, colour, text, "     ".join(facts + [key])) if busy else ("", colour, "", "")
        self.over.show_over(area, self.place.currentText(), *said, alarm, s.missiles[0].away if s.missiles else 0.0,
                            "\n".join(filter(None, (won_text(s), s.started and time_text(s.started, time.time())))) if training else "")

    def follow(self):
        """Keep the missile labels at the game's arrows while the view turns."""
        marks = self.worker.marks() if self.place.currentIndex() else None
        self.labels.show(self.worker.area() if marks else None, marks)

    def closeEvent(self, event):
        self.timer.stop()
        self.quick.stop()
        self.over.close()
        self.labels.close()
        self.worker.close()                     # brings the normal view back
        self.view_changed = False
        self._save_settings()
        super().closeEvent(event)


def main():
    from acetrainer.game import connect
    from acetrainer.worker import Worker
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    if sys.platform != "win32":
        QMessageBox.critical(None, "AceTrainer", "AceTrainer runs on the Windows PC where the game is.")
        return 1
    from acetrainer.pad import Hotkeys, Pad, put_over
    worker = Worker(connect, Pad, Hotkeys().pressed)
    window = Window(worker, data_folder(), put_over)
    signal.signal(signal.SIGINT, lambda *_: window.close())      # Ctrl+C in the console closes it properly
    worker.open()
    window.show()
    try:
        return app.exec()
    finally:
        worker.close()
