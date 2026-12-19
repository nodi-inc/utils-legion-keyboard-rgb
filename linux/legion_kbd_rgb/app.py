"""The daemon: socket commands, tray icon, OSD and lighting worker."""
import logging
import os
import signal
import socket
import sys
from pathlib import Path

from PySide6.QtCore import SLOT, QObject, QSocketNotifier, QTimer, Slot
from PySide6.QtDBus import QDBusConnection, QDBusServiceWatcher
from PySide6.QtGui import QAction, QIcon
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import __version__
from .hyprland import GlobalShortcut
from .model import (DEFAULT_SOLID, Controller, Mode, Settings, clamp_cycle, default_state_file,
                    hex_of, parse_hex)
from .osd import Osd
from .picker import Picker
from .worker import LightingWorker

log = logging.getLogger(__name__)

TRAY_SERVICE = "org.kde.StatusNotifierWatcher"
LABELS = {Mode.OFF: "Off", Mode.SOLID: "Solid color", Mode.AURORA: "Aurora"}


class Daemon(QObject):
    def __init__(self, socket_path):
        super().__init__()
        self.worker = LightingWorker()
        self.osd = Osd(self)
        self.tray = None
        self._ticker = QTimer(self, interval=30)
        state_file = default_state_file()
        self.controller = Controller(Settings.load(state_file), self, state_file)
        self.picker = Picker(self.controller.preview_solid, self.controller.preview_brightness,
                             self._on_picked, self)
        self._ticker.timeout.connect(self.controller.tick)

        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(socket_path)  # __main__ checked that nobody is listening
        if not self.server.listen(socket_path):
            raise RuntimeError(f"cannot listen on {socket_path}: {self.server.errorString()}")
        self.server.newConnection.connect(self._on_connection)

        self._menu = self._build_menu()
        self._watch_tray()
        self._register_hotkey()
        QDBusConnection.systemBus().connect(
            "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager",
            "PrepareForSleep", self, SLOT("on_prepare_for_sleep(bool)"))

        self.worker.start()
        self.controller.apply(show=False)
        log.info("Started %s (mode %s)", __version__, LABELS[self.controller.settings.mode])

    # ---- Controller view ----
    def render(self, s):
        self.worker.set(s.mode, s.solid, s.cycle, s.brightness)
        for mode, action in self._mode_actions.items():
            action.setChecked(mode == s.mode)
        if self.tray:
            self.tray.setToolTip(f"LegionKbdRgb - {LABELS[s.mode]}")

    def show_mode(self, s):
        self.picker.close()
        self.osd.show_mode(s)

    def show_adjust(self, s):
        self.osd.show_adjust(s)

    def show_brightness(self, s):
        if self.picker.is_open():
            self.picker.show_brightness(s.brightness)
        else:
            self.osd.show_mode(s)

    def open_picker(self, s):
        self.osd.hide()
        self.picker.open(s.solid, s.brightness)

    def _on_picked(self, rgb, brightness):
        self.controller.preview_brightness(brightness)
        self.controller.set_solid(rgb)

    def set_ticking(self, on):
        self._ticker.start() if on else self._ticker.stop()

    # ---- hotkey ----
    def _register_hotkey(self):
        try:
            self._hotkey = GlobalShortcut(self.controller.press, self.controller.release)
        except OSError as e:
            log.warning("No hold-to-adjust hotkey (%s); bind a key to `legion-kbd-rgb next` instead", e)
            return
        self._hotkey_notifier = QSocketNotifier(self._hotkey.fileno(), QSocketNotifier.Type.Read, self)
        self._hotkey_notifier.activated.connect(self._on_hotkey)

    def _on_hotkey(self, *_):
        try:
            self._hotkey.dispatch()
        except OSError as e:
            log.warning("Hotkey connection lost: %s", e)
            self._hotkey_notifier.setEnabled(False)
            self._hotkey.close()

    # ---- tray ----
    def _build_menu(self):
        menu = QMenu()
        menu.addAction("Next mode", self.controller.next)
        menu.addSeparator()
        self._mode_actions = {}
        for mode, label in LABELS.items():
            action = QAction(label, menu, checkable=True)
            action.triggered.connect(lambda _=False, m=mode: self.controller.apply(m))
            menu.addAction(action)
            self._mode_actions[mode] = action
        menu.addSeparator()
        menu.addAction("Brighter", lambda: self.controller.step_brightness(1))
        menu.addAction("Dimmer", lambda: self.controller.step_brightness(-1))
        menu.addSeparator()
        menu.addAction("Choose color...", self._pick)
        menu.addAction("Reset solid color to default", lambda: self.controller.set_solid(DEFAULT_SOLID))
        menu.addAction("Exit", QApplication.quit)
        return menu

    def _watch_tray(self):
        # At login this can start before the desktop shell, and shells get restarted: (re)create
        # the icon whenever a tray host appears.
        bus = QDBusConnection.sessionBus()
        self._tray_watcher = QDBusServiceWatcher(
            TRAY_SERVICE, bus, QDBusServiceWatcher.WatchModeFlag.WatchForRegistration, self)
        self._tray_watcher.serviceRegistered.connect(lambda _: self._create_tray())
        if bus.interface().isServiceRegistered(TRAY_SERVICE).value():
            self._create_tray()

    def _create_tray(self):
        if self.tray:
            self.tray.hide()
            self.tray.deleteLater()
        icon = QIcon(str(Path(__file__).with_name("icon.png")))
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setContextMenu(self._menu)
        self.tray.setToolTip(f"LegionKbdRgb - {LABELS[self.controller.settings.mode]}")
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.controller.next()

    # ---- commands ----
    def _on_connection(self):
        while conn := self.server.nextPendingConnection():
            conn.disconnected.connect(conn.deleteLater)
            conn.readyRead.connect(lambda c=conn: self._on_ready(c))
            if conn.canReadLine():
                self._on_ready(conn)

    def _on_ready(self, conn):
        if not conn.canReadLine():
            return
        words = bytes(conn.readLine().data()).decode(errors="replace").split()
        try:
            reply = self._command(*words) or "ok"
        except (ValueError, TypeError) as e:
            reply = f"error: {e}"
        conn.write(reply.encode() + b"\n")
        conn.disconnectFromServer()

    def _pick(self):
        self.controller.preview_solid(self.controller.settings.solid)
        self.open_picker(self.controller.settings)

    def _command(self, name, arg=None):
        c = self.controller
        if name == "next":
            c.next()
        elif name == "off":
            c.apply(Mode.OFF)
        elif name == "solid":
            c.set_solid(parse_hex(arg) if arg else c.settings.solid)
        elif name == "pick":
            self._pick()
        elif name == "aurora":
            if arg:
                c.settings.cycle = clamp_cycle(arg)
            c.apply(Mode.AURORA)
        elif name == "brightness":
            if arg is None:
                return f"{c.settings.brightness}%"
            relative = c.settings.brightness if arg[0] in "+-" else 0
            c.set_brightness(relative + int(arg.removesuffix("%")))
        elif name == "status":
            s = c.settings
            return f"{s.mode.name.lower()} color={hex_of(s.solid)} cycle={s.cycle}s brightness={s.brightness}%"
        elif name == "quit":
            QTimer.singleShot(0, QApplication.quit)
        else:
            raise ValueError(f"unknown command {name}")

    @Slot(bool)
    def on_prepare_for_sleep(self, sleeping):
        if not sleeping:
            log.info("Resumed from sleep")
            self.worker.kick()


def _quit_on_signals(app):
    """Let SIGTERM/SIGINT wake the Qt loop, so the keyboard is always handed back."""
    reader, writer = socket.socketpair()
    reader.setblocking(False)
    writer.setblocking(False)
    signal.set_wakeup_fd(writer.fileno())
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: None)
    notifier = QSocketNotifier(reader.fileno(), QSocketNotifier.Type.Read, app)
    notifier.activated.connect(lambda *_: app.quit())
    return reader, writer, notifier


def run(socket_path):
    # A small 2D panel does not justify waking the GPU (the discrete one, on hybrid laptops).
    os.environ.setdefault("QT_QUICK_BACKEND", "software")
    app = QApplication(sys.argv[:1])
    app.setApplicationName("legion-kbd-rgb")
    app.setQuitOnLastWindowClosed(False)
    keep = _quit_on_signals(app)  # noqa: F841 - keeps the sockets alive
    daemon = Daemon(socket_path)
    code = app.exec()
    log.info("Exiting")
    daemon.server.close()
    daemon.worker.stop()
    return code


def render_previews(prefix):
    """Development aid: write the UI to PNG files (the README images) without showing a window."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["QT_QPA_PLATFORMTHEME"] = ""
    from types import SimpleNamespace
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from .osd import MAX_H, PICKER_H, W, PanelPainter
    from .picker import SIZE, draw_wheel_panel
    app = QApplication(sys.argv[:1])
    orange, osd = (0xFF, 0x88, 0x00), (W, MAX_H)
    previews = {
        "off": ((W, MAX_H - PICKER_H), PanelPainter(Mode.OFF, DEFAULT_SOLID).draw),
        "solid": (osd, PanelPainter(Mode.SOLID, DEFAULT_SOLID).draw),
        "aurora": (osd, PanelPainter(Mode.AURORA, DEFAULT_SOLID).draw),
        "aurora-adjust": (osd, PanelPainter(Mode.AURORA, DEFAULT_SOLID, 5, adjusting=True).draw),
        "wheel": (SIZE, lambda p: draw_wheel_panel(p, DEFAULT_SOLID)),
        "dimmed": (osd, PanelPainter(Mode.SOLID, orange, brightness=40).draw),
        "wheel-brightness": (SIZE, lambda p: draw_wheel_panel(p, orange, brightness=40)),
        "wheel-typing": (SIZE, lambda p: draw_wheel_panel(p, DEFAULT_SOLID, "FF8")),
        "wheel-typed": (SIZE, lambda p: draw_wheel_panel(p, orange, "FF8800")),
    }
    for name, ((w, h), draw) in previews.items():
        image = QImage(w * 2, h * 2, QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(2)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        draw(painter)
        painter.end()
        image.save(f"{prefix}-{name}.png")

    app.setStyle("Fusion")
    nothing = lambda *_: None  # noqa: E731
    stub = SimpleNamespace(_pick=nothing, controller=SimpleNamespace(
        next=nothing, apply=nothing, set_solid=nothing))
    menu = Daemon._build_menu(stub)
    stub._mode_actions[Mode.SOLID].setChecked(True)
    menu.ensurePolished()
    menu.resize(menu.sizeHint())
    image = QImage(menu.size() * 2, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(2)
    image.fill(Qt.GlobalColor.transparent)
    menu.render(image)
    image.save(f"{prefix}-tray-menu.png")
