# Architecture (Phase 0)

**Release artefact:** one file, `espgateway.py` (Tkinter + pyserial + esptool; PlatformIO is installed by the app into a private venv).
**Source of truth:** `src/`. The single file is generated, never hand-edited.

```
src/espgateway/            16 ordered fragments, concatenated by tools/build.py (plain text concatenation, one namespace)
  00_header 01_credit 02_infra 03_chips_esptool 04_pio_ini 05_project 06_micropython_code
  07_board 08_editor 09_app 10_firmware(comment only) 11_libs_examples_selftest
  12_circuit_model 13_circuit_view 14_error_doctor 15_main
src/firmware/              esp32s3_micropython.b64 (zlib+base64 payload) + .sha256 (of the decompressed image)
tools/build.py             build / --check; verifies firmware hash, FW_SHA256 constant, size floor, credit markers, compiles
tools/check.py             build check + pyflakes + unittest (xvfb-run automatically on Linux)
tests/                     unittest suite, helpers, goldens per Tk version
```

Why concatenated fragments and not packages: the release must stay one file, and the app's globals (`BOARDS`, `LIB_MAP`, ...) are shared freely. Fragments keep that exact semantics, so Phase 0 is provably behaviour-neutral: the build output is **byte-identical** to the 3.3.1 file (sha256 `ffb07bb6...e7ee`).

## Rules for the build
1. Fragment order is the file-name order. Add new fragments with a number prefix.
2. The firmware is injected after `10_firmware.py`. `FW_SHA256` (in `11_...`) must equal `src/firmware/*.sha256` or the build fails.
3. The build refuses to write a file smaller than 1.5 MB or without exactly one `FW_B64` block, or without the credit markers.
4. Never run a whole-file regex over `espgateway.py`; edit a fragment, rebuild, run `tools/check.py`.

## Planned for later phases
Phase 1 adds `tokens/theme` and `widgets` fragments; Phase 2 replaces `12_`/`13_` with `model`, `boards_data`, `parts_data`, `draw`, `view_*`, `drc`, `codesync`, `export`; board and part libraries become data tables with `verified` flags and sources.
