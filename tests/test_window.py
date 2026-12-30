import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication, QInputDialog, QLabel, QMessageBox
except ImportError:
    raise unittest.SkipTest("needs PySide6")

from acetrainer.overlay import PLACES, SIDE, colour_at
from acetrainer.route import Route
from acetrainer.threats import Missile
from acetrainer.window import LINGER, Window, report_text
from acetrainer.worker import Mark
from acetrainer.zoom import Look
from tests.test_flight import CANYON
from tests.test_worker import Rig


class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def open(self):
        rig = Rig()
        window = Window(rig.worker, self.folder)
        window.timer.stop()
        window.quick.stop()
        self.addCleanup(window.close)
        return rig, window

    def after(self, rig, window, seconds=0.1):
        rig.run(seconds)
        window.refresh()

    def enter_id(self, rig, w):
        w.ident.setText("6165")
        w.ident.editingFinished.emit()
        self.after(rig, w)

    def opened(self, w):
        return [step.number for step in w.steps if not step.body.isHidden()]

    def test_first_start_shows_the_steps_then_start_and_stop(self):
        rig, w = self.open()
        self.assertEqual((w.tabs.currentIndex(), self.opened(w), w.head.text()), (2, [1], "Not set up yet"))
        self.assertFalse(w.main.isEnabled())
        self.enter_id(rig, w)
        self.assertIn("HP 900 / 900     Map 3003", w.facts.text())
        self.assertEqual((self.opened(w), w.steps[0].mark.text(), w.text.text()),
                         ([2], "✓", "Next: record a route to your spot."))
        self.assertFalse(w.main.isEnabled())
        w.record.click()
        self.after(rig, w)
        self.assertIn("Save route", w.record.text())
        self.assertIn("Save route", w.main.text())
        for way in range(0, int(CANYON.length), 20):
            rig.game.pos = CANYON.at(way)
            rig.worker.step()
        w.main.click()
        self.after(rig, w)
        self.assertEqual((w.routes.count(), w.saved.count(), self.opened(w)), (1, 1, [3]))
        with mock.patch.object(QInputDialog, "getText", return_value=(" Hẻm núi ", True)):
            w.rename.click()
        rig.game.pos = CANYON.points[0]
        rig.worker.step()
        self.assertTrue(w.main.isEnabled() and "Start" in w.main.text())
        w.main.click()
        self.after(rig, w, 5)
        self.assertEqual(w.head.text(), "Flying to your spot")
        self.assertIn("Stop", w.main.text())
        for field in (w.routes, w.saved, w.rename, w.ident, w.limit, w.record):
            self.assertFalse(field.isEnabled())
        w.main.click()
        self.after(rig, w)
        self.assertEqual((w.head.text(), w.text.text(), rig.game.down), ("Ready", "Stopped.", set()))
        text = report_text(rig.worker.status, rig.worker.report)
        self.assertIn("Last flight: Stopped.", text)
        self.assertNotIn("6165", text)
        w.close()

        rig, w = self.open()
        self.assertEqual((w.ident.text(), w.routes.currentText(), w.tabs.currentIndex()), ("6165", "Hẻm núi", 0))
        for answer, left in ((QMessageBox.StandardButton.No, 1), (QMessageBox.StandardButton.Yes, 0)):
            with mock.patch.object(QMessageBox, "question", return_value=answer):
                w.delete.setEnabled(True)
                w.delete.click()
            self.assertEqual(w.routes.count(), left)

    def test_both_route_lists_show_the_same_route(self):
        rig, w = self.open()
        for name in ("one", "two"):
            w.store.save(Route(name, 3003, CANYON.points))
        w._show_routes()
        for change, other in ((w.saved, w.routes), (w.routes, w.saved)):
            for n in (1, 0):
                change.setCurrentIndex(n)
                self.assertEqual(other.currentIndex(), n)

    def test_return_after_death(self):
        rig, w = self.open()
        self.enter_id(rig, w)
        w.store.save(Route("good", 3003, CANYON.points))
        w._show_routes()
        w.limit.setValue(5)
        rig.game.pos = CANYON.points[-1]
        rig.worker.step()
        w.refresh()
        w.main.click()
        self.after(rig, w)
        self.assertEqual(w.head.text(), "Training is on")
        rig.game.hp = 0.0
        self.after(rig, w, 2)
        self.assertEqual(w.head.text(), "Respawning")
        self.assertIn("Deaths 1 of 5", w.facts.text())
        self.after(rig, w, 15)
        self.assertEqual(w.head.text(), "Flying to your spot")
        w.main.click()
        self.after(rig, w)
        self.assertIn("Start", w.main.text())
        text = report_text(rig.worker.status, rig.worker.report, list(rig.worker.log))
        self.assertIn("Esc pressed 1 times", text)
        w.close()
        rig, w = self.open()
        self.after(rig, w)
        self.assertEqual((w.limit.value(), rig.worker.status.watching), (5, False))     # it never starts by itself

    def test_city_trip_and_access_cards(self):
        from tests.test_city import ROUTE, CityRig
        rig = CityRig()
        w = Window(rig.worker, self.folder)
        w.timer.stop()
        self.addCleanup(w.close)
        w.store.save(ROUTE)
        w._show_routes()
        self.enter_id(rig, w)
        self.assertFalse(w.use.isEnabled())
        self.assertIn("5 in the bag", w.use_note.text())
        self.assertIn("record a city trip", w.use_note.text())
        self.assertEqual((w.steps[2].about.text(), self.opened(w)), ("Optional", [3]))
        rig.worker.toured.put(rig.hand_trip())
        w.refresh()
        self.assertEqual((w.steps[2].about.text(), w.steps[2].mark.text(), self.opened(w)), ("1 trip", "✓", [4]))
        self.assertEqual((w.use.isEnabled(), w.use.isChecked()), (True, True))
        rig.run(3)
        w.refresh()
        self.assertEqual(w.use_note.text(), "4 in the bag, in any cell.")     # the trip used one
        w.main.click()
        self.after(rig, w)
        self.assertIn("Cards 4", w.facts.text())
        self.assertFalse(w.use.isEnabled())
        rig.game.push_to_city()
        self.after(rig, w, 3)
        self.assertEqual(w.head.text(), "Going back in from the city")
        rig.run(60, until=lambda s: s.mode == "flying")
        rig.run(3)
        w.refresh()
        self.assertIn("Cards 3", w.facts.text())
        text = report_text(rig.worker.status, rig.worker.report, list(rig.worker.log), rig.worker.walk)
        self.assertIn("used an access card", text)
        self.assertIn("Last walk in the city", text)
        w.main.click()
        self.after(rig, w)
        self.assertEqual((w.use.isChecked(), rig.worker.status.going_back), (True, False))
        w.use.setChecked(False)
        again = Window(rig.worker, self.folder)
        again.timer.stop()
        self.addCleanup(again.close)
        self.assertFalse(again.use.isChecked())         # remembered
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            w.forgets[0].click()
        w.refresh()
        self.assertEqual(w.steps[2].about.text(), "Optional")

    def assertReadable(self, widget):
        """No label is lower than its text needs."""
        for _ in range(3):
            self.app.processEvents()
        for one in widget.findChildren(QLabel):
            if one.isVisible() and one.text():
                need = one.heightForWidth(one.width()) if one.wordWrap() else one.sizeHint().height()
                self.assertGreaterEqual(one.height(), need, one.text())

    def test_no_text_is_cut_off(self):
        rig, w = self.open()
        w.show()
        self.assertReadable(w)
        self.enter_id(rig, w)
        self.assertReadable(w)
        w.store.save(Route("a long name for a route " * 3, 3003, CANYON.points))
        w._show_routes()
        w.refresh()
        for step in w.steps:
            if step.body.isHidden():
                step.line.click()
            self.assertReadable(w)
        tall = w.height()
        w.tabs.setCurrentIndex(0)
        self.assertReadable(w)
        self.assertLess(w.height(), tall - 80)          # no empty room left over
        self.assertEqual(w.width(), 480)
        for text in ("Short.", "The game window has another size than when the city trip was recorded " * 2, "Short."):
            w.over.show_over(rig.game.area(), "Top left", "Needs you", "red", text, "Home starts")
            self.assertReadable(w.over)

    def test_above_the_game(self):
        rig, w = self.open()
        self.enter_id(rig, w)
        w.store.save(Route("good", 3003, CANYON.points))
        w._show_routes()
        w.main.setEnabled(True)
        w.main.click()
        self.after(rig, w, 1)
        o, (left, top, width, height) = w.over, rig.game.area()
        self.assertTrue(o.isVisible())
        self.assertIn("Flying to your spot", o.head.text())
        self.assertIn("F10 stops", o.facts.text())
        self.assertTrue(o.windowFlags() & Qt.WindowType.WindowTransparentForInput)      # clicks reach the game
        for place in PLACES[1:]:
            w.place.setCurrentText(place)
            w.refresh()
            self.assertTrue(left < o.x() and o.x() + o.width() < left + width, place)
            self.assertTrue(top < o.y() and o.y() + o.height() < top + height, place)
        w.place.setCurrentText("Off")
        w.refresh()
        self.assertFalse(o.isVisible())
        w.place.setCurrentText("Top left")
        w.main.click()
        self.after(rig, w)
        self.assertTrue(o.isVisible())                  # "Stopped." stays for a while
        for _ in range(LINGER):
            w.refresh()
        self.assertFalse(o.isVisible())
        rig.worker.record()
        self.after(rig, w)
        self.assertIn("F8 saves", o.facts.text())
        rig.game.front = False
        self.after(rig, w)
        self.assertFalse(o.isVisible())                 # never above another program

    def test_missiles_above_the_game(self):
        rig, w = self.open()
        self.enter_id(rig, w)
        for _ in range(LINGER + 1):
            w.refresh()
        self.assertFalse(w.over.isVisible())
        rig.threats.missiles = (Missile(240.4, "behind left", 1.12), Missile(90.0, "ahead", None))
        self.after(rig, w)
        self.assertTrue(w.over.isVisible())
        self.assertEqual((w.over.alarm.text(), w.over.head.text()), ("2 missiles   behind left   240 m   1.1 s", ""))
        self.assertReadable(w.over)
        rig.threats.missiles = (Missile(4321.0, "behind right above", 10.0),) * 12
        self.after(rig, w)
        w.over.layout().activate()
        self.assertGreaterEqual(w.over.width() - 2 * SIDE, w.over.alarm.sizeHint().width())     # not cut off
        rig.threats.missiles = (Missile(90.0, "ahead", None),)
        rig.worker.record()                             # together with something going on
        self.after(rig, w)
        self.assertEqual(w.over.alarm.text(), "1 missile   ahead   90 m")
        self.assertIn("Recording", w.over.head.text())
        self.assertReadable(w.over)
        rig.threats.missiles = ()
        self.after(rig, w)
        self.assertFalse(w.over.alarm.isVisible())

    def test_labels_at_the_arrows(self):
        rig, w = self.open()
        self.enter_id(rig, w)
        marks = [Mark(0.3, 0.5, (-1.0, 0.0), 2, 493.4, 2.04), Mark(0.301, 0.51, (-1.0, 0.0), 3, 600, None),
                 Mark(0.5, 0.2, (0.0, -1.0), 1, 90, None), Mark(0.7, 0.6, None, 1, 80, None)]
        rig.threats.missiles = (Missile(493.4, "behind left", 2.04),)
        with mock.patch.object(rig.worker, "marks", lambda: marks):
            self.after(rig, w)
            w.follow()
            shown = [label for label in w.labels.labels if label.isVisible()]
            self.assertEqual([label.text.text() for label in shown], ["493 m   2.0 s   ×5", "90 m", "80 m"])
            left, top, below = (label.geometry() for label in shown)
            self.assertLess(left.right(), 100 + 0.3 * 1008)                 # past the arrow, not on it
            self.assertLess(top.bottom(), 50 + 0.2 * 729)
            self.assertGreater(below.top(), 50 + 0.6 * 729)
            for label in shown:
                self.assertGreaterEqual(label.width(), label.text.sizeHint().width())
            self.assertEqual(w.over.alarm.text(), "")                       # not said twice
            self.assertEqual([label.colour for label in shown], [colour_at(m.away) for m in (marks[0], *marks[2:])])
            marks[:] = [Mark(0.0, 0.0, (-1.0, 0.0), 1, 5, None)]            # never outside the game window
            w.follow()
            self.assertEqual([label.isVisible() for label in w.labels.labels], [True, False, False])
            self.assertEqual(w.labels.labels[0].pos().x(), 100)
            rig.game.front = False
            w.follow()
            self.assertFalse(any(label.isVisible() for label in w.labels.labels))
            rig.game.front = True
            w.place.setCurrentText("Off")
            w.follow()
            self.assertFalse(any(label.isVisible() for label in w.labels.labels))

    def test_colour_by_distance(self):
        def hue(away):
            return QColor(colour_at(away)).hslHue()
        self.assertEqual(colour_at(5000), colour_at(1000))
        self.assertTrue(110 < hue(1000) < 140 and 45 < hue(550) < 75 and hue(100) == hue(0) == 0)
        hues = [hue(away) for away in range(0, 1100, 25)]
        self.assertEqual(hues, sorted(hues))

        def light(name):
            parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in QColor(name).getRgbF()[:3]]
            return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
        behind = QColor.fromRgbF(*[0.9 * c / 255 + 0.1 for c in (17, 17, 20)])     # the box over pure white
        for away in range(0, 1100, 25):
            self.assertGreater((light(colour_at(away)) + 0.05) / (light(behind.name()) + 0.05), 4.5, away)

    def test_camera(self):
        rig, w = self.open()
        self.enter_id(rig, w)
        looks = []
        rig.worker.look, rig.worker.normal_view = looks.append, lambda: looks.append("normal")
        self.assertEqual(w.camera.look(), Look())
        w.camera.distance.slider.setValue(500)                      # moving it ticks it
        self.assertTrue(w.camera.distance.check.isChecked())
        self.assertEqual(looks[-1], Look(distance=w.camera.distance.spin.value(), angle=88))    # and looks down
        w.camera.distance.check.setChecked(False)
        self.assertEqual(looks[-1], Look())
        w.camera.distance.slider.setValue(600)
        w.camera.angle.check.setChecked(False)                      # from behind, if that is wanted
        self.assertEqual(looks[-1], Look(distance=w.camera.distance.spin.value()))
        w.camera.set_values(w.camera.values())
        self.assertIsNone(w.camera.look().angle)
        w.camera.fov.spin.setValue(1000)
        w.camera.angle.check.setChecked(True)
        self.assertEqual(looks[-1][::2], (1000, 88))
        rig.worker._set(view="The game keeps undoing the change. The view is left to the game. " * 2)
        w.refresh()
        w.show()
        w.tabs.setCurrentIndex(1)
        self.assertReadable(w)
        self.assertEqual(w.width(), 480)
        self.assertIn("Camera view: The game", report_text(rig.worker.status, {}))
        w.camera.fov.check.setChecked(False)
        wanted = w.camera.look()
        w.close()
        rig, w = self.open()                                        # comes back as it was, without a click
        rig.worker._make_zoom = lambda pid: mock.Mock(pid=pid, status="The view is changed.")
        self.after(rig, w)
        self.assertEqual((w.camera.look(), rig.worker._look, w.camera.fov.spin.value()), (wanted, wanted, 1000))
        self.assertEqual(w.view.text(), "The view is changed.")
        w.camera.set_values({"fov": "x", "distance": [float("nan"), True], "angle": [5], "other": [1, True]})
        self.assertEqual(w.camera.look(), wanted)
        w.camera.normal.click()
        self.assertEqual(w.camera.look(), Look())
        w.close()
        rig, w = self.open()
        self.assertEqual((w.camera.look(), w.camera.fov.spin.value()), (Look(), 1000))

    def test_damaged_files_do_not_stop_it(self):
        (self.folder / "settings.json").write_text("[1", "utf-8")
        (self.folder / "route-1.json").write_text("{", "utf-8")
        (self.folder / "city-1051-1.json").write_text("{\"city\": 1051}", "utf-8")
        rig, w = self.open()
        self.assertIn("city-1051-1.json", w.message)
        w.store.save(Route("good", 3003, CANYON.points))
        w._show_routes()
        w.refresh()
        self.assertEqual(w.routes.count(), 1)
        self.assertIn("route-1.json", w.text.text())
