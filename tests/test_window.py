import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QPoint, QPointF, QRect, Qt
    from PySide6.QtGui import QColor, QWheelEvent
    from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QLabel, QLayout, QMessageBox
except ImportError:
    raise unittest.SkipTest("needs PySide6")

from acetrainer.overlay import PLACES, SIDE, colour_at, short, time_text, won_text
from acetrainer.route import Route
from acetrainer.threats import Missile
from acetrainer.window import LINGER, Window, report_text
from acetrainer.worker import Mark, Status
from acetrainer.zoom import CHANGED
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
        self.assertEqual((w.tabs.currentIndex(), self.opened(w), w.head.text()), (1, [1], "Not set up yet"))
        self.assertFalse(w.main.isEnabled())
        self.enter_id(rig, w)
        self.assertIn("HP 900 / Shield 1,200     Map 3003", w.facts.text())
        self.assertEqual((self.opened(w), w.steps[0].mark.text(), w.text.text()),
                         ([2], "✓", "Next: record a route to your spot."))
        self.assertFalse(w.main.isEnabled())
        w.record.click()
        self.after(rig, w)
        self.assertEqual((w.recording.title.text(), w.record.text()), ("Recording", "Save   F8"))
        self.assertIn("Save route", w.main.text())
        for way in range(0, int(CANYON.length), 20):
            rig.game.pos = CANYON.at(way)
            rig.worker.step()
        w.main.click()
        self.after(rig, w)
        self.assertEqual((w.routes.count(), w.saved.count(), self.opened(w)), (1, 1, []))
        with mock.patch.object(QInputDialog, "getText", return_value=(" Hẻm núi ", True)):
            w.rename.trigger()
        rig.game.pos = CANYON.points[0]
        rig.worker.step()
        self.assertTrue(w.main.isEnabled() and "Start" in w.main.text())
        w.main.click()
        self.after(rig, w, 5)
        self.assertEqual(w.head.text(), "Flying to your spot")
        self.assertIn("Stop", w.main.text())
        for field in (w.routes, w.saved, w.more, w.move_spot, w.ident, w.limit, w.record):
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
                w.delete.trigger()
            self.assertEqual(w.routes.count(), left)

    def test_move_the_spot_export_and_import(self):
        rig, w = self.open()
        w.store.save(Route("Bãi: 1/2", 3003, CANYON.points))
        w._show_routes()
        self.assertFalse(w.move_spot.isEnabled())       # not in the game
        self.enter_id(rig, w)
        self.assertTrue(w.move_spot.isEnabled())
        self.assertEqual(w.recording.title.text(), "Record a new route")
        end, rig.game.stopped = CANYON.points[-1], True
        rig.game.pos = (end[0] + 250, end[1], end[2])
        self.after(rig, w)
        self.assertEqual(w.recording.title.text(), "Make this route longer")
        w.move_spot.click()
        self.after(rig, w)
        self.assertEqual((w.routes.count(), w.routes.currentData().points[-1]), (2, rig.game.pos))
        self.assertIn("new spot", w.routes.currentText())
        self.after(rig, w)
        self.assertIs(rig.worker._route, w.routes.currentData())
        self.assertIn("straight line", w.text.text())
        rig.game.map = 5
        self.after(rig, w)
        self.assertFalse(w.move_spot.isEnabled())
        self.assertEqual(w.moving.hint.text(), "This route is for map 3003. You are on 5.")

        out = self.folder / "out.json"
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(str(out), "")) as ask:
            w.export.trigger()
            w.routes.setCurrentIndex(next(i for i in range(2) if w.routes.itemText(i).startswith("Bãi")))
            w.export.trigger()
        self.assertTrue(ask.call_args[0][2].endswith("Bãi- 1-2.json"), ask.call_args)
        self.assertEqual(w.store.read(out).name, "Bãi: 1/2")
        self.assertEqual(w.routes.count(), 2)
        w.store.delete(w.routes.currentData())
        w._show_routes()
        with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(str(out), "")):
            w.take.trigger()
            self.assertEqual((w.routes.count(), w.routes.currentText(), w.message), (2, "Bãi: 1/2", ""))
            out.write_text("{}", "utf-8")
            w.take.trigger()
        w.refresh()
        self.assertEqual((w.routes.count(), w.text.text()), (2, "That file is not a route."))
        for ask in ("getSaveFileName", "getOpenFileName"):
            with mock.patch.object(QFileDialog, ask, return_value=("", "")):     # cancelled
                (w.export if "Save" in ask else w.take).trigger()
        self.assertEqual(w.routes.count(), 2)

    def test_only_routes_of_the_nation(self):
        rig, w = self.open()
        for name, nation in (("a1", "ANI"), ("a2", "ANI"), ("b1", "BCU"), ("b2", "BCU")):
            w.store.save(Route(name, 3003, CANYON.points, nation=nation))
        listed = lambda w: [w.routes.itemText(i) for i in range(w.routes.count())]
        w._show_routes()
        self.assertEqual(listed(w), ["a1", "a2", "b1", "b2"])           # nobody is there yet
        w.routes.setCurrentIndex(3)
        self.enter_id(rig, w)
        self.after(rig, w)
        self.assertEqual((listed(w), w.routes.currentText(), w.saved.currentText()), (["b1", "b2"], "b2", "b2"))
        self.assertEqual((w.steps[0].about.text(), w.steps[1].about.text()), ("Connected, BCU", "2 BCU routes"))
        self.assertEqual([r.name for r in rig.worker._routes], ["b1", "b2"])
        rig.game.nation = "ANI"                                         # another character
        self.after(rig, w)
        self.assertEqual(listed(w), ["a1", "a2"])
        w.routes.setCurrentIndex(1)
        for nation in ("", "ANI"):                                      # cannot be read for a moment
            rig.game.nation = nation
            self.after(rig, w)
            self.assertEqual((listed(w), w.routes.currentText()), (["a1", "a2"], "a2"))
        rig.game.nation = "BCU"
        self.after(rig, w)
        self.assertEqual(w.routes.currentText(), "b2")                  # each has its own choice
        out = self.folder / "out.json"
        w.store.write(Route("x", 3003, CANYON.points, nation="ANI"), out)
        with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(str(out), "")):
            w.take.trigger()
        w.refresh()
        self.assertEqual((w.routes.currentText(), w.text.text()),
                         ("b2", "Imported “x”. It is for ANI, so only ANI characters see it."))
        w.close()

        rig, w = self.open()                                            # the choices are kept
        self.assertEqual(w.routes.currentText(), "b2")
        rig.game.nation = "ANI"
        self.after(rig, w)
        self.after(rig, w)
        self.assertEqual(w.routes.currentText(), "a2")
        for i in range(3):
            w.store.delete(w.routes.currentData())
            w._show_routes()
        w.refresh()
        self.assertEqual((listed(w), w.length.text()), ([], "No ANI route yet. Record one in Setup."))
        self.assertFalse(w.main.isEnabled())
        self.assertReadable(w)

    def test_the_list_does_not_change_while_training(self):
        rig, w = self.open()
        w.store.save(Route("b", 3003, CANYON.points, nation="BCU"))
        w._show_routes()
        self.enter_id(rig, w)
        rig.worker.start()
        self.after(rig, w)
        rig.game.nation = "ANI"
        self.after(rig, w)
        self.assertEqual((w.routes.count(), w.nation), (1, "BCU"))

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

    def test_access_cards(self):
        from tests.test_city import ROUTE, CityRig
        rig = CityRig()
        w = Window(rig.worker, self.folder)
        w.timer.stop()
        self.addCleanup(w.close)
        w.store.save(ROUTE)
        w._show_routes()
        self.enter_id(rig, w)
        self.assertTrue(w.use.isEnabled())              # the way is known without a recording
        self.assertEqual(w.use_note.text(), "5 in the bag, in any cell.")
        self.assertEqual((len(w.steps), self.opened(w)), (2, []))           # nothing to set up for the cities
        self.assertEqual((w.use.isEnabled(), w.use.isChecked()), (True, True))
        w.main.click()
        self.after(rig, w)
        self.assertIn("Cards 5", w.facts.text())
        self.assertFalse(w.use.isEnabled())
        rig.game.push_to_city()
        self.after(rig, w, 3)
        self.assertEqual(w.head.text(), "Going back in from the city")
        rig.run(60, until=lambda s: s.mode == "flying")
        rig.run(3)
        w.refresh()
        self.assertIn("Cards 4", w.facts.text())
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

    def test_buying_cards_is_off_until_ticked(self):
        from tests.test_city import ROUTE, CityRig
        rig = CityRig(cards=0)
        w = Window(rig.worker, self.folder)
        w.timer.stop()
        self.addCleanup(w.close)
        w.store.save(Route("training", ROUTE.map, ROUTE.points))
        w._show_routes()
        self.enter_id(rig, w)
        self.assertEqual((w.buy.isChecked(), w.buy.isEnabled()), (False, True))
        rig.game.fill([121])
        rig.game.with_points(5)
        self.after(rig, w, 3)
        self.assertTrue(w.buy.isEnabled())
        self.assertNotIn("SP Points", w.use_note.text())
        w.buy.click()
        self.after(rig, w)
        self.assertEqual(rig.worker._plan, (3, True, True, False))
        self.assertIn("5 SP Points, enough to buy 2 more.", w.use_note.text())
        rig.game.with_points(1)
        self.after(rig, w, 3)
        self.assertIn("1 SP Points, enough to buy none.", w.use_note.text())
        w.use.click()                                   # without going back in there is nothing to buy for
        self.after(rig, w)
        self.assertEqual((w.buy.isEnabled(), w.buy.isChecked()), (False, True))
        self.assertNotIn("SP Points", w.use_note.text())
        again = Window(rig.worker, self.folder)
        again.timer.stop()
        self.addCleanup(again.close)
        self.assertTrue(again.buy.isChecked())          # remembered

    def test_taking_spi_to_the_warehouse_is_off_until_ticked(self):
        from tests.test_city import ROUTE, CityRig
        rig = CityRig(cards=2)
        w = Window(rig.worker, self.folder)
        w.timer.stop()
        self.addCleanup(w.close)
        w.store.save(Route("training", ROUTE.map, ROUTE.points))
        w._show_routes()
        self.enter_id(rig, w)
        self.after(rig, w, 3)
        self.assertEqual((w.bank.isChecked(), w.bank.isEnabled(), w.bank_note.text()), (False, True, "100,000,000 in the bag."))
        w.bank.click()
        self.after(rig, w, 3)
        self.assertEqual(rig.worker._plan, (3, True, False, True))
        self.assertIn("no portal item", w.bank_note.text())
        rig.game.items[113] = rig.game.items[130]._replace(number=7009210, uid=9113, cell=113)
        self.after(rig, w, 3)
        self.assertNotIn("portal", w.bank_note.text())
        w.use.click()
        self.after(rig, w)
        self.assertEqual((w.bank.isEnabled(), w.bank.isChecked()), (False, True))
        self.assertIn("Needs the access cards", w.bank_note.text())
        again = Window(rig.worker, self.folder)
        again.timer.stop()
        self.addCleanup(again.close)
        self.assertTrue(again.bank.isChecked())         # remembered

    def assertReadable(self, widget):
        """No label is lower than its text needs."""
        for _ in range(3):
            self.app.processEvents()
        for one in widget.findChildren(QLabel):
            if one.isVisible() and one.text():
                need = one.heightForWidth(one.width()) if one.wordWrap() else one.sizeHint().height()
                self.assertGreaterEqual(one.height(), need, one.text())

    def test_small_screen(self):
        """It is never higher than the free part of the screen; the tab scrolls, and the big button stays in view."""
        rig, w = self.open()
        self.enter_id(rig, w)
        w.farm.on.setChecked(True)
        for high in (714, 560, 2000):
            w._room = lambda high=high: QRect(0, 0, 1024, high)
            w.move(300, 200)
            w.show()
            for n in (1, 0):
                w.tabs.setCurrentIndex(n)
                for _ in range(4):
                    self.app.processEvents()
            frame, bar = w.frameGeometry(), w.tabs.widget(0).verticalScrollBar()
            self.assertLessEqual(frame.height(), high)
            self.assertTrue(frame.top() >= 0 and frame.bottom() < high, frame)
            self.assertEqual(bar.maximum() > 0, high < 1000, (high, bar.maximum(), w.height()))
            self.assertLess(w.main.mapTo(w, w.main.rect().bottomLeft()).y(), 200)
            self.assertReadable(w)
            last = w.place
            w.tabs.widget(0).ensureWidgetVisible(last)
            self.assertTrue(w.tabs.widget(0).viewport().rect().contains(last.mapTo(w.tabs.widget(0).viewport(), last.rect().center())))

    def test_the_wheel_scrolls_and_changes_nothing(self):
        rig, w = self.open()
        w._room = lambda: QRect(0, 0, 1024, 560)
        w.farm.on.setChecked(True)
        w.tabs.setCurrentIndex(0)
        w.show()
        for field in (w.limit, w.place, w.farm.distance):
            field.clearFocus()
            before = field.text() if hasattr(field, "text") else field.currentText()
            middle = QPointF(field.rect().center())
            self.app.sendEvent(field, QWheelEvent(middle, QPointF(field.mapToGlobal(middle)), QPoint(), QPoint(0, -120),
                                                  Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                                  Qt.ScrollPhase.NoScrollPhase, False))
            self.assertEqual(field.text() if hasattr(field, "text") else field.currentText(), before)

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
        heights = []
        for n in (0, 1, 0, 1):
            w.tabs.setCurrentIndex(n)
            self.assertReadable(w)
            heights.append(w.height())
        self.assertGreater(abs(heights[0] - heights[1]), 20)
        self.assertEqual(heights[:2], heights[2:])      # no empty room left over
        for n in range(2):                              # Windows refuses to make a window lower than this
            w.tabs.setCurrentIndex(n)
            self.app.processEvents()
            self.assertLessEqual(QLayout.closestAcceptableSize(w, w.size()).height(), w.height(), n)
        self.assertEqual(w.width(), 480)
        for text in ("Short.", "The game window has another size than when the city trip was recorded " * 2, "Short."):
            for won in ("", won_text(Status(spi=1_935_241_366, wp=888_888_888, spi_won=888_888_888, wp_won=88_888_888))):
                w.over.show_over(rig.game.area(), "Top left", "Needs you", "red", text, "Home starts", won=won)
                self.assertReadable(w.over)

    def test_time_since_the_start(self):
        start = datetime(2027, 1, 2, 10, 47).timestamp()
        for seconds, words in ((0, "0 min"), (59, "0 min"), (60, "1 min"), (3599, "59 min"), (3600, "1 h 00 min"),
                               (7500, "2 h 05 min"), (93_600, "26 h 00 min"), (-5, "0 min")):     # -5: the clock was set back
            self.assertEqual(time_text(start, start + seconds), f"Started 10:47     {words}")

    def test_short_numbers(self):
        for number, words in ((0, "0"), (999, "999"), (1000, "1.0K"), (12_399, "12.3K"), (999_999, "999.9K"), (1_000_000, "1.0M"),
                              (2_168_880, "2.1M"), (999_999_999, "999.9M"), (1_935_241_366, "1.9B"), (2_000_000_000, "2.0B")):
            self.assertEqual(short(number), words)
        self.assertEqual(won_text(Status()), "")
        self.assertEqual(won_text(Status(spi=1_935_241_366, wp=0)), "SPI 1.9B     WP 0")
        self.assertEqual(won_text(Status(spi=5, wp=2_168_880, wp_won=330)), "SPI 5     WP 2.1M (+330)")
        self.assertEqual(won_text(Status(wp=7)), "WP 7")              # the SPI cannot be read

    def test_cities_have_the_names_players_use(self):
        rig, w = self.open()
        self.enter_id(rig, w)
        for number, name in ((1051, "Map BCU"), (1052, "Map ANI"), (9011, "Map 9011")):
            rig.game.map = number
            self.after(rig, w, 1)
            self.assertIn(name, w.facts.text())

    def test_the_setup_is_there_when_every_step_is_closed(self):
        """Then no text on it wraps, and Qt gives no height for a width."""
        rig, w = self.open()
        self.enter_id(rig, w)
        w.store.save(Route("good", 3003, CANYON.points))
        w._show_routes()
        w.refresh()
        w.show()
        lines = sum(step.line.minimumHeight() for step in w.steps)
        for way in ("opened", *range(len(w.steps)), *range(len(w.steps)), "came back"):
            with self.subTest(way):
                if isinstance(way, int):
                    w._open_step(way)
                    self.assertReadable(w)
                    self.assertEqual(self.opened(w), [way + 1])
                    w._open_step(way)
                elif way == "came back":
                    w.tabs.setCurrentIndex(0)
                    self.assertReadable(w)
                w.tabs.setCurrentIndex(1)
                self.assertReadable(w)
                self.assertEqual(self.opened(w), [])
                self.assertGreaterEqual(w.tabs.currentWidget().height(), lines)
                self.assertLess(w.tabs.currentWidget().height(), lines + 40)        # no empty room left over
                for step in w.steps:
                    self.assertGreaterEqual(step.line.height(), step.line.minimumHeight())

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
        self.assertIn("End stops", o.facts.text())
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

    def pick(self, box, index):
        """As the player does."""
        box.setCurrentIndex(index)
        box.activated.emit(index)

    def test_farm(self):
        from tests.test_farm import SLOTS, FakeFarm, SPOT
        rig = Rig(FakeFarm, pos=SPOT, slots=(0,) + SLOTS[1:])
        rig.worker._make_bag = lambda mem, address: rig.game
        rig.worker._make_zoom = lambda pid: mock.Mock(pid=pid, status=CHANGED)
        w = Window(rig.worker, self.folder)
        w.timer.stop()
        w.quick.stop()
        self.addCleanup(w.close)
        w.store.save(Route("good", 3003, CANYON.points))
        w._show_routes()
        self.assertIsNone(w.farm.plan())
        w.tabs.setCurrentIndex(0)
        w.show()
        self.assertReadable(w)
        low = w.height()
        w.farm.on.setChecked(True)
        self.assertReadable(w)
        self.assertGreater(w.height(), low + 100)
        w.farm.on.setChecked(False)
        self.assertReadable(w)
        room = w.screen().availableGeometry()
        w.move(50, room.bottom() - low - 5)                 # low on the screen: it moves up as it grows
        w.farm.on.setChecked(True)
        self.assertReadable(w)
        self.assertTrue(w.y() == room.top() or w.frameGeometry().bottom() <= room.bottom())
        self.enter_id(rig, w)
        self.assertReadable(w)
        self.assertEqual(w.width(), 480)
        left, right = w.farm.fire.values()
        siege, shield, box, skills, supplies = w.farm.use.values()
        self.assertEqual([left.itemText(i) for i in range(left.count())], [
            "Rantea, 6,000 shots, worn", "Tamuz Big Smash, 3,500 shots, cell 5", "Tamuz Big Smash, 900 shots, cell 28",
            "Do not fire"])
        self.assertEqual([right.itemText(i) for i in range(right.count())], ["Arien, 5,700 shots, worn", "Do not fire"])
        self.assertEqual((skills.about.text(), supplies.about.text()), ("key 9, page 2", "key 0, page 2"))
        self.assertEqual((siege.about.text(), shield.about.text()), ("not on a quick slot", "key 2, page 1"))
        self.assertEqual(box.about.text(), "3 in the bag, key 0, page 1")
        rig.game.slots[0] = SLOTS[0]
        self.pick(right, 1)
        self.pick(left, 2)
        shield.check.setChecked(False)
        w.farm.distance.setValue(500_000)
        self.assertEqual(w.farm.plan(), (500_000, (602, None), (SLOTS[0], SLOTS[9], SLOTS[18], SLOTS[19]), True))
        rig.run(3)
        w.main.click()
        rig.run(60, until=lambda s: "Firing" in s.text)
        rig.run(1)
        w.refresh()
        self.assertEqual((w.head.text(), rig.game.buttons), ("Farming", {"left"}))
        self.assertIn("Firing.", w.text.text())
        rig.game.money += 12_345
        rig.run(3)
        w.refresh()
        money, clock = w.over.won.text().split("\n")
        self.assertEqual(money, "SPI 200.0M (+12.3K)     WP 0")
        self.assertRegex(clock, r"^Started \d\d:\d\d     0 min$")
        self.assertReadable(w.over)
        self.assertFalse(w.farm.on.isEnabled() or left.isEnabled())
        self.assertEqual((left.currentText(), right.currentText()), (
            f"Tamuz Big Smash, {rig.worker.status.gear.weapons[0].shots:,} shots, worn", "Do not fire"))
        self.assertIn("Gear: (Weapon(name='Tamuz Big Smash', shots=", report_text(rig.worker.status, {}))
        w.main.click()
        self.after(rig, w)
        self.assertEqual((w.head.text(), rig.game.buttons), ("Ready", set()))
        wanted = w.farm.plan()
        killed = w._load_settings()
        self.assertTrue(killed["view changed"])
        w.close()
        self.assertFalse(w._load_settings()["view changed"])
        rig, w = self.open()
        self.after(rig, w)
        self.assertFalse(rig.worker._restore)
        w.close()
        killed["view changed"] = True                           # as if it was killed while farming
        w.settings_file.write_text(json.dumps(killed), "utf-8")
        rig, w = self.open()
        self.assertEqual((w.farm.plan(), rig.worker._farm), (wanted, None))
        zoom = mock.Mock(pid=7, status="")
        rig.worker._make_zoom = lambda pid: zoom
        self.after(rig, w)
        zoom.reset.assert_called_once()
        self.assertEqual(rig.worker._farm, wanted)
        w.farm.set_values({"on": 1, "distance": "x", "not": 5})
        self.assertIsNone(w.farm.plan())

    def test_damaged_files_do_not_stop_it(self):
        (self.folder / "settings.json").write_text("[1", "utf-8")
        (self.folder / "route-1.json").write_text("{", "utf-8")
        (self.folder / "city-1051-1.json").write_text("{", "utf-8")      # a trip saved by an older version: not used any more
        rig, w = self.open()
        self.assertNotIn("city", w.message)
        w.store.save(Route("good", 3003, CANYON.points))
        w._show_routes()
        w.refresh()
        self.assertEqual(w.routes.count(), 1)
        self.assertIn("route-1.json", w.text.text())
