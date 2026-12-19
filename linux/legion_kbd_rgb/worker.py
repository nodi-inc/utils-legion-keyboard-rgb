"""Thread that owns the keyboard, so a slow or missing device never blocks the UI."""
import logging
import threading
import time

from .lamp import Lamp
from .model import MAX_BRIGHTNESS, Mode, dim, hsv

log = logging.getLogger(__name__)

FRAME = 1 / 30
REFRESH = 5.0  # re-apply static modes: the firmware may take the keyboard back


class LightingWorker:
    def __init__(self, lamp=None):
        self._lamp = lamp or Lamp()
        self._cond = threading.Condition()
        self._request = (Mode.OFF, (0, 0, 0), 8, MAX_BRIGHTNESS)
        self._dirty = True
        self._claim = False
        self._stopping = False
        self._thread = threading.Thread(target=self._run, name="lighting", daemon=True)

    def start(self):
        self._thread.start()

    def set(self, mode, solid, cycle, brightness):
        with self._cond:
            # Fn+Space can give the keyboard back to the firmware; changing mode reclaims it.
            self._claim |= mode != self._request[0]
            self._request = (mode, solid, cycle, brightness)
            self._dirty = True
            self._cond.notify()

    def kick(self):
        """Re-apply now, e.g. after resume."""
        with self._cond:
            self._claim = True
            self._dirty = True
            self._cond.notify()

    def stop(self):
        with self._cond:
            self._stopping = True
            self._cond.notify()
        self._thread.join(3)

    def _run(self):
        hue, last, failures = 0.0, time.monotonic(), 0
        while True:
            with self._cond:
                if self._stopping:
                    break
                mode, color, cycle, brightness = self._request
                self._dirty = False
                claim, self._claim = self._claim, False
            if claim:
                self._lamp.claim()
            now = time.monotonic()
            if mode == Mode.AURORA:
                hue = (hue + (now - last) * 360 / cycle) % 360
                color = hsv(hue)
            elif mode == Mode.OFF:
                color = (0, 0, 0)
            last = now
            try:
                self._lamp.set_color(dim(color, brightness))
                if failures:
                    log.info("Keyboard available again")
                failures = 0
                wait = FRAME if mode == Mode.AURORA else REFRESH
            except OSError as e:
                if not failures:
                    log.warning("Keyboard not available (%s); retrying", e)
                failures += 1
                wait = min(10.0, 0.5 * 2 ** min(failures, 5))
            with self._cond:
                # While the device is missing, new requests must not defeat the backoff for long.
                self._cond.wait_for(lambda: self._stopping or (self._dirty and not failures), wait)
        try:
            self._lamp.release_to_firmware()
        except OSError as e:
            log.warning("Could not hand the keyboard back to the firmware: %s", e)
        self._lamp.close()
