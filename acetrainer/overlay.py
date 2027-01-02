"""Small texts above the game. They are windows of this app: clicks go through them, and the game is not touched."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

PLACES = ("Off", "Top left", "Top centre", "Top right", "Bottom left", "Bottom centre", "Bottom right")
MARGIN = SIDE = 12
LONGEST = "88 missiles   behind right above   8888 m   88.8 s"        # must fit on one line
LONGEST_MARK = "8888 m   88.8 s   ×88"
MOST = 8                # labels at once
GAP = 30                # pixels from the middle of the game's arrow to its label
ARROW = 10, 17          # the game draws an arrow this far right of and below its place
FAR, NEAR = 1000, 100   # metres: green from here on, red up to here


def short(number):
    """1,935,241,366 as 1.9B. Cut, not rounded: there is never less than it says."""
    for size, letter in ((10 ** 9, "B"), (10 ** 6, "M"), (10 ** 3, "K")):
        if number >= size:
            return f"{number * 10 // size / 10:.1f}{letter}"
    return str(number)


def won_text(s):
    """What is in the bag, and in brackets what farming brought since the start."""
    parts = (("SPI", s.spi, s.spi_won), ("WP", s.wp, s.wp_won))
    return "     ".join(f"{name} {short(has)}" + (f" (+{short(won)})" if won else "") for name, has, won in parts if has is not None)


def time_text(started, now):
    """When training was started, by the PC's clock, and how long ago. Both as time.time() gives them."""
    minutes = max(0, int(now - started)) // 60
    return (f"Started {datetime.fromtimestamp(started):%H:%M}     "
            + (f"{minutes // 60} h {minutes % 60:02} min" if minutes >= 60 else f"{minutes} min"))


def spot(place, area, size):
    """Left and top for something of this size at this place in the game window."""
    left, top, width, height = area
    x = left + (MARGIN if "left" in place else width - size[0] - MARGIN if "right" in place
                else (width - size[0]) // 2)
    return x, top + (MARGIN if place.startswith("Top") else height - size[1] - MARGIN)


def colour_at(away):
    """Colour for a missile this far away: green, yellow, orange, red. In steps of 25 m, so it is rarely set."""
    share = min(max((away // 25 * 25 - NEAR) / (FAR - NEAR), 0), 1)
    return QColor.fromHslF(share * 130 / 360, 0.9, 0.68 - 0.12 * share).name()


def beside(mark, area, size):
    """Left and top for a label of this size at the game's mark: past the arrow, or under an attacker in view."""
    left, top, width, height = area
    x, y = mark.x * width, mark.y * height
    if mark.out:
        dx, dy = mark.out
        far = GAP + abs(dx) * size[0] / 2 + abs(dy) * size[1] / 2
        x, y = x + ARROW[0] + dx * far, y + ARROW[1] + dy * far
    else:
        y += GAP + size[1] / 2
    x = min(max(x - size[0] / 2, 0), width - size[0])
    y = min(max(y - size[1] / 2, 0), height - size[1])
    return left + round(x), top + round(y)


class Above(QWidget):
    """put_over(handle, area, spot) moves it, because the game window is measured in real pixels."""

    def __init__(self, put_over=None):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
        self._put_over = put_over
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)

    def put(self, area, where):
        """Show it. where(area, size) -> left, top."""
        self.show()
        if self._put_over:
            self._put_over(int(self.winId()), area, where)
        else:
            self.move(*where(area, (self.width(), self.height())))


class Label(Above):
    """One label at an arrow, as wide as its text."""

    def __init__(self, put_over=None):
        super().__init__(put_over)
        self.text = QLabel(self)
        self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.colour = ""
        self.say(LONGEST_MARK, colour_at(FAR))

    def say(self, words, colour):
        if colour != self.colour:
            self.colour = colour
            self.text.setStyleSheet("background: rgba(17, 17, 20, 230); border-radius: 6px; font-size: 13px; "
                                    f"font-weight: 600; color: {colour}")
            self.text.ensurePolished()
        if words != self.text.text():
            self.text.setText(words)
            letters = self.text.fontMetrics()
            self.setFixedSize(letters.horizontalAdvance(words) + 16, letters.height() + 6)
            self.text.setFixedSize(self.size())


class Labels:
    """The missiles of each attacker, at the game's own arrows."""

    def __init__(self, put_over=None):
        self._put_over, self.labels = put_over, []

    def show(self, area, marks):
        """area: the inside of the game window, or None to hide them. marks: worker.Mark, the most urgent first."""
        shown = []                              # [mark, count, left, top]
        if area and marks:
            if not self.labels:
                self.labels.append(Label(self._put_over))
                self.room = self.labels[0].size()       # of the longest text
            ratio = self.labels[0].devicePixelRatioF()
            size = self.room.width() * ratio, self.room.height() * ratio
            for mark in marks:
                x, y = beside(mark, area, size)
                near = [s for s in shown if abs(s[2] - x) < size[0] and abs(s[3] - y) < size[1]]
                if near:
                    near[0][1] += mark.count    # they would cover each other, so the more urgent one speaks for both
                elif len(shown) < MOST:
                    shown.append([mark, mark.count, x, y])
        while len(self.labels) < len(shown):
            self.labels.append(Label(self._put_over))
        for label, (mark, count, *_) in zip(self.labels, shown):
            words = [f"{mark.away:.0f} m"] + ([f"{mark.seconds:.1f} s"] if mark.seconds is not None else [])
            label.say("   ".join(words + ([f"×{count}"] if count > 1 else [])), colour_at(mark.away))
            label.put(area, lambda area, size, mark=mark: beside(mark, area, size))
        for label in self.labels[len(shown):]:
            label.hide()

    def close(self):
        for label in self.labels:
            label.close()


class Overlay(Above):
    """The status."""

    def __init__(self, put_over=None):
        super().__init__(put_over)
        self.head, self.text, self.won, self.facts, self.alarm = (QLabel() for _ in range(5))
        self.labels = (self.head, self.text, self.won, self.facts, self.alarm)
        self.head.setStyleSheet("font-size: 14px; font-weight: 600; color: white")
        self.text.setStyleSheet("font-size: 12px; color: #e4e4e7")
        self.won.setStyleSheet("font-size: 12px; color: #e4e4e7")
        self.facts.setStyleSheet("font-size: 12px; color: #c4c4cc")
        self.alarm.setStyleSheet("font-size: 14px; font-weight: 600")
        self.text.setWordWrap(True)
        panel = QFrame()
        panel.setObjectName("panel")
        panel.setStyleSheet("#panel { background: rgba(17, 17, 20, 215); border-radius: 8px }")
        inner = QVBoxLayout(panel)
        inner.setContentsMargins(SIDE, 8, SIDE, 9)
        inner.setSpacing(3)
        for label in self.labels:
            inner.addWidget(label)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(panel)

    def _width(self):
        """Always the same, so the box does not jump, and wide enough for the longest line in this PC's font."""
        self.alarm.ensurePolished()
        return max(320, self.alarm.fontMetrics().horizontalAdvance(LONGEST) + 2 * SIDE + 4)

    def _height(self):
        """Worked out here, because Qt's layout only follows a changed text later."""
        shown = [label for label in self.labels if label.text()]
        for label in shown:
            label.ensurePolished()              # before the first show the font sizes are not known
        return 17 + 3 * (len(shown) - 1) + sum(
            label.heightForWidth(self.width() - 2 * SIDE) if label.wordWrap() else label.sizeHint().height()
            for label in shown)

    def show_over(self, area, place, head, colour, text, facts, alarm="", away=0.0, won=""):
        """area: the inside of the game window on the screen, or None to hide it. away: of the missile in alarm."""
        if not area or place not in PLACES[1:]:
            return self.hide()
        head = f'<span style="color:{colour}">●</span>&nbsp; {head}' if head else ""
        for label, words in zip(self.labels, (head, text, won, facts, alarm)):
            label.setText(words)
            label.setVisible(bool(words))
        if alarm:
            self.alarm.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {colour_at(away)}")
        self.setFixedWidth(self._width())
        self.setFixedHeight(self._height())
        self.put(area, lambda area, size: spot(place, area, size))
