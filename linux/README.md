# LegionKbdRgb for Linux

Keyboard backlight control for Lenovo Legion laptops on **CachyOS / Arch Linux with Hyprland**: one hotkey, an on-screen display, a color wheel and a tray icon. No kernel module and no Lenovo software.

<p align="center"><img src="../docs/linux/wheel-typed.png" alt="Color wheel with the code FF8800 typed in" width="300"></p>

This is a separate implementation of [LegionKbdRgb](../README.md) with the same look and behavior, plus a color wheel, brightness control and a command line. It shares no code with the Windows application.

**Contents:** [How to use](#how-to-use) · [Compatibility](#compatibility) · [Installation](#installation) · [Command line](#command-line) · [Troubleshooting](#troubleshooting) · [How it works](#how-it-works) · [Development](#development)

## How to use

Everything is done with **Ctrl+Alt+B**. Each press shows a panel near the bottom of the active monitor. It is click-through, never takes focus, and fades out after 2 seconds.

### Tap to switch modes

A short press cycles **Off → Solid → Aurora → Off**.

| Off | Solid | Aurora |
|:---:|:---:|:---:|
| <img src="../docs/linux/off.png" alt="Panel in Off mode" width="280"> | <img src="../docs/linux/solid.png" alt="Panel in Solid mode" width="280"> | <img src="../docs/linux/aurora.png" alt="Panel in Aurora mode" width="280"> |
| Backlight off | One fixed color. The default is the Legion purple `#5805FF`. | The whole keyboard flows through the color wheel. |

### Hold in Solid: choose a color

Hold the hotkey for about 0.4 s in Solid mode and a color wheel opens. It stays open when you let go, and the keyboard follows your choice live.

| Pick with the mouse | Type a code | The color applies when complete |
|:---:|:---:|:---:|
| <img src="../docs/linux/wheel.png" alt="Color wheel" width="240"> | <img src="../docs/linux/wheel-typing.png" alt="Color wheel with a half-typed code" width="240"> | <img src="../docs/linux/wheel-typed.png" alt="Color wheel with a complete code" width="240"> |

| Action | Result |
|---|---|
| Click or drag on the wheel | Pick a color. Vivid colors are at the edge, white is in the center. |
| Type six hex digits, e.g. `FF8800` | Set that exact color. There is no field to click, and the `#` is optional. |
| Type three digits and Enter, e.g. `F80` | Short form of `FF8800` |
| Backspace | Edit the current code |
| Ctrl+V | Paste a code |
| Enter, or click outside the panel | Keep the color |
| Esc | Cancel and restore the previous color and brightness |


### Hold in Aurora: choose the speed

<p align="center"><img src="../docs/linux/aurora-adjust.png" alt="Adjusting the Aurora speed" width="430"></p>

The speed steps from 20 s to 2 s per color cycle while you hold, then wraps back to the slowest. Release to keep it.

### Brightness

| In the panel | In the color wheel |
|:---:|:---:|
| <img src="../docs/linux/dimmed.png" alt="Panel showing 40% brightness" width="400"> | <img src="../docs/linux/wheel-brightness.png" alt="Color wheel with the brightness slider at 40%" width="240"> |

Brightness goes from 10 % to 100 % and applies to both Solid and Aurora. Change it with any of these:

- **Ctrl+Alt+Up / Ctrl+Alt+Down**, once [bound in Hyprland](#3-bind-the-hotkeys-in-hyprland);
- the slider in the color wheel, the mouse wheel over it, or the Up / Down keys while it is open;
- *Brighter* and *Dimmer* in the tray menu;
- `legion-kbd-rgb brightness 60`, `+10` or `-10`.

### Tray icon

<p align="center"><img src="../docs/linux/tray-menu.png" alt="Tray menu" width="202"></p>

Left-click selects the next mode. The menu selects a mode, changes the brightness, opens the color wheel or restores the default color. Its look depends on your desktop.

The mode, color, speed and brightness are saved on every change and restored at login.

## Compatibility

| Status | Hardware |
|---|---|
| ✅ Verified | Lenovo **Legion 5 15AHP11** (83Q7), keyboard controller **ITE `048D:C615`**, single-zone RGB |
| ❔ Untested | Other ITE keyboards with a HID LampArray interface. They need changes to the udev rule, and possibly to the firmware helper. |
| ❌ Not supported | Older 4-zone Legion keyboards. Use [L5P-Keyboard-RGB](https://github.com/4JX/L5P-Keyboard-RGB) or [LegionAura](https://github.com/Nivedck/LegionAura). |

Check yours with `lsusb -d 048d:`.

| Desktop | Panel and wheel | Tap | Hold |
|---|:---:|:---:|:---:|
| Hyprland (tested with 0.57) | ✅ | ✅ | ✅ |
| KDE Plasma, Sway (untested) | Should work (layer-shell) | Bind `legion-kbd-rgb next` | ❌ Use the tray or `legion-kbd-rgb pick` |
| GNOME (untested) | ❌ No layer-shell | Bind `legion-kbd-rgb next` | ❌ Use the command line |

## Installation

### 1. Build and install the package

```sh
git clone https://github.com/nodi-inc/utils-legion-keyboard-rgb.git
cd utils-legion-keyboard-rgb/linux
makepkg -si
```

### 2. Enable it

```sh
sudo udevadm control --reload
sudo udevadm trigger --subsystem-match=hidraw --action=add
sudo systemctl daemon-reload
sudo systemctl enable --now legion-kbd-rgb-firmware.socket
systemctl --user enable --now legion-kbd-rgb
```

### 3. Bind the hotkeys in Hyprland

Lua configuration:

```lua
hl.bind("CTRL + ALT + B", hl.dsp.global("legion-kbd-rgb:toggle"), { locked = true })
hl.bind("CTRL + ALT + Up", hl.dsp.exec_cmd("legion-kbd-rgb brightness +10"), { locked = true, repeating = true })
hl.bind("CTRL + ALT + Down", hl.dsp.exec_cmd("legion-kbd-rgb brightness -10"), { locked = true, repeating = true })
```

Classic `hyprland.conf`:

```ini
bindl = CTRL ALT, B, global, legion-kbd-rgb:toggle
bindel = CTRL ALT, Up, exec, legion-kbd-rgb brightness +10
bindel = CTRL ALT, Down, exec, legion-kbd-rgb brightness -10
```

### Update

```sh
git pull
makepkg -sif
sudo systemctl daemon-reload
systemctl --user daemon-reload
systemctl --user restart legion-kbd-rgb
```

### Uninstall

```sh
systemctl --user disable --now legion-kbd-rgb
sudo systemctl disable --now legion-kbd-rgb-firmware.socket
sudo pacman -R legion-kbd-rgb
```

Stopping the service hands the keyboard back to its firmware. Remove the hotkeys from your Hyprland configuration too.

## Command line

```text
legion-kbd-rgb next              switch to the next mode
legion-kbd-rgb off               backlight off
legion-kbd-rgb solid [#RRGGBB]   solid color, optionally setting it
legion-kbd-rgb pick              open the color wheel
legion-kbd-rgb aurora [SECONDS]  color cycle, optionally setting its length (2-20)
legion-kbd-rgb brightness [N]    print the brightness, or set it: 60, +10 or -10
legion-kbd-rgb status            print the current mode
legion-kbd-rgb quit              stop the daemon
```

Quote colors in the shell: `legion-kbd-rgb solid '#FF8800'`.

## Troubleshooting

- **The panel appears but the keyboard keeps its own colors.** The firmware has not been switched to app colors. Check that `systemctl is-active legion-kbd-rgb-firmware.socket` prints `active`, then change the mode once.
- **Fn+Space brought back a factory effect.** Change the mode with Ctrl+Alt+B to take the keyboard back.
- **The hotkey does nothing.** `hyprctl globalshortcuts` should list `legion-kbd-rgb:toggle`. If it does not, check `systemctl --user status legion-kbd-rgb`.
- **The keyboard shows a factory effect before login.** This is expected: the service starts with your graphical session.
- **Logs:**
  ```sh
  journalctl --user -b -u legion-kbd-rgb
  journalctl -b -u 'legion-kbd-rgb-firmware*'
  ```

## How it works

```mermaid
flowchart LR
    H[Hyprland hotkey] --> D
    C[Command line] --> D
    T[Tray and color wheel] --> D
    D[legion-kbd-rgb daemon<br>runs as your user] -- colors --> L[USB interface 01<br>HID LampArray]
    D -- "app / firmware" --> S[Firmware helper<br>root, sandboxed]
    S -- "operation 0xAA" --> V[USB interface 00<br>Lenovo Spectrum + keyboard]
```

- **Colors** go to a standard HID LampArray collection (usage page `0x59`) through `hidraw`: report 6 turns autonomous mode off and report 5 sets the color. Aurora sends about 30 updates per second. Static modes are re-applied every 5 seconds. Brightness is applied by scaling the color, because this controller has a single intensity level.
- **The firmware switch.** The 15AHP11 firmware accepts those reports without error but keeps showing its own profile until it receives Lenovo Spectrum operation `0xAA`: `07 AA C0 03 00`, in a report of exactly 960 bytes. Value `01` gives control back. This was [first reported for the Legion Pro 7 16IAX10H](https://github.com/LenovoLegionToolkit-Team/LenovoLegionToolkit/issues/555). The daemon sends it at startup, after resume, on reconnection and on mode changes.
- **Permissions.** That switch goes to an interface that is also a keyboard, so it stays closed to normal users. A socket-activated root helper can send only those two fixed reports, and only to `048D:C615`. Any local program can ask it to switch between the two modes, and nothing else. The udev rule opens just the lighting interface, to the user at the seat.
- **The hotkey** uses Hyprland's global shortcuts protocol, because plain `release` binds do not fire when Ctrl or Alt is let go before B.

> [!WARNING]
> **Do not experiment with report sizes.** During development, a LampArray report padded beyond its declared length put the controller into *ITE Upgrade Mode* (`048d:89db`), with no lighting control. A full power-off brought it back: charger unplugged, power button held for 30 seconds. The released code only sends reports of the declared size.

## Files

| Item | Location |
|---|---|
| Saved settings | `~/.local/state/legion-kbd-rgb/state.json` |
| Program | `/usr/lib/legion-kbd-rgb/` |
| User service | `legion-kbd-rgb.service` |
| Firmware helper | `legion-kbd-rgb-firmware.socket` |
| Device access | `/usr/lib/udev/rules.d/70-legion-kbd-rgb.rules` |

## Development

The daemon is Python with PySide6 and layer-shell-qt. From `linux/`:

```sh
python -m unittest discover -s tests -t .     # tests, no hardware needed
./legion-kbd-rgb daemon                       # run from the checkout
./legion-kbd-rgb render-osd PREFIX            # regenerate the images in this README
```

| Path in `legion_kbd_rgb/` | Purpose |
|---|---|
| `app.py` | Daemon: socket commands, tray icon, wiring |
| `model.py` | Modes, saved settings, tap/hold logic |
| `osd.py`, `osd.qml` | On-screen panel |
| `picker.py`, `picker.qml` | Color wheel and code entry |
| `lamp.py`, `worker.py` | LampArray output and its thread |
| `firmware_mode.py` | Privileged firmware helper |
| `hyprland.py` | Global shortcuts client |

The images above are drawn by the application's own code, without a desktop behind them.

## Credits

The `0xAA` operation comes from [LenovoLegionToolkit issue #555](https://github.com/LenovoLegionToolkit-Team/LenovoLegionToolkit/issues/555).
