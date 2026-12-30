"""The Camera tab's controls: tick box, slider and number for each value of the view."""
from __future__ import annotations

import math

from PySide6.QtCore import QLocale, Qt, Signal
from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QHBoxLayout, QPushButton, QSlider, QVBoxLayout, QWidget

from acetrainer.zoom import ANGLES, DISTANCES, FOVS, Look

SLIDER_STYLE = """
QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: rgba(128, 128, 128, 110); }}
QSlider::sub-page:horizontal {{ height: 4px; border-radius: 2px; background: {accent}; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: {accent}; }}
QSlider[held="false"]::sub-page:horizontal, QSlider[held="false"]::handle:horizontal {{ background: #8a8a8a; }}
QSlider:focus {{ border: 1px solid {accent}; border-radius: 4px; }}
"""
FOV_SLIDER = 20, 170                    # the useful part; the number goes further
STEPS = 1000
RATIO = DISTANCES[1] / DISTANCES[0]


def distance_to_step(distance):
    return round(STEPS * math.log(distance / DISTANCES[0], RATIO))


def step_to_distance(step):
    distance = DISTANCES[0] * RATIO ** (step / STEPS)
    return round(distance, 1 - math.floor(math.log10(distance)))        # two digits: 300, 4700, 85000


class SliderRow(QWidget):
    """The number is the truth; the slider covers its useful part. Moving either ticks the box."""

    changed = Signal()

    def __init__(self, name, limits, value, slider, to_slider=round, from_slider=float, suffix="°"):
        super().__init__()
        self._to_slider = to_slider
        self.check, self.slider, self.spin = QCheckBox(name), QSlider(Qt.Orientation.Horizontal), QDoubleSpinBox()
        self.check.setMinimumWidth(104)
        self.slider.setRange(*slider)
        self.slider.setPageStep(max(1, (slider[1] - slider[0]) // 20))
        self.slider.setMinimumWidth(120)
        self.slider.setMinimumHeight(24)
        self.slider.setAccessibleName(name)
        self.spin.setRange(*limits)
        self.spin.setDecimals(0)
        self.spin.setLocale(QLocale(QLocale.Language.English))      # 3,600 m, as in the rest of the window
        self.spin.setSuffix(suffix)
        self.spin.setGroupSeparatorShown(True)
        self.spin.setStepType(QDoubleSpinBox.StepType.AdaptiveDecimalStepType)
        self.spin.setKeyboardTracking(False)                    # apply the typed number, not every digit
        self.spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.spin.setMinimumWidth(124)
        self.spin.setAccessibleName(name)
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        box.addWidget(self.check)
        box.addWidget(self.slider, 1)
        box.addWidget(self.spin)
        self.set_value(value)
        self._paint()
        self.check.toggled.connect(self._toggled)
        self.slider.valueChanged.connect(lambda step: self.spin.setValue(from_slider(step)))
        self.spin.valueChanged.connect(self._edited)

    def value(self):
        """The number if it is ticked, else None."""
        return self.spin.value() if self.check.isChecked() else None

    def set_value(self, value):
        """Set the number without ticking the box."""
        self.spin.blockSignals(True)
        self.spin.setValue(value)
        self.spin.blockSignals(False)
        self._move_slider()

    def _move_slider(self):
        self.slider.blockSignals(True)
        self.slider.setValue(self._to_slider(self.spin.value()))
        self.slider.blockSignals(False)

    def _edited(self):
        self._move_slider()
        if self.check.isChecked():
            self.changed.emit()
        else:
            self.check.setChecked(True)                         # emits changed

    def _toggled(self):
        self._paint()
        self.changed.emit()

    def _paint(self):
        self.slider.setProperty("held", "true" if self.check.isChecked() else "false")
        self.slider.style().unpolish(self.slider)
        self.slider.style().polish(self.slider)


class CameraTab(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.fov = SliderRow("Field of view", FOVS, 100, FOV_SLIDER)
        self.fov.setToolTip("Bigger shows more, smaller zooms in. The game's own is about 72°. Above 180° is upside down.")
        self.distance = SliderRow("Distance", DISTANCES, 1000, (0, STEPS), distance_to_step, step_to_distance, " m")
        self.distance.setToolTip("How far away you view from, looking down on the ship. 60 m is normal.\n"
                                 "Untick Angle afterwards to view from behind instead.\n"
                                 "Aiming still starts at the game's own camera, so it is off at long distances.")
        self.angle = SliderRow("Angle", ANGLES, 88, ANGLES)
        self.angle.setToolTip("How far above the ship you view from: 88° is straight down, 0° is level, below 0° is from "
                              "underneath.\nNeeds the game's third-person view.")
        self.distance.check.toggled.connect(self.angle.check.setChecked)     # zooming out looks down on the ship
        self.rows = {"fov": self.fov, "distance": self.distance, "angle": self.angle}
        self.normal = QPushButton("Back to normal view")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        for one in self.rows.values():
            box.addWidget(one)
            one.changed.connect(self.changed)
        box.addWidget(self.normal, 0, Qt.AlignmentFlag.AlignLeft)

    def look(self):
        return Look(**{name: one.value() for name, one in self.rows.items()})

    def untick(self):
        for one in self.rows.values():
            one.check.setChecked(False)

    def values(self):
        """[number, ticked] of each row, to be remembered."""
        return {name: [one.spin.value(), one.check.isChecked()] for name, one in self.rows.items()}

    def set_values(self, values):
        for name, saved in (values if isinstance(values, dict) else {}).items():
            if name not in self.rows or not isinstance(saved, list) or len(saved) != 2:
                continue
            value, ticked = saved
            if isinstance(value, (int, float)) and math.isfinite(value):
                self.rows[name].set_value(value)
                self.rows[name].check.setChecked(ticked is True)
