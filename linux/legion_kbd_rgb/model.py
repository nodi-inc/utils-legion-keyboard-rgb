"""Modes, persisted settings and the tap/hold logic. No Qt, no I/O on the device."""
import colorsys
import enum
import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

DEFAULT_SOLID = (0x58, 0x05, 0xFF)  # firmware default of the Legion 5 15AHP11
MIN_CYCLE, MAX_CYCLE, DEFAULT_CYCLE = 2, 20, 8  # Aurora: seconds per color cycle
MIN_BRIGHTNESS, MAX_BRIGHTNESS, BRIGHTNESS_STEP = 10, 100, 10  # percent

HOLD_THRESHOLD = 0.4      # shorter press = tap (next mode)
SPEED_STEP = 0.35         # while holding in Aurora, move one step this often
MAX_HOLD = 30.0           # give up if the release never arrives


class Mode(enum.IntEnum):
    OFF = 0
    SOLID = 1
    AURORA = 2


def hsv(hue, sat=1.0):
    return tuple(int(c * 255) for c in colorsys.hsv_to_rgb(hue % 360 / 360, sat, 1))


def hue_sat_of(rgb):
    hue, sat, _ = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    return hue * 360, sat


def hex_of(rgb):
    return "#%02X%02X%02X" % tuple(rgb)


def parse_hex(text):
    digits = text.removeprefix("#")
    if len(digits) != 6:
        raise ValueError("expected a color like #5805FF")
    return tuple(bytes.fromhex(digits))


def clamp_brightness(percent):
    return max(MIN_BRIGHTNESS, min(MAX_BRIGHTNESS, int(percent)))


def dim(rgb, brightness):
    """Scale a color; a channel that is on never drops to zero, so dark colors keep their hue."""
    return tuple(max(1, round(c * brightness / 100)) if c else 0 for c in rgb)


def clamp_cycle(seconds):
    return max(MIN_CYCLE, min(MAX_CYCLE, int(seconds)))


def default_state_file():
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(base) / "legion-kbd-rgb/state.json"


@dataclass
class Settings:
    mode: Mode = Mode.AURORA
    solid: tuple = DEFAULT_SOLID
    cycle: int = DEFAULT_CYCLE
    brightness: int = MAX_BRIGHTNESS

    @classmethod
    def load(cls, path):
        try:
            data = json.loads(path.read_text())
            return cls(Mode(data["mode"]), parse_hex(data["solid"]), clamp_cycle(data["cycle"]),
                       clamp_brightness(data.get("brightness", MAX_BRIGHTNESS)))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            log.warning("Ignoring unreadable state %s: %s", path, e)
            return cls()

    def save(self, path):
        data = {"mode": int(self.mode), "solid": hex_of(self.solid), "cycle": self.cycle,
                "brightness": self.brightness}
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data) + "\n")
            tmp.replace(path)
        except OSError as e:
            log.warning("Could not save state: %s", e)


class Controller:
    """Turns hotkey press/release into mode changes and adjustments.

    Tap: next mode. Hold: open the color wheel in Solid, step the speed in Aurora.
    `view` receives render(settings), show_mode(settings), show_adjust(settings),
    show_brightness(settings), open_picker(settings) and set_ticking(bool); while ticking, tick() must be called about every 30 ms.
    """

    def __init__(self, settings, view, state_file, clock=time.monotonic):
        self.settings = settings
        self.view = view
        self.state_file = state_file
        self.clock = clock
        self.adjusting = False
        self._pressed_at = None
        self._last_step = 0.0

    def apply(self, mode=None, show=True):
        if mode is not None:
            self.settings.mode = Mode(mode)
        self.view.render(self.settings)
        if show:
            self.view.show_mode(self.settings)
        self.settings.save(self.state_file)

    def preview_solid(self, rgb):
        """Show a color on the keyboard without saving it yet."""
        self.settings.mode, self.settings.solid = Mode.SOLID, tuple(rgb)
        self.view.render(self.settings)

    def preview_brightness(self, percent):
        self.settings.brightness = clamp_brightness(percent)
        self.view.render(self.settings)

    def set_brightness(self, percent):
        self.preview_brightness(percent)
        self.view.show_brightness(self.settings)
        self.settings.save(self.state_file)

    def step_brightness(self, direction):
        self.set_brightness(self.settings.brightness + direction * BRIGHTNESS_STEP)

    def set_solid(self, rgb):
        self.settings.solid = tuple(rgb)
        self.apply(Mode.SOLID)

    def next(self):
        self.apply((self.settings.mode + 1) % 3)

    def press(self):
        if self._pressed_at is not None:
            return
        if self.settings.mode == Mode.OFF:  # nothing to adjust: switch at once
            self.next()
            return
        self._pressed_at = self.clock()
        self.view.set_ticking(True)

    def release(self):
        if self._pressed_at is None:
            return
        self._pressed_at = None
        self.view.set_ticking(False)
        if self.adjusting:
            self.adjusting = False
            self.apply()
        else:
            self.next()

    def tick(self):
        if self._pressed_at is None:
            return
        now = self.clock()
        if not self.adjusting:
            if now - self._pressed_at < HOLD_THRESHOLD:
                return
            if self.settings.mode == Mode.SOLID:
                self._pressed_at = None  # the wheel stays open; the release means nothing
                self.view.set_ticking(False)
                self.view.open_picker(self.settings)
                return
            self.adjusting = True
            self._last_step = float("-inf")  # first speed step happens immediately
        if now - self._pressed_at > MAX_HOLD:
            log.warning("No key release received after %d s; keeping the current value", MAX_HOLD)
            self.release()
            return
        s = self.settings
        if now - self._last_step < SPEED_STEP:
            return
        self._last_step = now
        s.cycle = MAX_CYCLE if s.cycle <= MIN_CYCLE else s.cycle - 1
        self.view.render(s)
        self.view.show_adjust(s)
