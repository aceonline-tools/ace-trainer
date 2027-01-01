"""The rows of the Train tab for farming: what to fire, what to use, and how far to zoom out."""
from __future__ import annotations

from PySide6.QtCore import QLocale, QObject, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout, QWidget

from acetrainer.bag import FIRST, WEAPON_PLACES
from acetrainer.farm import BOX, NAMES, NOTHING, PET, WORN, Plan
from acetrainer.zoom import DISTANCES

BUTTONS = ("left", "Left button", WEAPON_PLACES[0]), ("right", "Right button", WEAPON_PLACES[1])
ON_NO_SLOT = "not on a quick slot"


class Line(QWidget):
    """A tick box, and on the right what there is to know about it."""

    def __init__(self, text):
        super().__init__()
        self.check, self.about = QCheckBox(text), QLabel()
        self.check.setChecked(True)
        self.about.setObjectName("quiet")
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        box.addWidget(self.check)
        box.addStretch(1)
        box.addWidget(self.about)

    def say(self, text, colour=""):
        self.about.setText(text)
        self.about.setStyleSheet(f"color: {colour}" if colour else "")


class Weapons(QComboBox):
    """The weapons for one button: the worn one, those in the bag, and nothing. The names come from the game."""
    picked = Signal()

    def __init__(self, attention):
        super().__init__()
        self._attention, self._shown = attention, None
        self.uid, self.name = WORN, ""      # what is chosen, as in farm.Plan.fire
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.activated.connect(self._pick)
        self.show_weapons(None, None)

    def choose(self, uid, name=""):
        self.uid, self.name, self._shown = uid, name, None
        self.show_weapons(None, None)

    def _pick(self, index):
        self.uid, self.name = self._shown[0][index][1]
        self.picked.emit()

    def show_weapons(self, worn, bag):
        """worn: the farm.Weapon, or None. bag: bag.Item that fit here, or None while the game is not read."""
        if self.view().isVisible():
            return                              # the player is choosing just now
        rows, missing = [], False
        if worn:
            rows.append((f"{worn.name}, {worn.shots:,} shots, worn", (worn.uid, worn.name)))
        elif self.uid == WORN:
            rows.append(("The one you wear" if bag is None else "No weapon is worn", (WORN, "")))
        rows += [(f"{i.name}, {i.count:,} shots, cell {i.cell - FIRST + 1}", (i.uid, i.name)) for i in bag or () if not worn or i.uid != worn.uid]
        uids = [uid for _, (uid, _) in rows]
        if self.uid and self.uid not in uids:
            missing = bag is not None
            rows.insert(0, (self.name + (", not in the bag" if missing else ""), (self.uid, self.name)))
            uids.insert(0, self.uid)
        rows.append(("Do not fire", (NOTHING, "")))
        now = len(rows) - 1 if self.uid is NOTHING else uids.index(self.uid) if self.uid else 0
        if (rows, now, missing) == self._shown:
            return
        self._shown = rows, now, missing
        self.clear()
        self.addItems([text for text, _ in rows])
        self.setCurrentIndex(now)
        self.setStyleSheet(f"QComboBox {{ color: {self._attention}; }}" if missing else "")


class FarmFields(QObject):
    changed = Signal()
    resized = Signal()                      # rows came or went

    def __init__(self, form, attention):
        """form: the QFormLayout to add the rows to. attention: colour of what needs the player."""
        super().__init__()
        self._form, self._attention = form, attention
        self.on, self.note = QCheckBox("Land and fire (A-gear)"), QLabel()
        self.on.setToolTip("At the end of the route: C to land, zoom out, the skills you tick, and fire until End.")
        self.note.setObjectName("quiet")
        self.note.setWordWrap(True)
        self.fire = {key: Weapons(attention) for key, *_ in BUTTONS}
        self.use = {number: Line(name) for number, name in (*NAMES.items(), *PET.items())}
        self.distance = QSpinBox()
        self.distance.setLocale(QLocale(QLocale.Language.English))
        self.distance.setGroupSeparatorShown(True)
        self.distance.setRange(*DISTANCES)
        self.distance.setValue(int(Plan().distance))
        self.distance.setSuffix(" m")
        self.distance.setStepType(QSpinBox.StepType.AdaptiveDecimalStepType)
        self.distance.setKeyboardTracking(False)
        self.distance.setMinimumWidth(150)
        self.distance.setAccessibleName("Zoom out to")
        self.distance.setToolTip("From far away everything around the gear is in the middle of the picture, "
                                 "where the cursor is.\nOnly while it farms.")
        self.steal = Line("Take mobs other players are shooting")
        self.steal.check.setToolTip("The items of a mob go to whoever did the most damage to it.\nTicked: it also takes mobs that "
                                    "can still be won, and leaves a won one to the others.\nNot ticked: it keeps away from "
                                    "mobs that others were first at.\nOther players may not like it.")
        zoom = QWidget()
        box = QHBoxLayout(zoom)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.distance)
        box.addStretch(1)
        rows = [(text, self.fire[key]) for key, text, _ in BUTTONS]
        rows += [("Use", self._group(NAMES)), ("Pet", self._group(PET)), ("Mobs", self.steal), ("Zoom out to", zoom)]
        self._rows = [one for _, one in rows]
        form.addRow("At the spot", self.on)
        form.addRow("", self.note)
        for name, one in rows:
            form.addRow(name, one)
        for check in (self.on, self.steal.check, *(line.check for line in self.use.values())):
            check.toggled.connect(lambda _: self.changed.emit())
        for weapons in self.fire.values():
            weapons.picked.connect(self.changed.emit)
        self.distance.valueChanged.connect(lambda _: self.changed.emit())
        self.on.toggled.connect(self._show_rows)
        self._show_rows()

    def _group(self, numbers):
        out = QWidget()
        box = QVBoxLayout(out)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        for number in numbers:
            box.addWidget(self.use[number])
        return out

    def _show_rows(self, *_):
        for one in (self.note, *self._rows):
            self._form.setRowVisible(one, self.on.isChecked())
        self.resized.emit()

    def plan(self):
        """The farm.Plan, or None if it is off."""
        if not self.on.isChecked():
            return None
        return Plan(self.distance.value(), tuple(weapons.uid for weapons in self.fire.values()),
                    tuple(number for number, line in self.use.items() if line.check.isChecked()),
                    self.steal.check.isChecked())

    def values(self):
        """To be remembered."""
        return {"on": self.on.isChecked(), "distance": self.distance.value(),
                "steal": self.steal.check.isChecked(),
                "fire": {key: [weapons.uid, weapons.name] for key, weapons in self.fire.items()},
                "not": [str(number) for number, line in self.use.items() if not line.check.isChecked()]}

    def set_values(self, values):
        values = values if isinstance(values, dict) else {}
        without = values.get("not") if isinstance(values.get("not"), list) else []
        fire = values.get("fire") if isinstance(values.get("fire"), dict) else {}
        for number, line in self.use.items():
            line.check.setChecked(str(number) not in without)
        for key, weapons in self.fire.items():
            match fire.get(key):
                case [None, str()]:
                    weapons.choose(NOTHING)
                case [int(uid), str(name)] if uid > 0:
                    weapons.choose(uid, name)
        if type(values.get("distance")) is int and DISTANCES[0] <= values["distance"] <= DISTANCES[1]:
            self.distance.setValue(values["distance"])
        self.steal.check.setChecked(values.get("steal") is not False)
        self.on.setChecked(values.get("on") is True)

    def show_state(self, s, free):
        """s: the worker's Status. free: the fields can be changed now."""
        gear = s.gear if s.connected else None
        note = ("Lands at the end of the route, then fires." if gear
                else "The weapons and quick slots cannot be read, so this cannot be used." if s.connected and s.state
                else "Shows your weapons and quick slots once you are in the game.")
        if note != self.note.text():
            self.note.setText(note)
            self.resized.emit()                 # it may need another number of lines
        for (_, _, place), field, worn in zip(BUTTONS, self.fire.values(), gear.weapons if gear else (None, None)):
            known = gear and s.weapons is not None
            field.show_weapons(worn, tuple(i for i in s.weapons if i.place == place) if known else None)
        for number, line in self.use.items():
            key = gear.key(number) if gear else ""
            text = [f"{s.boxes:,} in the bag"] if gear and number == BOX and s.boxes is not None else []
            line.say(", ".join(text + [f"key {key}" if key else ON_NO_SLOT]) if gear else "",
                     self._attention if gear and not key and line.check.isChecked() else "")
        for field in (self.on, self.distance, self.steal.check, *self.fire.values(), *(line.check for line in self.use.values())):
            field.setEnabled(free)
