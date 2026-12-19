"""Color wheel: hue around the circle, saturation from the white center to the edge."""
import math
import string
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QUrl, Signal, Slot
from PySide6.QtGui import (QColor, QConicalGradient, QGuiApplication, QKeySequence, QLinearGradient, QPainter,
                           QPen, QRadialGradient)
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuick import QQuickPaintedItem

from .model import (BRIGHTNESS_STEP, DEFAULT_SOLID, MAX_BRIGHTNESS, MIN_BRIGHTNESS, clamp_brightness, hex_of, hsv,
                    hue_sat_of, parse_hex)
from .osd import draw_box, draw_dot, draw_sun, draw_text, font, text_width, white

SIZE = (320, 464)
CENTER, WHEEL_R = QPointF(160, 174), 124
SLIDER = QRectF(56, 323, 166, 10)  # brightness


def color_at(x, y):
    """Color under a point of the panel; points outside the wheel clamp to its edge."""
    dx, dy = x - CENTER.x(), CENTER.y() - y
    return hsv(math.degrees(math.atan2(dy, dx)), min(1.0, math.hypot(dx, dy) / WHEEL_R))


def point_of(rgb):
    hue, sat = hue_sat_of(rgb)
    angle = math.radians(hue)
    return CENTER + QPointF(math.cos(angle), -math.sin(angle)) * (sat * WHEEL_R)


def brightness_at(x):
    """Percent under a point of the slider, in steps of 5 so that the ends are easy to hit."""
    span = MAX_BRIGHTNESS - MIN_BRIGHTNESS
    return clamp_brightness(5 * round((MIN_BRIGHTNESS + (x - SLIDER.x()) / SLIDER.width() * span) / 5))


class HexEntry:
    """The color code being typed; digits is None while the field just shows the current color."""

    def __init__(self):
        self.digits = None

    def type(self, text):
        """Add typed or pasted text. A "#" starts over; anything that is not a hex digit is skipped."""
        before, hash_sign, after = text.rpartition("#")
        if hash_sign:
            self.digits = ""
        new = "".join(c for c in after if c in string.hexdigits).upper()
        if new:
            # A full code replaces what is there, and so does the next digit after one.
            if self.digits is None or len(new) >= 6 or len(self.digits) >= 6:
                self.digits = ""
            self.digits = (self.digits + new)[:6]

    def backspace(self, rgb):
        self.digits = (hex_of(rgb)[1:] if self.digits is None else self.digits)[:-1]

    def color(self, short=False):
        """The typed color once complete, else None. `short` also takes CSS-style #RGB."""
        digits = self.digits or ""
        if short and len(digits) == 3:
            digits = "".join(c * 2 for c in digits)
        return parse_hex(digits) if len(digits) == 6 else None


def draw_wheel_panel(p, rgb, digits=None, brightness=MAX_BRIGHTNESS):
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    panel = QRectF(0.5, 0.5, SIZE[0] - 1, SIZE[1] - 1)
    background = QLinearGradient(panel.topLeft(), panel.bottomLeft())
    background.setColorAt(0, QColor(32, 32, 40, 245))
    background.setColorAt(1, QColor(20, 20, 26, 245))
    draw_box(p, panel, 20, background, white(40))
    draw_text(p, 18, 22, "KEYBOARD COLOR", font(12, bold=True), white(150))

    hues = QConicalGradient(CENTER, 0)
    for i in range(7):
        hues.setColorAt(i / 6, QColor(*hsv(i * 60)))
    draw_dot(p, CENTER, WHEEL_R, hues)
    fade = QRadialGradient(CENTER, WHEEL_R)
    fade.setColorAt(0, white(255))
    fade.setColorAt(1, white(0))
    draw_dot(p, CENTER, WHEEL_R, fade)

    at, color = point_of(rgb), QColor(*rgb)
    draw_dot(p, at + QPointF(0, 2), 12, QColor(0, 0, 0, 90))
    draw_dot(p, at, 11, color, QPen(white(255), 3))
    draw_dot(p, at, 13, Qt.BrushStyle.NoBrush, QPen(QColor(0, 0, 0, 120), 1))

    mid = SLIDER.center().y()
    draw_sun(p, QPointF(SLIDER.x() - 22, mid), white(150))
    track = QLinearGradient(SLIDER.topLeft(), SLIDER.topRight())
    track.setColorAt(0, QColor(*(c // 10 for c in rgb)))
    track.setColorAt(1, color)
    draw_box(p, SLIDER, 5, track, white(60))
    knob = SLIDER.x() + (brightness - MIN_BRIGHTNESS) / (MAX_BRIGHTNESS - MIN_BRIGHTNESS) * SLIDER.width()
    draw_dot(p, QPointF(knob, mid + 2), 9, QColor(0, 0, 0, 90))
    draw_dot(p, QPointF(knob, mid), 9, QColor(236, 238, 242), QPen(QColor(150, 154, 164), 1.5))
    value = f"{brightness}%"
    draw_text(p, 282 - text_width(font(13), value), mid, value, font(13), white(200))

    typing = digits is not None
    mono = font(14, mono=True)
    x = (SIZE[0] - (19 + text_width(mono, "#000000"))) / 2  # fixed, so the text does not move while typing
    draw_box(p, QRectF(x - 14, 356, SIZE[0] - 2 * (x - 14), 30), 8, white(22), white(150 if typing else 60))
    draw_dot(p, QPointF(x + 6, 371), 6, color)
    text = "#" + digits if typing else hex_of(rgb)
    draw_text(p, x + 19, 371, text, mono, white(230))
    if typing and len(digits) < 6:
        caret = x + 20 + text_width(mono, text)
        p.setPen(QPen(white(230), 1.5))
        p.drawLine(QPointF(caret, 363), QPointF(caret, 379))
    small = font(13)
    for y, hint in ((409, "Use the wheel or type a code"), (432, "Enter to keep  ·  Esc to cancel")):
        draw_text(p, (SIZE[0] - text_width(small, hint)) / 2, y, hint, small, white(150))


class Wheel(QQuickPaintedItem):
    picked = Signal(object)
    dimmed = Signal(int)
    accepted = Signal()
    cancelled = Signal()
    rgb = DEFAULT_SOLID
    brightness = MAX_BRIGHTNESS

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)
        self._drag = None
        self._scroll = 0
        self._entry = HexEntry()

    def paint(self, p):
        draw_wheel_panel(p, self.rgb, self._entry.digits, self.brightness)

    def show_color(self, rgb):
        self.rgb = tuple(rgb)
        self._entry.digits = None
        self.update()

    def show_brightness(self, percent):
        self.brightness = percent
        self.update()

    @Slot()
    def accept(self):
        self.accepted.emit()

    def _pick(self, position):
        self.show_color(color_at(position.x(), position.y()))
        self.picked.emit(self.rgb)

    def _dim(self, percent):
        self.show_brightness(clamp_brightness(percent))
        self.dimmed.emit(self.brightness)

    def mousePressEvent(self, event):
        offset = event.position() - CENTER
        self._drag = None
        if math.hypot(offset.x(), offset.y()) <= WHEEL_R + 8:
            self._drag = self._pick
        elif SLIDER.adjusted(-12, -8, 12, 8).contains(event.position()):
            self._drag = lambda position: self._dim(brightness_at(position.x()))
        self.mouseMoveEvent(event)
        event.accept()  # clicks on the panel but off the wheel must not close it

    def mouseMoveEvent(self, event):
        if self._drag:
            self._drag(event.position())

    def mouseReleaseEvent(self, event):
        self._drag = None

    def wheelEvent(self, event):
        # One notch (120) is 5 %; touchpads send many small deltas, so keep the remainder.
        self._scroll += event.angleDelta().y()
        percent = int(self._scroll / 24)
        self._scroll -= percent * 24
        if percent:
            self._dim(self.brightness + percent)
        event.accept()

    def keyPressEvent(self, event):
        held = event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
                                    | Qt.KeyboardModifier.MetaModifier)
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._enter()
        elif event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            up = event.key() == Qt.Key.Key_Up
            self._dim(self.brightness + (BRIGHTNESS_STEP if up else -BRIGHTNESS_STEP))
        elif event.key() == Qt.Key.Key_Backspace:
            self._entry.backspace(self.rgb)
            self._typed()
        elif event.matches(QKeySequence.StandardKey.Paste):
            self._entry.type(QGuiApplication.clipboard().text()[:64])
            self._typed()
        elif not held:  # the hotkey that opens the wheel contains a B
            self._entry.type(event.text())
            self._typed()

    def _typed(self):
        rgb = self._entry.color()
        if rgb:
            self.rgb = rgb
            self.picked.emit(rgb)
        self.update()

    def _enter(self):
        """Close, unless a code is half typed."""
        if self._entry.digits:
            rgb = self._entry.color(short=True)
            if rgb is None:
                return
            self.rgb = rgb
        self.accepted.emit()


class Picker(QObject):
    """on_pick(rgb) and on_dim(percent) run live; on_close(rgb, percent) once with the final values."""

    def __init__(self, on_pick, on_dim, on_close, parent=None):
        super().__init__(parent)
        self._on_close = on_close
        self._original = DEFAULT_SOLID, MAX_BRIGHTNESS
        qmlRegisterType(Wheel, "LegionKbdRgb", 1, 0, "Wheel")
        self._engine = QQmlApplicationEngine(self)
        self._engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("picker.qml"))))
        if not self._engine.rootObjects():
            raise RuntimeError("could not create the color wheel window")
        self._window = self._engine.rootObjects()[0]
        self._wheel = self._window.findChild(Wheel, "wheel")
        self._wheel.picked.connect(on_pick)
        self._wheel.dimmed.connect(on_dim)
        self._wheel.accepted.connect(lambda: self._finish(self._wheel.rgb, self._wheel.brightness))
        self._wheel.cancelled.connect(lambda: self._finish(*self._original))

    def is_open(self):
        return self._window.isVisible()

    def show_brightness(self, percent):
        self._wheel.show_brightness(percent)

    def open(self, rgb, brightness):
        if self.is_open():
            return
        self._original = tuple(rgb), brightness
        self._wheel.show_color(rgb)
        self._wheel.show_brightness(brightness)
        self._window.setVisible(True)

    def close(self):
        self._window.setVisible(False)

    def _finish(self, rgb, brightness):
        self.close()
        self._on_close(rgb, brightness)
