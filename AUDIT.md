# espgateway 3.3.1 - audit

Scope: read of all ~4,700 lines of code (the other ~14,200 lines of the 18,895-line file are the base64 firmware blob), `--selftest`, pyflakes, and measurements under Xvfb (Python 3.12.3 / Tk 8.6 and Python 3.14.6 / Tk 9.0). Every item says how it was found. **Not tested: real boards, Windows, macOS.**

Baseline: `--selftest` 13/13 pass; pyflakes 0 warnings; App start-up ~95 ms (Xvfb); circuit redraw 13.7 ms median for 50 parts / 150 wires (the art is still trivial; Phase 2 will cost more); 10,000 queued console lines never block the UI for more than ~18 ms per tick.

## Ranked findings

| # | Sev | Finding | Evidence | Plan |
|---|-----|---------|----------|------|
| 1 | High | **The circuit editor is not a model.** Wires are recomputed from pin roles (`compute_wires`), there are no nets, waypoints, junctions, rotation, undo/redo or copy/paste; each part type has one signal role. | code read; `grep undo` in the circuit view = 0 hits | Phase 2 |
| 2 | High | **Circuits are stored in the global `~/.esp32_fast.json`** under the project path, not next to the sketch: not shareable, not versioned, grows forever, lost if the folder moves. | `cfg["circuits"][state_key]` in the circuit view | `.espgw` file, Phase 2 |
| 3 | High | **Pin detection is regex guessing and misses common code.** Probe results: `#define LED (2)` -> nothing; `const int A=4, B=5;` -> nothing; `constexpr auto LED = 2;` -> nothing; `#define BASE 4 / #define LED BASE` -> nothing; arrays -> nothing; MicroPython `LED = const(2)` -> nothing. **Commented-out code creates a part** (`// pinMode(4, OUTPUT);` -> LED on GPIO4). | probe script run on `detect_circuit` | tokenizer + `ast`, Phase 2 |
| 4 | High | **Design rules are thin.** `check_circuit` covers reserved/strapping pins, double use and input-only outputs only. Missing: 3.3 V vs 5 V logic, LED without resistor, I2C pull-ups, ADC2 + Wi-Fi, current limits, floating inputs. No click-to-locate. | code read | Phase 2 |
| 5 | High | **Only 2 exact boards** (S3-DevKitC-1, ESP32 DevKit V1); all other chips use an "approximate" generic header. ESP32 notes lack GPIO16/17 (PSRAM on WROVER). Pin tables carry no source or `verified` flag. | `BOARDS`, `_N_ESP32` | boards as data with sources, Phase 2 |
| 6 | Med | **Firmware lived inside the big file** with nothing but a checksum guarding it (the 1.5 MB blob was once deleted by a regex edit). | history in the prompt; structure | **Fixed in Phase 0**: separate file + build script + 3 independent checks + test |
| 7 | Med | **Untitled tab holds the MicroPython sample but is treated as plain text** - no syntax colours, no auto-indent after `:`. First screen a new user sees looks unfinished. | screenshot; keystroke test needed `set_lang("x.py")` | Phase 1/3 |
| 8 | Med | **Toolbar clips at ~1100-1280 px**: the Chip box is truncated ("ESP32-S:"). Not responsive. | screenshots on Tk 8.6 and 9.0 | Phase 1 |
| 9 | Med | **Icons are font glyphs** (play, hammer, refresh...). On Tk 9 / this Linux font the refresh and file-tree buttons render blank. | Tk 9.0 screenshot | drawn icons, Phase 1 |
| 10 | Med | **`after` callbacks are not cancelled on exit**: closing a window prints Tcl "invalid command name ...highlight/pump" errors. Harmless to users, but noisy and a sign of lifetime bugs. | seen in every test teardown | Phase 3 |
| 11 | Med | **Firmware is S3-only and written to a predictable shared temp name** (`esp32s3_micropython.bin` in `tempfile.gettempdir()`): two instances collide; on shared Linux hosts it is a clobber/symlink risk. Other chips need a manual download. | code read | per-user temp dir via `mkstemp`, Phase 3 |
| 12 | Med | **Silent failure paths**: 9 `except Exception`, 6 of them `pass`; the serial monitor thread closes the port on any exception and reports only "Disconnected". | grep | log + show cause, Phase 3 |
| 13 | Med | **Colours are hard-coded** (~50 hex literals outside `THEMES`; circuit view has its own palette). Only dark/light, no high-contrast, no token table, no 8 px grid. | grep | design system, Phase 1 |
| 14 | Med | **Error Doctor has 31 rules**, no real-error corpus test. | `_rule(` count | 100+ rules + corpus, Phase 3/4 |
| 15 | Med | **CI is thin**: Ubuntu only, one Python, `py_compile` + `--selftest`. No keystroke, serial, perf or screenshot tests; Windows/macOS never run. | workflow file | **Partly fixed**: suite + matrix scaffold; matrix not yet executed |
| 16 | Low | macOS: shortcuts bind `Control-*` only (no Command), accelerator text says "Ctrl". Unverified - no Mac available. | code read | Phase 3, flagged unverified |
| 17 | Low | Port watcher polls `comports()` every 1.5 s on a thread (can be slow on Windows); duplicate definitions (`IGNORE`, `ANSI`), double `time` import. | code read | cleanup |
| 18 | Low | Config file name `~/.esp32_fast.json` / `~/.esp32_fast/` predates the app name. Writes are atomic (good). | code read | keep + migrate |

## Things that are good and must not regress
Absolute deadlines and non-blocking `close()` on the serial layer (tests added); time-budgeted console pump; esptool 5 option renaming that leaves paths alone; atomic config writes; one-undo-step edits; firmware verified before every flash.

## Quick wins (done or next)
Done: build script, firmware split, test harness, Python 3.14 run. Next: untitled-tab language, toolbar overflow, drawn icons, cancel `after` jobs.

## Unverified / unknown
Pin tables (nothing checked against manufacturer docs yet - **all currently unverified**); behaviour on real hardware, Windows and macOS; PlatformIO and esptool flows (need network and a board).
