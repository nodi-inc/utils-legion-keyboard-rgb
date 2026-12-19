"""Command line. Commands only touch the socket, so they do not load Qt."""
import os
import socket
import sys

USAGE = """\
usage: legion-kbd-rgb COMMAND

  daemon            run the backlight service (normally started by systemd)
  next              switch to the next mode
  off               backlight off
  solid [#RRGGBB]   solid color, optionally setting it
  pick              open the color wheel
  aurora [SECONDS]  color cycle, optionally setting its length (2-20)
  brightness [N]    print the brightness, or set it: 60, +10 or -10 (10-100 %)
  status            print the current mode
  quit              stop the daemon
"""
COMMANDS = {"next": 0, "off": 0, "solid": 1, "pick": 0, "aurora": 1, "brightness": 1, "status": 0, "quit": 0}


def socket_path():
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        sys.exit("legion-kbd-rgb: XDG_RUNTIME_DIR is not set")
    return os.path.join(runtime, "legion-kbd-rgb.sock")


def send(line):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(2)
        s.connect(socket_path())
        s.sendall(line.encode() + b"\n")
        with s.makefile() as reply:
            return reply.readline().strip()


def main():
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print(USAGE, end="")
        return 0
    if args == ["daemon"]:
        try:
            send("status")
        except (FileNotFoundError, ConnectionRefusedError):
            pass
        else:
            print("legion-kbd-rgb: already running", file=sys.stderr)
            return 0
        import logging
        logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
        from .app import run
        return run(socket_path())
    if len(args) == 2 and args[0] == "render-osd":
        from .app import render_previews
        render_previews(args[1])
        return 0
    if not args or args[0] not in COMMANDS or len(args) - 1 > COMMANDS[args[0]]:
        print(USAGE, end="", file=sys.stderr)
        return 2
    try:
        reply = send(" ".join(args))
    except OSError as e:
        print(f"legion-kbd-rgb: daemon not reachable ({e})", file=sys.stderr)
        return 1
    if reply.startswith("error"):
        print(f"legion-kbd-rgb: {reply}", file=sys.stderr)
        return 1
    if reply != "ok":
        print(reply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
