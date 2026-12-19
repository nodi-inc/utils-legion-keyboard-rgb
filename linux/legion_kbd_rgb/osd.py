"""On-screen display: a click-through layer-shell panel near the bottom of the active monitor."""
import math
import time
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPen
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuick import QQuickPaintedItem

from .model import DEFAULT_CYCLE, MAX_BRIGHTNESS, MAX_CYCLE, MIN_CYCLE, Mode, hex_of, hsv, hue_sat_of

W, HEADER_H, CHIPS_H, HINT_H, PICKER_H, BOTTOM_PAD, PAD, RADIUS = 440, 42, 54, 34, 104, 8, 16, 20
MAX_H = HEADER_H + CHIPS_H + HINT_H + PICKER_H + BOTTOM_PAD
FADE_IN, FADE_OUT, VISIBLE, AFTER_PICK = 0.12, 0.45, 2.0, 3.2
HOTKEY = "Ctrl+Alt+B"
NAMES = ("Off", "Solid", "Aurora")


def white(alpha):
    return QColor(255, 255, 255, alpha)


def font(px, bold=False, mono=False):
    f = QFont("monospace" if mono else "Noto Sans")
    f.setPixelSize(px)
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return f


def text_width(f, text):
    return QFontMetricsF(f).horizontalAdvance(text)


def draw_box(p, rect, radius, brush, border):
    p.setPen(QPen(border, 1) if border else Qt.PenStyle.NoPen)
    p.setBrush(brush)
    p.drawRoundedRect(rect, radius, radius)


def draw_text(p, x, center_y, text, f, color):
    fm = QFontMetricsF(f)
    p.setFont(f)
    p.setPen(color)
    p.drawText(QPointF(x, center_y + (fm.ascent() - fm.descent()) / 2), text)


def draw_dot(p, center, radius, brush, pen=None):
    p.setPen(pen or Qt.PenStyle.NoPen)
    p.setBrush(brush)
    p.drawEllipse(center, radius, radius)


def draw_sun(p, center, color):
    draw_dot(p, center, 2.8, color)
    p.setPen(QPen(color, 1.3))
    for i in range(8):
        ray = QPointF(math.cos(i * math.pi / 4), math.sin(i * math.pi / 4))
        p.drawLine(center + ray * 4.6, center + ray * 6.4)


class PanelPainter:
    """Draws the panel for one state; shared by the live OSD and the render-osd preview."""

    def __init__(self, mode=Mode.OFF, solid=(0, 0, 0), cycle=DEFAULT_CYCLE, adjusting=False,
                 brightness=MAX_BRIGHTNESS):
        self.mode, self.solid, self.cycle = mode, solid, cycle
        self.adjusting, self.brightness = adjusting, brightness

    def draw(self, p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        height = MAX_H - (PICKER_H if self.mode == Mode.OFF else 0)
        panel = QRectF(0.5, 0.5, W - 1, height - 1)
        background = QLinearGradient(panel.topLeft(), panel.bottomLeft())
        background.setColorAt(0, QColor(32, 32, 40, 236))
        background.setColorAt(1, QColor(20, 20, 26, 236))
        draw_box(p, panel, RADIUS, background, white(40))

        draw_text(p, PAD + 2, 22, "KEYBOARD BACKLIGHT", font(12, bold=True), white(150))
        self._brightness(p)
        self._chips(p)
        self._hint(p, HEADER_H + CHIPS_H + 15, "Press", "to switch mode")
        if self.mode == Mode.OFF:
            return

        top = HEADER_H + CHIPS_H + HINT_H
        p.setPen(QPen(white(28), 1))
        p.drawLine(QPointF(PAD + 6, top), QPointF(W - PAD - 6, top))
        bar = QRectF(PAD + 10, top + 18, W - 2 * (PAD + 10), 14)
        if self.mode == Mode.SOLID:
            self._hue_bar(p, bar)
        else:
            self._speed_bar(p, bar)
        if self.adjusting:
            self._hint(p, bar.bottom() + 53, "Release", "to keep this speed")
        else:
            self._hint(p, bar.bottom() + 53, "Hold",
                       "to choose the color" if self.mode == Mode.SOLID else "to adjust the speed")

    def _marker(self, p, x, y, color, ring):
        draw_dot(p, QPointF(x, y + 2), 10, QColor(0, 0, 0, 90))
        draw_dot(p, QPointF(x, y), 10, color, ring)

    @staticmethod
    def _hue_gradient(rect, phase=0.0, alpha=255):
        gradient = QLinearGradient(rect.topLeft(), rect.topRight())
        for i in range(7):
            gradient.setColorAt(i / 6, QColor(*hsv(i * 60 + phase), alpha))
        return gradient

    def _brightness(self, p):
        """Small meter at the right of the header."""
        small, value = font(12), f"{self.brightness}%"
        bar = QRectF(W - PAD - 2 - 34 - 8 - 70, 20, 70, 4)
        draw_sun(p, QPointF(bar.x() - 14, 22), white(150))
        draw_box(p, bar, 2, white(40), None)
        draw_box(p, QRectF(bar.x(), bar.y(), bar.width() * self.brightness / 100, 4), 2, white(190), None)
        draw_text(p, W - PAD - 2 - text_width(small, value), 22, value, small, white(150))

    def _chips(self, p):
        gap, h = 8, CHIPS_H - 8
        w = (W - 2 * PAD - 2 * gap) / 3
        label = font(16, bold=True)
        for mode, name in zip(Mode, NAMES):
            rect = QRectF(PAD + mode * (w + gap), HEADER_H, w, h)
            selected = mode == self.mode
            if selected:
                draw_box(p, rect, 11, white(38), white(60))
            x = rect.x() + (w - (14 + 9 + text_width(label, name))) / 2
            center = QPointF(x + 7, rect.center().y())
            alpha = 255 if selected else 140
            if mode == Mode.OFF:
                draw_dot(p, center, 6, Qt.BrushStyle.NoBrush, QPen(QColor(150, 150, 160, alpha), 2))
            elif mode == Mode.SOLID:
                if selected:
                    draw_dot(p, center, 10, QColor(*self.solid, 70))
                draw_dot(p, center, 7, QColor(*self.solid, alpha))
            else:
                phase = time.monotonic() * 360 / self.cycle % 360
                box = QRectF(center.x() - 7, center.y() - 7, 14, 14)
                draw_dot(p, center, 7, self._hue_gradient(box, phase, alpha))
            draw_text(p, x + 23, center.y(), name, label, white(255 if selected else 120))

    def _hint(self, p, y, before, after):
        """Centered "<before> [hotkey] <after>" with the hotkey drawn as a keycap."""
        small, gap, pad = font(13), 7, 7
        key_w = text_width(small, HOTKEY) + 2 * pad
        x = (W - (text_width(small, before) + text_width(small, after) + key_w + 2 * gap)) / 2
        draw_text(p, x, y, before, small, white(150))
        x += text_width(small, before) + gap
        draw_box(p, QRectF(x, y - 11, key_w, 22), 6, white(30), white(70))
        draw_text(p, x + pad, y, HOTKEY, small, white(230))
        draw_text(p, x + key_w + gap, y, after, small, white(150))

    def _hue_bar(self, p, bar):
        draw_box(p, bar, 7, self._hue_gradient(bar), white(50))
        hue, _ = hue_sat_of(self.solid)
        color = QColor(*self.solid)
        self._marker(p, bar.x() + hue / 360 * bar.width(), bar.center().y(), color, QPen(white(255), 2.5))
        mono, text = font(14, mono=True), hex_of(self.solid)
        x, y = (W - (12 + 7 + text_width(mono, text))) / 2, bar.bottom() + 23
        draw_dot(p, QPointF(x + 6, y), 6, color)
        draw_text(p, x + 19, y, text, mono, white(200))

    def _speed_bar(self, p, bar):
        steps = MAX_CYCLE - MIN_CYCLE
        mid, inset = bar.center().y(), bar.height() / 2
        step_w = (bar.width() - 2 * inset) / steps
        x = bar.x() + inset + (MAX_CYCLE - self.cycle) * step_w  # left = slow, right = fast
        draw_box(p, bar, 7, white(26), white(50))
        draw_box(p, QRectF(bar.x(), bar.y(), x - bar.x() + inset, bar.height()), 7,
                  QColor(205, 208, 216, 150), None)
        for i in range(steps + 1):
            tick = bar.x() + inset + i * step_w
            draw_dot(p, QPointF(tick, mid), 1.5, QColor(20, 20, 26, 90) if tick <= x else white(90))
        self._marker(p, x, mid, QColor(236, 238, 242), QPen(QColor(150, 154, 164), 1.5))
        y, small, mono = bar.bottom() + 23, font(13), font(14, mono=True)
        draw_text(p, bar.x(), y, "Slow", small, white(110))
        draw_text(p, bar.right() - text_width(small, "Fast"), y, "Fast", small, white(110))
        value = f"{self.cycle} s / cycle"
        draw_text(p, (W - text_width(mono, value)) / 2, y, value, mono, white(200))


class Panel(QQuickPaintedItem):
    painter = PanelPainter()

    def paint(self, p):
        self.painter.draw(p)


class Osd(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        qmlRegisterType(Panel, "LegionKbdRgb", 1, 0, "Panel")
        self._engine = QQmlApplicationEngine(self)
        # Not loadData(): it keeps the GIL while the QML thread needs it, and deadlocks.
        self._engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("osd.qml"))))
        if not self._engine.rootObjects():
            raise RuntimeError("could not create the OSD window (is layer-shell-qt installed?)")
        self._window = self._engine.rootObjects()[0]
        self._panel = self._window.findChild(Panel, "panel")
        self._shown_at = self._last_input = 0.0
        self._hold = VISIBLE
        self._frame = QTimer(self, interval=16)
        self._frame.timeout.connect(self._animate)

    def show_mode(self, s):
        self._hold = AFTER_PICK if self._panel.painter.adjusting else VISIBLE
        self._show(PanelPainter(s.mode, s.solid, s.cycle, brightness=s.brightness))

    def show_adjust(self, s):
        self._show(PanelPainter(s.mode, s.solid, s.cycle, True, s.brightness))

    def hide(self):
        self._frame.stop()
        self._window.setVisible(False)

    def _show(self, painter):
        self._panel.painter = painter
        self._last_input = time.monotonic()
        if not self._window.isVisible():
            self._shown_at = self._last_input
            self._panel.setOpacity(0)
            self._window.setVisible(True)
        self._frame.start()
        self._animate()

    def _animate(self):
        now = time.monotonic()
        level = min(1.0, (now - self._shown_at) / FADE_IN)
        idle = now - self._last_input - self._hold
        if not self._panel.painter.adjusting and idle > 0:
            if idle >= FADE_OUT:
                self._frame.stop()
                self._window.setVisible(False)
                return
            level = min(level, 1 - idle / FADE_OUT)
        self._panel.setOpacity(1 - (1 - level) ** 2)
        self._panel.update()
