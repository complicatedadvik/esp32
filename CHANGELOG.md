# Changelog

## 3.2.0
- **3D circuit view** (🔌 Circuit, Ctrl+E): rotate/zoom/pan a 3D board, auto-detect parts and pins from the code, add/edit parts by hand, pin warnings, copyable wiring list, saved per project. Built-in 3D engine, no extra libraries.

## 3.1.0
- Arduino-style **sketch mode**: paste code, press Upload (builds a hidden project, `.ino` with automatic prototypes, Arduino core 3.x).
- **Automatic libraries**: `#include <Adafruit_NeoPixel.h>` etc. are added to the sketch's `lib_deps` automatically; one-click library fix in Problems.
- **Examples** menu (Arduino C++ and MicroPython).
- **Board plug/unplug watcher**: port list updates by itself and the IDE reconnects when the board comes back.
- **Error Doctor** with step-by-step recovery (download mode, wrong port, invalid platformio.ini, old Arduino core, missing venv/esptool...).
- Fixed: window freezing on heavy output or a boot-looping board; Upload hang; esptool file paths being rewritten; Select all on Linux.
- `python espgateway.py --selftest` verifies the file itself (embedded firmware checksum etc.); runs on every push via GitHub Actions. The firmware is verified before every flash.

## 3.0.0
- Multi-chip (ESP32, S2, S3, C2, C3, C6, H2, ESP8266), Linux/macOS/Windows, Problems panel, fast flashing with automatic slower retry.
