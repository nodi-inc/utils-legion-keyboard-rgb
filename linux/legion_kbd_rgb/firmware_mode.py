"""Privileged helper: choose whether the firmware shows LampArray colors or its own profile.

On the Legion 5 15AHP11 the firmware accepts LampArray colors but ignores them until it gets
Lenovo "Spectrum" operation 0xAA with value 0; value 1 restores its own profile. That report goes
to USB interface 00, which is also a keyboard interface, so users get no access to it. Instead
systemd starts this script as root for each connection to legion-kbd-rgb-firmware.socket, and it
can only send these two fixed reports.

Standalone on purpose: it runs as root with `python3 -I` and imports nothing from the package.
"""
import fcntl
import os
import sys
from pathlib import Path

HID_ID = "HID_ID=0003:0000048D:0000C615"
# Usage page 0xFF89, usage 0x07, feature report 7 with 0x03BF data bytes.
COLLECTION = bytes.fromhex("0689ff0907a10185070901150026ff00750896bf03b100c0")
# Exactly what the descriptor declares. An over-long report (to the LampArray interface) has put
# this controller into its firmware upgrade mode, so never send any other size.
REPORT_LEN = 960
MODES = {"app": 0, "firmware": 1}


def find_device(sysfs=Path("/sys/class/hidraw")):
    for node in sorted(sysfs.glob("hidraw*")):
        try:
            uevent = (node / "device/uevent").read_text()
            descriptor = (node / "device/report_descriptor").read_bytes()
        except OSError:
            continue
        if HID_ID in uevent.splitlines() and COLLECTION in descriptor:
            return f"/dev/{node.name}"
    raise FileNotFoundError("no supported keyboard controller")


def report(mode):
    return bytes([0x07, 0xAA, 0xC0, 0x03, MODES[mode]]).ljust(REPORT_LEN, b"\0")


def send(mode):
    data = report(mode)
    fd = os.open(find_device(), os.O_RDWR | os.O_CLOEXEC)
    try:
        fcntl.ioctl(fd, (3 << 30) | (len(data) << 16) | (ord("H") << 8) | 0x06, data)  # HIDIOCSFEATURE
    finally:
        os.close(fd)


def main():
    mode = sys.stdin.readline(32).strip()
    if mode not in MODES:
        print("error: expected app or firmware", flush=True)
        return
    try:
        send(mode)
        print("ok", flush=True)
    except OSError as e:
        print(f"error: {e}", flush=True)


if __name__ == "__main__":
    main()
