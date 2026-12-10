# espgateway

**By Advik Kenjale** · © 2026 Advik Kenjale. Free for **non-commercial** use, sharing and modification, with credit; commercial use needs written permission (see [LICENSE](LICENSE)).

A single-file desktop IDE (Python + Tkinter) for ESP32 boards. Edit, build, upload, monitor and debug from one window.

## Supported
- **Chips:** ESP32, ESP32-S2, **ESP32-S3** (N16R8 tuned), ESP32-C2, C3, C6, H2, ESP8266
- **OS:** Windows 10/11, Linux (X11/Wayland), macOS
- **Languages:** MicroPython (run code on the board instantly) and C++/Arduino via PlatformIO

## Features
- Editor: tabs, syntax colours, line numbers, find/replace, find in files, auto-indent, auto-pairs, zoom, dark/light theme
- **MicroPython:** F5 runs the file in the board's RAM, file manager, batched fast upload, sync a folder, deploy `main.py`
- **PlatformIO:** Build / Upload / Monitor with progress bar, click an error to jump to the line, GitHub clone, ZIP-friendly project detection
- **Chip box:** pick your chip; *Adapt project* writes a correct `[env:...]` for it. The chip is also auto-detected from `platformio.ini`
- **Fast flashing:** starts at a high baud rate and automatically retries slower if the cable can't keep up
- **Error Doctor + Problems panel:** explains common errors in plain words (missing library, wrong boot mode, brown-out, PSRAM mismatch, crash…), decodes crash backtraces
- One-click MicroPython installer for ESP32-S3 (built in). For other chips the app opens the official download page and pre-fills the right flash offset
- Auto-selects the likely board port (CH340/CH343/CP210x/native USB); notices plug/unplug and **reconnects by itself** when the board comes back
- **Arduino-style sketches:** paste code and press Upload - no project folder needed. Libraries for your `#include`s are added automatically
- **Examples** menu: Wi-Fi scanner, access point + web page, I2C scanner, chip/PSRAM info... in Arduino C++ and MicroPython
- **Circuit editor** (🔌 Circuit button, Ctrl+E): a flat 2D view of your board. Drag parts around, drag from a board pin onto a part to wire it, or let it read your sketch (`pinMode`, `Wire.begin`, NeoPixel, DHT, Servo, `Pin(...)`...) and draw the parts and wires for you. Warns about bad pin choices (reserved flash/PSRAM pins, strapping pins, input-only pins, double use) and copies a wiring list. Exact pin layouts for the ESP32-S3-DevKitC-1 and ESP32 DevKit V1; other chips use an approximate generic board
- **Self-check:** `python espgateway.py --selftest` verifies the file (embedded firmware checksum, error rules, upload logic). The firmware is verified before every flash

## Install
```bash
pip install -r requirements.txt
python espgateway.py
```
**Linux extra steps**
```bash
sudo apt install python3-tk                 # Debian/Ubuntu (Fedora: python3-tkinter, Arch: tk)
sudo usermod -aG dialout $USER              # Arch/Manjaro: group "uucp"; then log out and in
```
If the port is not found: hold **BOOT**, tap **RESET**, release **BOOT**.

## Quick start (Arduino users)
1. Choose port and **Chip**, press **Connect**. 2. *File → New sketch* (or *File → Examples*), paste your code. 3. Press **Upload**. The first build downloads the toolchain once.

## Quick start (details)
1. Choose port and **Chip**, press **Connect**.
2. MicroPython: open a `.py` file, press **F5**. C++: *File → Open project folder* (with `platformio.ini`), press **F5** (build + upload + monitor).
3. Something fails? Open the **Problems** tab → *Explain / Fix*.

## Shortcuts
F5 run · Shift+F5 stop · F6 deploy main.py · F7 build · F8 upload · F9 build+upload+monitor · F10 sync folder · Ctrl+S save · Ctrl+F / H find / replace · Ctrl+Shift+F find in files · Ctrl+G go to line · Ctrl+/ comment

## Status
Tested with automated checks and a headless GUI smoke test on Linux (Python 3.12). Not yet verified on real hardware for every chip; please report results to the author.

## Credit & licence
Author and owner: **Advik Kenjale**.
- ✅ Free for non-commercial use. You may share it and modify it.
- ✅ Keep the credit and mark modified copies as modified.
- ❌ No commercial use or selling without written permission.
- ❌ Don't remove the credit or claim it as your own original work.

Full terms in `LICENSE`. MicroPython and other third-party parts keep their own licences (`THIRD_PARTY_NOTICES.md`).

## Developing (source tree)
The release is the single file `espgateway.py`. It is generated from `src/` (16 ordered fragments + the firmware in `src/firmware/`) by `tools/build.py`:
```bash
python tools/build.py      # regenerate espgateway.py
python tools/check.py      # build check + pyflakes + all tests (uses xvfb-run on Linux without a display)
```
See `docs/ARCHITECTURE.md` and `docs/TESTING.md`. Never edit the firmware blob inside `espgateway.py`; edit `src/` and rebuild.
