import tempfile
import unittest
from pathlib import Path
from unittest import mock

from legion_kbd_rgb import firmware_mode, lamp
from legion_kbd_rgb.model import Controller, Mode, Settings, dim, hsv


class View:
    def __init__(self):
        self.ticking = False
        self.opened = 0

    def render(self, s): pass
    def show_mode(self, s): pass
    def show_adjust(self, s): pass
    def show_brightness(self, s): pass
    def open_picker(self, s): self.opened += 1
    def set_ticking(self, on): self.ticking = on


class ControllerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "sub/state.json"
        self.now = 100.0
        self.view = View()

    def make(self, mode, **kw):
        self.s = Settings(mode, **kw)
        return Controller(self.s, self.view, self.file, lambda: self.now)

    def hold(self, c, seconds):
        for _ in range(round(seconds / 0.03)):
            self.now += 0.03
            c.tick()

    def test_taps_cycle_modes(self):
        c = self.make(Mode.OFF)
        seen = []
        for _ in range(3):
            c.press(); self.now += 0.08; c.release(); self.now += 0.08
            seen.append(self.s.mode)
        self.assertEqual(seen, [Mode.SOLID, Mode.AURORA, Mode.OFF])

    def test_hold_in_solid_opens_wheel(self):
        c = self.make(Mode.SOLID, solid=(255, 0, 0))
        c.press(); self.hold(c, 0.5)
        self.assertEqual(self.view.opened, 1)
        self.hold(c, 1); c.release()
        self.assertEqual((self.view.opened, self.view.ticking), (1, False))
        self.assertEqual((self.s.mode, self.s.solid), (Mode.SOLID, (255, 0, 0)))
        c.preview_solid((1, 2, 3))
        self.assertFalse(self.file.exists())
        c.set_solid((1, 2, 3))
        self.assertEqual(Settings.load(self.file), self.s)

    def test_hold_steps_speed_and_wraps(self):
        c = self.make(Mode.AURORA, cycle=3)
        c.press(); self.hold(c, 0.4 + 0.5); c.release()
        self.assertEqual((self.s.mode, self.s.cycle), (Mode.AURORA, 20))

    def test_lost_release_ends(self):
        c = self.make(Mode.AURORA)
        c.press(); self.hold(c, 31)
        self.assertFalse(self.view.ticking or c.adjusting)

    def test_brightness(self):
        c = self.make(Mode.AURORA, brightness=90)
        for _ in range(3):
            c.step_brightness(1)
        self.assertEqual(self.s.brightness, 100)
        c.set_brightness(3)
        self.assertEqual(Settings.load(self.file), self.s)
        self.assertEqual(self.s.brightness, 10)
        self.assertEqual(dim((255, 4, 0), 10), (26, 1, 0))
        self.assertEqual(dim((1, 2, 255), 100), (1, 2, 255))

    def test_state_from_older_version(self):
        self.file.parent.mkdir()
        self.file.write_text('{"mode": 1, "solid": "#010203", "cycle": 3}')
        self.assertEqual(Settings.load(self.file), Settings(Mode.SOLID, (1, 2, 3), 3, 100))

    def test_bad_state_falls_back(self):
        self.file.parent.mkdir()
        for text in ("", "[]", '{"mode": 9, "solid": "#000000", "cycle": 3}', '{"mode":1,"solid":5,"cycle":3}'):
            self.file.write_text(text)
            self.assertEqual(Settings.load(self.file), Settings())


class LampTest(unittest.TestCase):
    def setUp(self):
        self.modes = []
        patcher = mock.patch.object(lamp, "set_firmware_mode", self.modes.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_reports(self):
        sent = []
        with mock.patch.object(lamp, "_set_feature", lambda fd, d: sent.append(d)), \
             mock.patch.object(lamp, "_get_feature", lambda *a: bytes([1, 1, 0] + [0] * 20)), \
             mock.patch.object(lamp, "find_lamp_array", lambda: "/dev/null"):
            l = lamp.Lamp()
            l.set_color(hsv(0))
            l.set_color((0, 0, 0))
            l.release_to_firmware()
            l.close()
        self.assertEqual(self.modes, ["app", "firmware"])  # claimed once, not per frame
        self.assertEqual(sent, [b"\6\0", b"\5\1\0\0\0\0\xff\0\0\1", b"\6\0", b"\5\1\0\0\0\0\0\0\0\0", b"\6\1"])

    def test_reopens_stale_device_once(self):
        calls = []

        def flaky(fd, data):
            calls.append(data)
            if len(calls) == 1:
                raise OSError(19, "gone")
        with mock.patch.object(lamp, "_set_feature", flaky), \
             mock.patch.object(lamp, "_get_feature", lambda *a: bytes(23)), \
             mock.patch.object(lamp, "find_lamp_array", lambda: "/dev/null"):
            l = lamp.Lamp()
            l.set_color((1, 2, 3))
            l.close()
        self.assertEqual(len(calls), 3)
        self.assertEqual(self.modes, ["app", "app"])  # a re-enumerated device is claimed again


class WheelTest(unittest.TestCase):
    def test_points_and_colors(self):
        from legion_kbd_rgb.picker import CENTER, WHEEL_R, color_at, point_of
        x, y = CENTER.x(), CENTER.y()
        self.assertEqual(color_at(x, y), (255, 255, 255))
        self.assertEqual(color_at(x + WHEEL_R * 3, y), (255, 0, 0))  # clamped to the edge
        for rgb in ((255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 128, 128)):
            at = point_of(rgb)
            for got, want in zip(color_at(at.x(), at.y()), rgb):
                self.assertAlmostEqual(got, want, delta=2)


class SliderTest(unittest.TestCase):
    def test_steps_and_ends(self):
        from legion_kbd_rgb.picker import SLIDER, brightness_at
        left, right = SLIDER.left(), SLIDER.right()
        self.assertEqual([brightness_at(x) for x in (left - 50, left, right - 1, right + 50)], [10, 10, 100, 100])
        self.assertEqual(brightness_at((left + right) / 2) % 5, 0)


class HexEntryTest(unittest.TestCase):
    def test_typing(self):
        from legion_kbd_rgb.picker import HexEntry
        e = HexEntry()
        for c in "f\x1bz8 80":
            e.type(c)
        self.assertEqual((e.digits, e.color(), e.color(short=True)), ("F880", None, None))
        e.type("0"); e.type("a")
        self.assertEqual(e.color(), (0xF8, 0x80, 0x0A))
        e.type("1")  # starts a new code
        self.assertEqual(e.digits, "1")
        e.type("#"); self.assertEqual(e.digits, "")
        e.type("f80"); self.assertEqual(e.color(short=True), (255, 0x88, 0))
        e.type("  #12ab34\n"); self.assertEqual(e.color(), (0x12, 0xAB, 0x34))

    def test_backspace_edits_current_color(self):
        from legion_kbd_rgb.picker import HexEntry
        e = HexEntry()
        e.backspace((255, 0, 0)); e.type("8")
        self.assertEqual(e.color(), (255, 0, 8))


class FirmwareModeTest(unittest.TestCase):
    def test_reports_are_exact(self):
        for mode, value in (("app", 0), ("firmware", 1)):
            data = firmware_mode.report(mode)
            self.assertEqual(len(data), 960)
            self.assertEqual(data[:5], bytes([7, 0xAA, 0xC0, 3, value]))
            self.assertFalse(any(data[5:]))

    def test_only_matching_device(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, product, desc in (("hidraw0", "89DB", firmware_mode.COLLECTION),
                                        ("hidraw1", "C615", lamp.LAMP_ARRAY_PREFIX),
                                        ("hidraw2", "C615", b"x" + firmware_mode.COLLECTION)):
                d = Path(tmp, name, "device")
                d.mkdir(parents=True)
                (d / "uevent").write_text(f"HID_ID=0003:0000048D:0000{product}\n")
                (d / "report_descriptor").write_bytes(desc)
            self.assertEqual(firmware_mode.find_device(Path(tmp)), "/dev/hidraw2")
