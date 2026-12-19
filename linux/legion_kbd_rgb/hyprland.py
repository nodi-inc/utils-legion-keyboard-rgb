"""Press/release events for the hotkey through Hyprland's hyprland_global_shortcuts_v1 protocol.

Plain `release` binds are not enough: Hyprland skips them when Ctrl or Alt is let go before B.
Global shortcuts always get their release. This is a minimal Wayland client on its own connection.
"""
import os
import socket
import struct

APP_ID, SHORTCUT_ID = "legion-kbd-rgb", "toggle"
MANAGER = "hyprland_global_shortcuts_manager_v1"
DISPLAY, REGISTRY, SYNC, MANAGER_OBJ, SHORTCUT = 1, 2, 3, 4, 5  # object IDs


def _uint(*values):
    return struct.pack(f"={len(values)}I", *values)


def _string(text):
    data = text.encode() + b"\0"
    return _uint(len(data)) + data + b"\0" * (-len(data) % 4)


class GlobalShortcut:
    """Raises OSError if the compositor is unreachable or has no such protocol."""

    def __init__(self, on_press, on_release):
        self._callbacks = {0: on_press, 1: on_release}
        self._buffer = b""
        path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), os.environ.get("WAYLAND_DISPLAY", "wayland-0"))
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self._socket.settimeout(2)
            self._socket.connect(path)
            self._register()
            self._socket.setblocking(False)
        except BaseException:
            self._socket.close()
            raise

    def fileno(self):
        return self._socket.fileno()

    def close(self):
        self._socket.close()

    def _send(self, obj, opcode, body=b""):
        self._socket.sendall(_uint(obj, (8 + len(body)) << 16 | opcode) + body)

    def _receive(self):
        data = self._socket.recv(65536)
        if not data:
            raise ConnectionError("compositor closed the connection")
        self._buffer += data
        while len(self._buffer) >= 8:
            obj, word = struct.unpack("=II", self._buffer[:8])
            size = word >> 16
            if len(self._buffer) < size:
                break
            body, self._buffer = self._buffer[8:size], self._buffer[size:]
            if obj == DISPLAY and word & 0xFFFF == 0:  # wl_display.error: object, code, message
                length, = struct.unpack("=I", body[8:12])
                raise ConnectionError(body[12:11 + length].decode(errors="replace"))
            yield obj, word & 0xFFFF, body

    def _register(self):
        self._send(DISPLAY, 1, _uint(REGISTRY))
        self._send(DISPLAY, 0, _uint(SYNC))
        name = None
        synced = False
        while not synced:
            for obj, opcode, body in self._receive():
                if obj == REGISTRY and opcode == 0:  # global: name, interface, version
                    length, = struct.unpack("=I", body[4:8])
                    if body[8:7 + length].decode() == MANAGER:
                        name, = struct.unpack("=I", body[:4])
                synced |= obj == SYNC
        if name is None:
            raise OSError(f"the compositor does not offer {MANAGER}")
        self._send(REGISTRY, 0, _uint(name) + _string(MANAGER) + _uint(1, MANAGER_OBJ))
        self._send(MANAGER_OBJ, 0, _uint(SHORTCUT) + _string(SHORTCUT_ID) + _string(APP_ID)
                   + _string("Keyboard backlight: tap for next mode, hold to adjust") + _string("Ctrl+Alt+B"))

    def dispatch(self):
        """Call when the socket is readable."""
        try:
            for obj, opcode, _ in self._receive():
                if obj == SHORTCUT and opcode in self._callbacks:
                    self._callbacks[opcode]()
        except BlockingIOError:
            pass
