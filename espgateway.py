#!/usr/bin/env python3
# ══════════════════════════════════════════════════════════════════════════════
#  espgateway  —  single-file desktop IDE for ESP32 / S2 / S3 / C3 / C6 / H2 / C2 / ESP8266
#  Copyright (c) 2026 Advik Kenjale.  Author & owner: Advik Kenjale.
#
#  YOU MAY, for NON-COMMERCIAL purposes and free of charge: use, copy, share and modify
#           this program, as long as the credit to Advik Kenjale stays intact and
#           modified copies are clearly marked as modified.
#  YOU MAY NOT, without written permission: use it commercially or sell it, remove the
#           credit, or present it or anything based on it as your own original work.
#  See LICENSE for the full terms.
# ══════════════════════════════════════════════════════════════════════════════
"""
espgateway  —  by Advik Kenjale   (c) 2026 Advik Kenjale. Non-commercial use only. [AK-WM]

  pip install pyserial esptool        (PlatformIO is installed from inside the app)
  python espgateway.py

* Editor tabs: syntax colors (incremental), line numbers, find/replace, find in files, auto-indent
* MicroPython: run code on the board in RAM (raw-paste REPL), file manager, delta-sync, deploy main.py
* PlatformIO C++ projects: build / upload / monitor, smart skip-build, fast multi-baud flashing
* Error Doctor + Problems panel, mini-game while you wait, Fix-my-board wizard, examples, libraries
* Works on Windows / Linux / macOS and on ESP32, S2, S3, C3, C6, H2, C2 and ESP8266 boards
"""
import time as _time
_T0 = _time.perf_counter()
import bisect, collections, contextlib, hashlib, importlib.util, json, math, os, queue, re, shutil
import struct, subprocess, sys, threading, time, traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, font as tkfont

# ---------------------------------------------------------------- credit / watermark ----
__author__ = "Advik Kenjale"                                   # [AK-WM]
__copyright__ = "Copyright (c) 2026 Advik Kenjale. All rights reserved."   # [AK-WM]
__version__ = "3.0.0"
APP_NAME = "espgateway"
CREDIT = "By Advik Kenjale"                                     # [AK-WM]
NOTICE = "(c) 2026 Advik Kenjale. Free for non-commercial use, sharing and modification with credit. Commercial use needs written permission."  # [AK-WM]
# SHA-256 of "<author>|<CREDIT>|<NOTICE>" - verified at start-up (see credit_ok). [AK-WM]
_WM_SHA = "bb760c9a6c69ba442558e1f194aad2d5cd49e713c63886e2f5fc7b4f4a94da93"


def credit_ok():
    """True when the author/credit/notice strings are intact (soft tamper check, never blocks the app)."""
    blob = "|".join((__author__, CREDIT, NOTICE)).encode("utf-8")
    return hashlib.sha256(blob).hexdigest() == _WM_SHA


NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
IS_WIN, IS_MAC = os.name == "nt", sys.platform == "darwin"
HOME = os.path.expanduser("~")
CFG_PATH = os.path.join(HOME, ".esp32_fast.json")
APP_DIR = os.path.join(HOME, ".esp32_fast")
BACKUP_DIR = os.path.join(APP_DIR, "backup")


# ------------------------------------------------------------------------ IDE log ----
class IdeLog:
    """Thread-safe log for *internal* problems (never hides exceptions). The UI drains it into the 'IDE log' tab."""

    def __init__(self):
        self.lines = collections.deque(maxlen=3000)
        self.lock = threading.Lock()
        self.sink = None
        self.path = os.path.join(APP_DIR, "ide.log")
        self._file_ok = True

    def write(self, level, msg):
        line = "%s [%s] %s" % (time.strftime("%H:%M:%S"), level, msg)
        with self.lock:
            self.lines.append(line)
            sink = self.sink
        if sink:
            try:
                sink(line)
            except Exception:  # sink = queue.put; if even that fails we can only print
                print(line, file=sys.stderr)
        if self._file_ok:
            try:
                os.makedirs(APP_DIR, exist_ok=True)
                if os.path.exists(self.path) and os.path.getsize(self.path) > 300_000:
                    os.replace(self.path, self.path + ".1")
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except OSError:
                self._file_ok = False
                print("IDE log file disabled (cannot write %s)" % self.path, file=sys.stderr)

    def info(self, msg):
        self.write("INFO", msg)

    def warn(self, msg):
        self.write("WARN", msg)

    def exc(self, where):
        self.write("ERROR", "%s\n%s" % (where, traceback.format_exc().rstrip()))


IDE_LOG = IdeLog()


def _thread_hook(args):
    IDE_LOG.write("ERROR", "Unhandled exception in thread %s\n%s" % (
        getattr(args.thread, "name", "?"),
        "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)).rstrip()))


threading.excepthook = _thread_hook

# ------------------------------------------------------------------------- config ----
_CFG_LOCK = threading.Lock()


def load_cfg():
    try:
        with open(CFG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        IDE_LOG.warn("Config unreadable (%s) - starting with defaults" % e)
        return {}


def save_cfg(c):
    with _CFG_LOCK:
        try:
            tmp = CFG_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(c, f, indent=1)
            os.replace(tmp, CFG_PATH)
        except (OSError, TypeError, ValueError) as e:
            IDE_LOG.warn("Could not save config: %s" % e)


# ----------------------------------------------------------------- DPI / UI scale ----
UI = {"scale": 1.0}


def S(n):
    """Scale a pixel size for high-DPI screens."""
    return max(1, int(round(n * UI["scale"])))


def enable_dpi_awareness():
    if not IS_WIN:
        return
    import ctypes
    try:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()
    except (AttributeError, OSError):
        IDE_LOG.exc("DPI awareness")


# ----------------------------------------------------------------- serial (lazy) ----
def ser_mod():
    try:
        import serial
        import serial.tools.list_ports  # noqa: F401
        return serial
    except ImportError:
        raise RuntimeError("pyserial is missing. Run:  pip install pyserial esptool")


# ====================================================================== chip profiles ==
# boot = offset of the 2nd-stage bootloader. psram only matters for the N16R8-style S3 boards.
CHIPS = {
    "esp32s3": dict(name="ESP32-S3", boot=0x0, board="esp32-s3-devkitc-1", mp="ESP32_GENERIC_S3", fast=True,
                    arch="xtensa", usb=0x303A),
    "esp32": dict(name="ESP32", boot=0x1000, board="esp32dev", mp="ESP32_GENERIC", fast=True, arch="xtensa", usb=None),
    "esp32s2": dict(name="ESP32-S2", boot=0x1000, board="esp32-s2-saola-1", mp="ESP32_GENERIC_S2", fast=True,
                    arch="xtensa", usb=0x303A),
    "esp32c3": dict(name="ESP32-C3", boot=0x0, board="esp32-c3-devkitm-1", mp="ESP32_GENERIC_C3", fast=True,
                    arch="riscv", usb=0x303A),
    "esp32c6": dict(name="ESP32-C6", boot=0x0, board="esp32-c6-devkitc-1", mp="ESP32_GENERIC_C6", fast=True,
                    arch="riscv", usb=0x303A),
    "esp32h2": dict(name="ESP32-H2", boot=0x0, board="esp32-h2-devkitm-1", mp=None, fast=True, arch="riscv",
                    usb=0x303A),
    "esp32c2": dict(name="ESP32-C2", boot=0x0, board="esp32-c2-devkitm-1", mp=None, fast=True, arch="riscv", usb=None),
    "esp8266": dict(name="ESP8266", boot=0x0, board="nodemcuv2", mp="ESP8266_GENERIC", fast=False, arch="xtensa",
                    usb=None),
}
CHIP_ORDER = ["esp32s3", "esp32", "esp32s2", "esp32c3", "esp32c6", "esp32h2", "esp32c2", "esp8266"]
DEFAULT_CHIP = "esp32s3"


def chip_for_board(board):
    """Map a PlatformIO board id (esp32-s3-devkitc-1, esp32dev, nodemcuv2 ...) to a chip key, or None."""
    b = (board or "").lower()
    if not b:
        return None
    if re.search(r"esp32-?s3|s3-", b):
        return "esp32s3"
    if re.search(r"esp32-?s2|s2-", b):
        return "esp32s2"
    if re.search(r"esp32-?c3|c3-", b):
        return "esp32c3"
    if re.search(r"esp32-?c6|c6-", b):
        return "esp32c6"
    if re.search(r"esp32-?h2|h2-", b):
        return "esp32h2"
    if re.search(r"esp32-?c2|c2-", b):
        return "esp32c2"
    if "8266" in b or b in ("nodemcuv2", "nodemcu", "d1_mini", "d1_mini_pro", "esp01_1m", "esp12e", "huzzah"):
        return "esp8266"
    if b.startswith("esp32") or b in ("lolin32", "lolin_d32", "wemos_d1_mini32", "firebeetle32", "ttgo-t1", "az-delivery-devkit-v4"):
        return "esp32"
    return None


def chip_from_text(text):
    """Detect the chip from esptool output ('Chip is ESP32-S3 (...)' / 'Detecting chip type... ESP32-C3')."""
    m = re.search(r"(?:Chip is|Chip type:|Detecting chip type\.\.\.)\s*(ESP[0-9A-Za-z\-]+)", text or "")
    if not m:
        return None
    n = m.group(1).upper().replace("-", "")
    for k, v in CHIPS.items():
        if v["name"].upper().replace("-", "") == n:
            return k
    return None


def flash_mode_for(memory_type="", board_mode="dio"):
    """Flash mode PlatformIO itself uploads with: octal flash -> dout, everything else dio (qio boards too).
    N16R8 = quad flash + octal PSRAM (qio_opi) -> dio."""
    mt = (memory_type or "").lower()
    if mt in ("opi_opi", "opi_qspi"):
        return "dout"
    return "dio" if board_mode in ("qio", "qout", "dio", "") else board_mode


# ===================================================================== esptool naming ==
def esptool_major():
    try:
        from importlib.metadata import version, PackageNotFoundError
        try:
            return int(version("esptool").split(".")[0])
        except PackageNotFoundError:
            return 0
    except (ImportError, ValueError):
        IDE_LOG.exc("esptool version")
        return 0


def esp_name(name, major):
    """esptool 5 renamed commands/options from snake_case to kebab-case (old names still work but warn)."""
    return name.replace("_", "-") if major >= 5 else name


def esp_base(chip, port, baud, major):
    cmd = [sys.executable, "-m", "esptool", "--chip", chip, "--port", port, "--baud", str(baud)]
    return cmd


BAUD_LADDER = [2000000, 921600, 460800, 115200]


def baud_ladder(start=None):
    """Descending list of bauds to try, beginning at `start` (remembered last good value)."""
    if start in BAUD_LADDER:
        return BAUD_LADDER[BAUD_LADDER.index(start):]
    return list(BAUD_LADDER)


BAUD_ERR_RX = re.compile(r"Packet content transfer stopped|Timed out waiting for packet|Invalid head of packet|"
                         r"Serial data stream stopped|device reports readiness to read but returned no data|"
                         r"Lost connection|Write timeout|read timeout|Failed to write to target|"
                         r"Corrupt data|Unexpected response|checksum", re.I)


def is_baud_error(text):
    """True when an esptool failure looks like 'baud too high / cable too long' rather than 'cannot connect'."""
    t = text or ""
    if re.search(r"Failed to connect|No serial data received|Wrong boot mode|could not open port|"
                 r"Could not open", t, re.I):
        return False
    return bool(BAUD_ERR_RX.search(t))


# =================================================================== PlatformIO .ini ==
def _ini_lines(text):
    return text.replace("\r\n", "\n").split("\n")


def _env_range(lines, env):
    for i, ln in enumerate(lines):
        if ln.strip() == "[env:%s]" % env:
            for j in range(i + 1, len(lines)):
                if lines[j].startswith("["):
                    return i, j
            return i, len(lines)
    return None


def ini_envs(text):
    return re.findall(r"^\[env:([^\]]+)\]", text, re.M)


def _key_range(lines, s, e, key):
    for i in range(s + 1, e):
        m = re.match(r"^([^\s;#=:][^=:]*?)\s*[=:]\s*(.*)$", lines[i])
        if m and m.group(1).strip() == key:
            j = i + 1
            while j < e and lines[j][:1] in (" ", "\t") and lines[j].strip():
                j += 1
            return i, j, m.group(2)
    return None


def ini_get_values(text, env, key):
    lines = _ini_lines(text)
    r = _env_range(lines, env)
    if not r:
        return []
    k = _key_range(lines, r[0], r[1], key)
    if not k:
        return []
    vals = [k[2]] + [x for x in lines[k[0] + 1:k[1]]]
    return [v.strip() for v in vals if v.strip() and not v.strip().startswith((";", "#"))]


def ini_get(text, env, key, default=None):
    v = ini_get_values(text, env, key)
    return v[0] if v else default


def ini_set_key(text, env, key, value):
    """Set key=value inside [env:<env>] preserving everything else. Returns new text or None if env missing."""
    lines = _ini_lines(text)
    r = _env_range(lines, env)
    if not r:
        return None
    k = _key_range(lines, r[0], r[1], key)
    if k:
        lines[k[0]:k[1]] = ["%s = %s" % (key, value)]
    else:
        end = r[1]
        while end - 1 > r[0] and not lines[end - 1].strip():
            end -= 1
        lines.insert(end, "%s = %s" % (key, value))
    return "\n".join(lines)


def _norm_item(s):
    s = s.strip().lower()
    s = re.sub(r"@.*$", "", s)
    s = re.sub(r"^.*/", "", s) if "://" not in s else s
    return s


def ini_add_item(text, env, key, item):
    """Append `item` to a multi-value option (lib_deps, build_flags). No duplicates. None if env missing."""
    lines = _ini_lines(text)
    r = _env_range(lines, env)
    if not r:
        return None
    k = _key_range(lines, r[0], r[1], key)
    if not k:
        end = r[1]
        while end - 1 > r[0] and not lines[end - 1].strip():
            end -= 1
        lines[end:end] = ["%s =" % key, "    " + item]
        return "\n".join(lines)
    existing = [v.strip() for v in [k[2]] + lines[k[0] + 1:k[1]] if v.strip() and not v.strip().startswith((";", "#"))]
    if any(_norm_item(x) == _norm_item(item) for x in existing):
        return text
    first_inline = k[2].strip()
    block = ["%s =" % key] + ["    " + x for x in existing] + ["    " + item]
    if not first_inline and not existing:
        block = ["%s =" % key, "    " + item]
    lines[k[0]:k[1]] = block
    return "\n".join(lines)


def ini_remove_item(text, env, key, item):
    lines = _ini_lines(text)
    r = _env_range(lines, env)
    k = r and _key_range(lines, r[0], r[1], key)
    if not k:
        return text
    existing = [v.strip() for v in [k[2]] + lines[k[0] + 1:k[1]] if v.strip()]
    keep = [x for x in existing if _norm_item(x) != _norm_item(item)]
    lines[k[0]:k[1]] = (["%s =" % key] + ["    " + x for x in keep]) if keep else []
    return "\n".join(lines)


def ini_env_text(text, env, maxlines=40):
    lines = _ini_lines(text)
    r = _env_range(lines, env)
    return "\n".join(lines[r[0]:min(r[1], r[0] + maxlines)]) if r else ""


# Settings that make an env fit one chip. S3 = the N16R8 module (16MB quad flash + 8MB octal PSRAM).
def chip_env_settings(chip, n16r8=True):
    """-> (forced pairs, default pairs, extra build flags) for a PlatformIO env targeting `chip`."""
    c = CHIPS[chip]
    forced = [("board", c["board"])]
    flags = []
    if chip == "esp32s3" and n16r8:
        forced += [("board_build.arduino.memory_type", "qio_opi"), ("board_upload.flash_size", "16MB"),
                   ("board_build.partitions", "default_16MB.csv")]
        flags.append("-DBOARD_HAS_PSRAM")
    defaults = [("platform", "espressif8266" if chip == "esp8266" else "espressif32"), ("framework", "arduino"),
                ("monitor_speed", "115200")]
    return forced, defaults, flags


S3_DROP = {"board_build.mcu", "board_build.f_cpu", "board_build.flash_mode", "board_upload.maximum_size",
           "board_build.arduino.partitions", "board_build.arduino.memory_type", "board_upload.flash_size",
           "board_build.partitions"}


def build_chip_env(ini_text, chip=DEFAULT_CHIP, name=None, n16r8=True):
    """Copy the first [env:*] of a platformio.ini into a new env tuned for `chip` (default: ESP32-S3 N16R8)."""
    import configparser
    name = name or (chip + ("_n16r8" if chip == "esp32s3" and n16r8 else ""))
    cp = configparser.RawConfigParser(strict=False)
    cp.optionxform = str
    try:
        cp.read_string(ini_text)
    except configparser.Error:
        cp = configparser.RawConfigParser()
    base = {}
    for sec in cp.sections():
        if sec.startswith("env:"):
            base = dict(cp.items(sec))
            break
    forced, defaults, xflags = chip_env_settings(chip, n16r8)
    fk = dict(forced)
    out = {k: v for k, v in base.items() if k not in fk and k not in S3_DROP}
    if chip != "esp32s3" or not n16r8:
        for k in ("board_build.arduino.memory_type", "board_upload.flash_size", "board_build.partitions"):
            if k in base and k not in fk:
                out[k] = base[k]
    for k, v in defaults:
        out.setdefault(k, v)
    flags = [x.strip() for x in out.get("build_flags", "").split("\n") if x.strip()]
    for f in xflags:
        if not any(f.split("=")[0] in x for x in flags):
            flags.append(f)
    if flags:
        out["build_flags"] = "\n".join(flags)
    out.update(fk)
    lines = ["", "[env:%s]" % name, "; added by %s for %s" % (APP_NAME, CHIPS[chip]["name"] + (" N16R8" if chip == "esp32s3" and n16r8 else ""))]
    for k, v in out.items():
        vals = [x.strip() for x in str(v).split("\n") if x.strip()]
        if len(vals) <= 1:
            lines.append("%s = %s" % (k, vals[0] if vals else ""))
        else:
            lines.append("%s =" % k)
            lines += ["    " + x for x in vals]
    return "\n".join(lines) + "\n"


def build_s3_env(ini_text, name="esp32s3_n16r8"):
    """Backward-compatible name used by the old version."""
    return build_chip_env(ini_text, "esp32s3", name, True)


def new_ini(chip=DEFAULT_CHIP, n16r8=True):
    c = CHIPS[chip]
    s = ["[env:%s]" % (chip + ("_n16r8" if chip == "esp32s3" and n16r8 else "")),
         "platform = %s" % ("espressif8266" if chip == "esp8266" else "espressif32"),
         "board = %s" % c["board"], "framework = arduino", "monitor_speed = 115200"]
    if chip != "esp8266":
        s.append("upload_speed = 921600")
    if chip == "esp32s3" and n16r8:
        s += ["board_upload.flash_size = 16MB", "board_build.partitions = default_16MB.csv",
              "board_build.arduino.memory_type = qio_opi", "build_flags =", "    -DBOARD_HAS_PSRAM",
              "    -DARDUINO_USB_CDC_ON_BOOT=0"]
    if chip in ("esp32c3", "esp32c6", "esp32h2", "esp32s2", "esp32s3") and not (chip == "esp32s3" and n16r8):
        s += ["build_flags =", "    -DARDUINO_USB_CDC_ON_BOOT=1   ; Serial over the native USB port"]
    return "\n".join(s) + "\n"


def new_main(chip=DEFAULT_CHIP):
    led = {"esp32s3": 48, "esp32c3": 8, "esp32c6": 8, "esp32h2": 8, "esp32s2": 18}.get(chip)
    t = ["#include <Arduino.h>", ""]
    if led and chip != "esp32c3" or chip == "esp32c3":
        t += ["#ifndef RGB_BUILTIN", "#define RGB_BUILTIN %d   // onboard RGB LED pin (differs between board revisions)" % (led or 8), "#endif", ""]
    t += ["void setup() {", "  Serial.begin(115200);", "  delay(500);", '  Serial.println("%s ready!");' % CHIPS[chip]["name"]]
    if chip not in ("esp8266",):
        t += ['  Serial.printf("Chip: %s  rev %d  cores %d\\n", ESP.getChipModel(), ESP.getChipRevision(), ESP.getChipCores());']
        t += ['  Serial.printf("Flash: %u bytes\\n", ESP.getFlashChipSize());']
        t += ['  Serial.printf("PSRAM: %s, %u bytes\\n", psramFound() ? "yes" : "no", ESP.getPsramSize());']
    t += ["}", "", "void loop() {"]
    if led or chip == "esp32":
        if chip == "esp32":
            t += ["  static bool on = false;", "  pinMode(2, OUTPUT);", "  digitalWrite(2, on = !on);   // GPIO2 = onboard LED on many ESP32 boards", "  delay(500);"]
        else:
            t += ["  neopixelWrite(RGB_BUILTIN, 40, 0, 0);  delay(400);", "  neopixelWrite(RGB_BUILTIN, 0, 40, 0);  delay(400);",
                  "  neopixelWrite(RGB_BUILTIN, 0, 0, 40);  delay(400);"]
    else:
        t += ["  static bool on = false;", "  pinMode(LED_BUILTIN, OUTPUT);", "  digitalWrite(LED_BUILTIN, on = !on);", "  delay(500);"]
    t += ['  Serial.println("tick");', "}", ""]
    return "\n".join(t)


def new_main_s3():
    return new_main("esp32s3")


NEW_INI = new_ini("esp32s3")
NEW_MAIN = new_main("esp32s3")

SAMPLE_PY = """import time
from machine import Pin

print('Hello from ESP32!')
for i in range(5):
    print(i)
    time.sleep(0.2)
"""


def insert_after_includes(src, text):
    """Insert `text` after the last #include/#define block at the top of a C++ file (pure)."""
    lines = src.split("\n")
    last = -1
    for i, ln in enumerate(lines[:80]):
        if re.match(r"\s*#\s*(include|define|pragma|ifndef|endif|if|ifdef)\b", ln):
            last = i
    if text in src:
        return src
    lines[last + 1:last + 1] = ["", text.rstrip("\n")]
    return "\n".join(lines)


# ============================================================ project detection / zip ==
IGNORE = {".git", ".pio", "__pycache__", "node_modules", ".DS_Store", ".venv", "venv", ".idea"}


def find_project_root(start, max_down=4, max_up=3):
    """Find the folder holding platformio.ini. GitHub ZIPs nest the project (repo-main/repo-main/...), so
    look in `start`, then down up to `max_down` levels (shallowest first), then up `max_up` parents.
    -> (root or None, [all candidates at the winning depth])"""
    start = os.path.abspath(start)
    if os.path.isfile(os.path.join(start, "platformio.ini")):
        return start, [start]
    level = [start]
    for _ in range(max_down):
        nxt, found = [], []
        for d in level:
            try:
                with os.scandir(d) as it:
                    for e in sorted(it, key=lambda x: x.name.lower()):
                        if e.is_dir(follow_symlinks=False) and e.name not in IGNORE and not e.name.startswith("."):
                            if os.path.isfile(os.path.join(e.path, "platformio.ini")):
                                found.append(e.path)
                            nxt.append(e.path)
            except OSError as ex:
                IDE_LOG.warn("scan %s: %s" % (d, ex))
        if found:
            return found[0], found
        level = nxt[:400]
        if not level:
            break
    p = start
    for _ in range(max_up):
        par = os.path.dirname(p)
        if par == p:
            break
        p = par
        if os.path.isfile(os.path.join(p, "platformio.ini")):
            return p, [p]
    return None, []


def safe_extract(zf, dest):
    """Extract a zipfile.ZipFile into dest, refusing paths that escape it (zip-slip)."""
    dest = os.path.abspath(dest)
    n = 0
    for m in zf.infolist():
        target = os.path.abspath(os.path.join(dest, m.filename))
        if not (target == dest or target.startswith(dest + os.sep)):
            raise ValueError("Unsafe path in ZIP: %s" % m.filename)
    zf.extractall(dest)
    n = len(zf.infolist())
    return n


class SourceHasher:
    """Content hash of everything that influences the firmware. Per-file (size, mtime) memo keeps it fast."""
    DIRS = ("src", "lib", "include", "boards", "variants", "test_build_src")
    FILES_RX = re.compile(r"(\.ini|\.csv|\.py|\.json|\.txt|\.h|\.hpp|\.c|\.cpp|\.cc|\.ino|\.S|\.ld|\.defaults)$", re.I)

    def __init__(self):
        self.memo = {}

    def _file(self, p):
        try:
            st = os.stat(p)
        except OSError:
            return "missing"
        key = (st.st_size, st.st_mtime_ns)
        m = self.memo.get(p)
        if m and m[0] == key:
            return m[1]
        h = hashlib.sha1()
        with open(p, "rb") as f:
            for blk in iter(lambda: f.read(1 << 16), b""):
                h.update(blk)
        self.memo[p] = (key, h.hexdigest())
        return h.hexdigest()

    def digest(self, project, env):
        h = hashlib.sha1(("env=%s|" % env).encode())
        paths = []
        for fn in sorted(os.listdir(project)):
            fp = os.path.join(project, fn)
            if os.path.isfile(fp) and self.FILES_RX.search(fn):
                paths.append(fp)
        for d in self.DIRS:
            for root, dirs, files in os.walk(os.path.join(project, d)):
                dirs[:] = sorted(x for x in dirs if x not in IGNORE)
                for fn in sorted(files):
                    paths.append(os.path.join(root, fn))
        for p in paths:
            h.update(os.path.relpath(p, project).replace("\\", "/").encode())
            h.update(self._file(p).encode())
        return h.hexdigest()


def parse_partitions_bin(data):
    """Parse the binary ESP32 partition table (32-byte entries). -> list of dicts."""
    out = []
    for i in range(0, len(data) - 31, 32):
        e = data[i:i + 32]
        if e[:2] != b"\xaa\x50":
            break
        off, size = struct.unpack("<II", e[4:12])
        out.append(dict(type=e[2], sub=e[3], offset=off, size=size,
                        name=e[12:28].split(b"\0")[0].decode("ascii", "replace")))
    return out


def flash_plan(chip, bootloader, partitions, boot_app0, firmware, entries):
    """Offsets for flashing a PlatformIO Arduino build. -> [(offset, path)] or None when unsure."""
    c = CHIPS.get(chip)
    if not c or not entries:
        return None
    apps = [e for e in entries if e["type"] == 0]
    app = next((e for e in apps if e["sub"] == 0x00), None) or next((e for e in apps if e["sub"] == 0x10), None)
    if not app:
        return None
    plan = [(c["boot"], bootloader), (0x8000, partitions)]
    otadata = next((e for e in entries if e["type"] == 1 and e["sub"] == 0x00), None)
    if otadata and boot_app0:
        plan.append((otadata["offset"], boot_app0))
    plan.append((app["offset"], firmware))
    return sorted(plan, key=lambda x: x[0])


def pio_core_dir():
    return os.environ.get("PLATFORMIO_CORE_DIR") or os.path.join(HOME, ".platformio")


def find_in_pio(pattern_dirs):
    import glob
    core = pio_core_dir()
    for pat in pattern_dirs:
        hits = sorted(glob.glob(os.path.join(core, pat)))
        if hits:
            return hits[0]
    return None


def find_boot_app0():
    return find_in_pio(["packages/framework-arduinoespressif32*/tools/partitions/boot_app0.bin"])


def find_addr2line(chip):
    exe = ".exe" if IS_WIN else ""
    if CHIPS.get(chip, {}).get("arch") == "riscv":
        pats = ["packages/toolchain-riscv32-esp*/bin/riscv32-esp-elf-addr2line" + exe]
        names = ["riscv32-esp-elf-addr2line"]
    else:
        pats = ["packages/toolchain-xtensa-%s*/bin/xtensa-%s-elf-addr2line%s" % (chip, chip, exe)]
        names = ["xtensa-%s-elf-addr2line" % chip]
    return find_in_pio(pats) or next((shutil.which(n) for n in names if shutil.which(n)), None)


# ========================================================================= timings ==
class PhaseTimer:
    """Measures setup / compile / link / upload seconds from PlatformIO or esptool output lines."""
    ORDER = ("compile", "link", "upload")

    def __init__(self, clock=time.time):
        self.clock, self.t0, self.start, self.end, self.cur = clock, None, {}, {}, None
        self.skipped = False

    def _begin(self, ph, now):
        if self.cur == ph:
            return
        if self.cur and self.cur not in self.end:
            self.end[self.cur] = now
        self.cur = ph
        self.start.setdefault(ph, now)

    def feed(self, line, now=None):
        now = self.clock() if now is None else now
        if self.t0 is None:
            self.t0 = now
        s = line.strip()
        if s.startswith("Compiling "):
            self._begin("compile", now)
        elif s.startswith("Linking"):
            self._begin("link", now)
        elif s.startswith(("Retrieving maximum program size", "Checking size", "Building .pio")) and self.cur == "link":
            if "link" not in self.end:
                self.end["link"] = now
        elif s.startswith(("Configuring upload protocol", "Looking for upload port", "Uploading", "Connecting")) \
                or re.search(r"Writing at 0x|Compressed \d+ bytes", s):
            self._begin("upload", now)
        elif "Hard resetting" in s or "[SUCCESS]" in s or s.startswith("Wrote "):
            if self.cur == "upload":
                self.end.setdefault("upload", now) if "[SUCCESS]" in s else self.end.__setitem__("upload", now)
            elif self.cur and self.cur not in self.end and "[SUCCESS]" in s:
                self.end[self.cur] = now

    def finish(self, now=None):
        now = self.clock() if now is None else now
        if self.cur and self.cur not in self.end:
            self.end[self.cur] = now
        self.total = (now - self.t0) if self.t0 is not None else 0.0

    def secs(self):
        return {k: self.end[k] - self.start[k] for k in self.ORDER if k in self.start and k in self.end}

    def summary(self):
        parts = ["%s %.1fs" % (k, v) for k, v in self.secs().items()]
        if self.skipped:
            parts.insert(0, "build skipped (unchanged)")
        tot = getattr(self, "total", None)
        if tot:
            parts.append("total %.1fs" % tot)
        return "⏱ " + " · ".join(parts) if parts else ""


# ===================================================================== MicroPython code ==
LS_CODE = """import os
def w(p):
    r=[]
    for e in os.ilistdir(p):
        fp=p.rstrip('/')+'/'+e[0]
        if e[1]==0x4000:
            r.append((fp,1,0)); r.extend(w(fp))
        else:
            r.append((fp,0,e[3] if len(e)>3 else 0))
    return r
print(repr(w('/')))
"""
RM_CODE = """import os
def rm(p):
    try:
        os.remove(p); return
    except OSError:
        pass
    for e in os.listdir(p): rm(p.rstrip('/')+'/'+e)
    os.rmdir(p)
rm(%r)
"""
MKDIRS_CODE = """import os
p=''
for d in %r.split('/'):
    if not d: continue
    p+='/'+d
    try: os.mkdir(p)
    except OSError: pass
"""
GET_CODE = """try:
    import ubinascii as bi
except ImportError:
    import binascii as bi
f=open(%r,'rb')
while True:
    d=f.read(512)
    if not d: break
    print(bi.hexlify(d).decode())
f.close()
"""
HASH_CODE = """import os, hashlib, binascii
def _h(p):
    try:
        s = os.stat(p)[6]
        f = open(p, 'rb'); d = hashlib.sha256()
        while True:
            b = f.read(1024)
            if not b: break
            d.update(b)
        f.close()
        return (s, binascii.hexlify(d.digest()).decode())
    except OSError:
        return None
print(repr({p: _h(p) for p in %r}))
"""
PUT_PRELUDE = """import os,binascii as _b
def _mk(d):
    p=''
    for x in d.split('/'):
        if x:
            p+='/'+x
            try: os.mkdir(p)
            except OSError: pass
"""


def put_plan(items, max_code=8192, chunk=1536):
    """Batch file writes into few big raw-paste scripts. items=[(remote, bytes)].
    -> [(code, bytes_done_after_this_script)]. Each chunk is encoded as repr() or base64, whichever is shorter."""
    import base64
    stmts = []
    for remote, data in items:
        d = remote.rsplit("/", 1)[0]
        head = ("_mk(%r);" % d if d else "") + "f=open(%r,'wb');w=f.write" % remote
        stmts.append((head, 0))
        for i in range(0, len(data), chunk):
            part = data[i:i + chunk]
            lit = repr(part)
            b64 = base64.b64encode(part).decode()
            enc = lit if len(lit) <= len(b64) + 24 else "_b.a2b_base64(%r)" % b64
            stmts.append(("w(%s)" % enc, len(part)))
        stmts.append(("f.close()", 0))
    scripts, cur, size, done = [], [PUT_PRELUDE], len(PUT_PRELUDE), 0
    for code, n in stmts:
        if size + len(code) > max_code and len(cur) > 1:
            scripts.append(("\n".join(cur), done))
            cur, size = [PUT_PRELUDE], len(PUT_PRELUDE)
        cur.append(code)
        size += len(code) + 1
        done += n
    if len(cur) > 1:
        scripts.append(("\n".join(cur), done))
    return scripts


def sha256_file_bytes(data):
    return hashlib.sha256(data).hexdigest()


# ================================================================== misc pure helpers ==
def fuzzy_score(q, text):
    """Subsequence match score for the command palette; None = no match, higher = better."""
    q, t = q.lower(), text.lower()
    if not q:
        return 0
    i = score = last = 0
    for ch in q:
        j = t.find(ch, i)
        if j < 0:
            return None
        score += 10 - min(9, j - i) + (6 if j == last + 1 and i else 0) + (4 if j == 0 or t[j - 1] in " -_/:" else 0)
        i = last = j + 1
        last = j
        i = j + 1
    return score - len(t) * 0.05


def parse_plot_line(line):
    """Arduino-plotter style: '1,2,3' | '1 2 3' | 'temp:21.5,hum:40' | 'temp=21.5 hum=40' -> [(name, float)]."""
    s = ANSI.sub("", line).strip()
    if not s or len(s) > 400:
        return []
    out = []
    toks = [t for t in re.split(r"[,\s;\t]+", s) if t]
    for i, t in enumerate(toks):
        m = re.fullmatch(r"(?:([A-Za-z_][\w .\-]*?)\s*[:=]\s*)?([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)", t)
        if not m:
            return []
        out.append((m.group(1) or "v%d" % (i + 1), float(m.group(2))))
    return out[:8]


def classify_port(p):
    """-> (score, friendly label) for a pyserial ListPortInfo-like object (vid, pid, description, device)."""
    vid, pid = getattr(p, "vid", None), getattr(p, "pid", None)
    desc = getattr(p, "description", "") or ""
    table = {(0x1A86, 0x55D3): (50, "CH343 USB-UART"), (0x1A86, 0x7523): (40, "CH340 USB-UART"),
             (0x1A86, 0x55D4): (40, "CH9102 USB-UART"), (0x10C4, 0xEA60): (45, "CP210x USB-UART"),
             (0x0403, 0x6001): (30, "FTDI USB-UART"), (0x303A, 0x1001): (55, "ESP native USB (JTAG/serial)")}
    if (vid, pid) in table:
        return table[(vid, pid)]
    if vid == 0x303A:
        return 52, "Espressif native USB"
    if vid in (0x1A86, 0x10C4):
        return 35, "USB-UART bridge"
    if re.search(r"CH34|CP210|USB.*(Serial|UART)|ESP", desc, re.I):
        return 20, "USB serial"
    return 1, "serial port"


def best_port(ports, last=None):
    """Pick the port most likely to be the ESP board. Previously used port wins if still present."""
    ports = list(ports)
    if last:
        for p in ports:
            if getattr(p, "device", None) == last:
                return p
    scored = sorted(ports, key=lambda p: -classify_port(p)[0])
    return scored[0] if scored and classify_port(scored[0])[0] > 1 else (scored[0] if scored else None)


ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


class Board:  # [AK-WM] Advik Kenjale
    def __init__(self):
        self.ser = None
        self.lock = threading.RLock()
        self.buf = b""
        self.abort = False

    @property
    def connected(self):
        return self.ser is not None and self.ser.is_open

    def open(self, port, baud=115200):
        s = ser_mod().Serial()
        s.port, s.baudrate, s.timeout = port, baud, 0.05
        s.dtr = False
        s.rts = False
        s.open()
        self.abort = False
        self.ser = s

    def close(self):
        """Never blocks the window: a worker stuck reading a noisy/boot-looping board cannot hold us up."""
        self.abort = True
        got = self.lock.acquire(timeout=0.3)
        try:
            ser, self.ser = self.ser, None
            if ser:
                try:
                    ser.close()
                except Exception:
                    pass
        finally:
            if got:
                self.lock.release()

    def _fill(self):
        ser = self.ser
        if ser is None or self.abort:
            raise RuntimeError("Disconnected")
        data = ser.read(ser.in_waiting or 1)
        self.buf += data
        return data

    @staticmethod
    def _hard(timeout, hard):
        if hard:
            return hard
        return timeout * 4 + 5 if timeout < 1e6 else 1e12  # long-running scripts may print for hours

    def read_until(self, end, timeout=5, cb=None, hard=None):
        start = last = time.time()
        limit = self._hard(timeout, hard)
        emitted = 0
        while True:
            i = self.buf.find(end)
            lim = i if i >= 0 else len(self.buf)
            if cb and lim > emitted:
                cb(self.buf[emitted:lim])
                emitted = lim
            if i >= 0:
                out, self.buf = self.buf[:i + len(end)], self.buf[i + len(end):]
                return out
            now = time.time()
            # idle timeout AND an absolute deadline: a board that keeps printing (boot loop) can no longer stall us
            if now - last > timeout or now - start > limit:
                raise TimeoutError("Board did not answer (timeout)")
            if self._fill():
                last = time.time()

    def read_exact(self, n, timeout=3):
        start = last = time.time()
        while len(self.buf) < n:
            now = time.time()
            if now - last > timeout or now - start > timeout * 3:
                raise TimeoutError("Board did not answer (timeout)")
            if self._fill():
                last = time.time()
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def enter_raw(self, attempts=3):
        for _ in range(attempts):
            try:
                self.ser.write(b"\r\x03\x03")
                time.sleep(0.05)
                self.ser.reset_input_buffer()
                self.buf = b""
                self.ser.write(b"\r\x01")
                self.read_until(b"raw REPL; CTRL-B to exit\r\n>", 2, hard=2)
                return
            except TimeoutError:
                pass
        raise RuntimeError("No MicroPython REPL found. The board needs MicroPython (Firmware tab).")

    @contextlib.contextmanager
    def session(self, quick=False):
        with self.lock:
            self.enter_raw(1 if quick else 3)
            try:
                yield
            finally:
                try:
                    self.ser.write(b"\r\x02")
                except Exception:
                    pass

    def exec(self, code, timeout=10, cb=None):
        data = code.encode()
        self.ser.write(b"\x05A\x01")
        r = self.read_exact(2)
        if r == b"R\x01":
            win = struct.unpack("<H", self.read_exact(2))[0]
            rem, i, early = win, 0, False
            while i < len(data):
                while rem == 0 or self.ser.in_waiting:
                    b = self.ser.read(1)
                    if b == b"\x01":
                        rem += win
                    elif b == b"\x04":
                        self.ser.write(b"\x04")
                        early = True
                        break
                if early:
                    break
                n = min(rem, len(data) - i)
                self.ser.write(data[i:i + n])
                i += n
                rem -= n
            if not early:
                self.ser.write(b"\x04")
            self.read_until(b"\x04", 5)
        else:
            self.buf = b""
            for k in range(0, len(data), 256):
                self.ser.write(data[k:k + 256])
                time.sleep(0.01)
            self.ser.write(b"\x04")
            self.read_until(b"OK", 5)
        out = self.read_until(b"\x04", timeout, cb)[:-1]
        err = self.read_until(b"\x04", 5)[:-1]
        if err:
            raise RuntimeError(err.decode(errors="replace").strip())
        return out

    def put_many(self, items, cb=None):
        """Upload [(remote, bytes)] with few, large raw-paste scripts (much faster than one exec per chunk)."""
        for code, done in put_plan(items):
            self.exec(code, 30)
            if cb:
                cb(done)

    def put(self, remote, data, cb=None):
        self.put_many([(remote, data)], cb)

    def get(self, remote):
        out = self.exec(GET_CODE % remote, 60)
        return bytes.fromhex("".join(out.decode().split()))


def _master(*parts):
    return re.compile("|".join("(?P<%s>%s)" % (n, p) for n, p in parts), re.M)


def _words(s):
    return r"\b(?:%s)\b" % "|".join(s.split())


_NUM = r"\b(?:0[xX][0-9a-fA-F]+|\d+\.?\d*(?:[eE][-+]?\d+)?)\b"
_DQ = r'"(?:\\.|[^"\\\n])*"?'
_SQ = r"'(?:\\.|[^'\\\n])*'?"
_PY_STR = '"""[\\s\\S]*?(?:"""|\\Z)' + "|" + "'''[\\s\\S]*?(?:'''|\\Z)" + "|" + _DQ + "|" + _SQ

PY_KW = ("False None True and as assert async await break class continue def del elif else except finally "
         "for from global if import in is lambda nonlocal not or pass raise return try while with yield")
PY_BI = ("print len range int str float list dict set tuple bytes bytearray open isinstance super enumerate zip map "
         "filter sorted min max sum abs round input type hasattr getattr setattr id repr hex bin ord chr bool self")
CPP_KW = ("if else for while do switch case break continue return goto default sizeof typedef struct class enum "
          "union namespace using template typename public private protected static const constexpr volatile inline "
          "virtual override new delete this nullptr true false try catch throw extern auto operator explicit "
          "friend mutable HIGH LOW INPUT OUTPUT")
CPP_TY = ("void int char float double long short unsigned signed bool byte uint8_t uint16_t uint32_t uint64_t "
          "int8_t int16_t int32_t int64_t size_t String boolean word IPAddress WiFiClient WebServer")

MASTER = {
    "python": _master(("comment", r"#[^\n]*"), ("string", _PY_STR), ("deco", r"@\w+"), ("number", _NUM),
                      ("func", r"(?<=def )\w+|(?<=class )\w+"), ("kw", _words(PY_KW)),
                      ("builtin", _words(PY_BI)), ("call", r"\b[A-Za-z_]\w*(?=\()")),
    "cpp": _master(("comment", r"//[^\n]*|/\*[\s\S]*?(?:\*/|\Z)"), ("string", _DQ + "|" + _SQ),
                   ("pre", r"^[ \t]*#[ \t]*\w+(?:[ \t]*<[^>\n]*>)?"), ("number", _NUM),
                   ("kw", _words(CPP_KW)), ("type", _words(CPP_TY)), ("call", r"\b[A-Za-z_]\w*(?=\s*\()")),
    "ini": _master(("comment", r"^[ \t]*[;#][^\n]*"), ("kw", r"^\[[^\]\n]*\]"),
                   ("func", r"^[ \t]*[\w.\-]+(?=[ \t]*[=:])")),
    "json": _master(("string", _DQ), ("number", _NUM), ("kw", r"\b(?:true|false|null)\b")),
}
HL_TAGS = ["kw", "builtin", "type", "func", "number", "deco", "pre", "string", "comment"]
EXT_LANG = {".py": "python", ".pyi": "python", ".c": "cpp", ".cc": "cpp", ".cpp": "cpp", ".h": "cpp",
            ".hpp": "cpp", ".ino": "cpp", ".ini": "ini", ".cfg": "ini", ".json": "json"}
COMMENT = {"python": "# ", "cpp": "// ", "ini": "; "}

THEMES = {
    "dark": dict(bg="#1e1e1e", fg="#d4d4d4", sel="#264f78", cur="#2a2d2e", gbg="#252526", gfg="#858585",
                 gcur="#c6c6c6", kw="#569cd6", builtin="#4ec9b0", type="#4ec9b0", func="#dcdcaa",
                 number="#b5cea8", deco="#c586c0", pre="#c586c0", string="#ce9178", comment="#6a9955",
                 cbg="#111111", cfg="#dddddd", err="#f48771", warn="#e5c07b", ok="#6fcf97", loc="#7aa2f7"),
    "light": dict(bg="#ffffff", fg="#1f1f1f", sel="#add6ff", cur="#f2f6fb", gbg="#f3f3f3", gfg="#999999",
                  gcur="#333333", kw="#0000ff", builtin="#267f99", type="#267f99", func="#795e26",
                  number="#098658", deco="#af00db", pre="#af00db", string="#a31515", comment="#008000",
                  cbg="#fafafa", cfg="#222222", err="#c62828", warn="#b26a00", ok="#2e7d32", loc="#1a56db"),
}
IGNORE = {".git", ".pio", "__pycache__", "node_modules", ".DS_Store", ".venv", "venv"}
TEXT_EXT = {".py", ".json", ".txt", ".html", ".css", ".js", ".csv", ".cfg", ".ini", ".md", ".mpy", ".toml", ".yaml"}
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
LOC_RX = re.compile(r"^(?P<f>(?:[A-Za-z]:[\\/])?[^:\n]+?):(?P<l>\d+)(?::(?P<c>\d+))?: (?:fatal )?(?:error|warning|note)")
ERR_RX = re.compile(r"\b(error|fatal|failed|traceback|exception)\b", re.I)
WARN_RX = re.compile(r"\bwarning\b", re.I)
WRITE_RX = re.compile(r"Writing at 0x[0-9a-fA-F]+\.*\s*\((\d+)\s*%\)")


def lang_for(name):
    n = (name or "").lower()
    if n.endswith("platformio.ini"):
        return "ini"
    return EXT_LANG.get(os.path.splitext(n)[1], "text")


# ======================================================= progress parsers ==
class PioProgress:
    """Turns PlatformIO output into (percent, text). Build = 0-62%, upload = 70-100%."""

    def __init__(self, est=None):
        self.n, self.est = 0, est or 0

    def feed(self, line):
        s = line.strip()
        if not s:
            return None
        m = WRITE_RX.search(s)
        if m:
            p = int(m.group(1))
            return dict(pct=72 + 28 * p / 100.0, text="Uploading… %d%%" % p, hide=True)
        if s.startswith("Compiling "):
            self.n += 1
            if self.est:
                pct = min(59.0, 60.0 * self.n / self.est)
            else:
                pct = 59.0 * (1 - math.exp(-self.n / 70.0))
            name = os.path.basename(s.split()[-1].replace("\\", "/"))
            tot = "/%d" % self.est if self.est else ""
            return dict(pct=pct, text="Compiling %d%s: %s" % (self.n, tot, name))
        if s.startswith("Linking"):
            return dict(pct=62, text="Linking…")
        if s.startswith(("Retrieving maximum program size", "Checking size")):
            return dict(pct=65, text="Checking size…")
        if s.startswith("Building .pio"):
            return dict(pct=68, text="Creating firmware image…")
        if s.startswith(("Configuring upload protocol", "Looking for upload port", "Auto-detected")):
            return dict(pct=70, text="Connecting to board…")
        if s.startswith("Uploading"):
            return dict(pct=71, text="Uploading…")
        if "Hard resetting" in s:
            return dict(pct=99, text="Resetting board…")
        if "[SUCCESS]" in s:
            return dict(pct=100, text="Done")
        if re.search(r"Downloading|Installing|Unpacking|Tool Manager|Library Manager|Platform Manager", s):
            return dict(indet=True, text="Installing toolchain / libraries (first run is slow)…")
        if s.startswith("Processing"):
            return dict(indet=True, text="Preparing " + s.split()[1])
        return None


class EspProgress:
    def feed(self, line):
        s = line.strip()
        m = WRITE_RX.search(s)
        if m:
            p = int(m.group(1))
            return dict(pct=p, text="Writing flash… %d%%" % p, hide=True)
        if "Erasing flash" in s:
            return dict(indet=True, text="Erasing flash (takes ~30 s)…")
        if "Connecting" in s:
            return dict(indet=True, text="Connecting to chip…")
        return None


# ================================================================ widgets ==
class LineNumbers(tk.Canvas):
    def __init__(self, master, text, font):
        super().__init__(master, width=44, highlightthickness=0, bd=0)
        self.text, self.font, self._pending = text, font, False
        self.fg, self.curfg = "#888", "#ccc"

    def schedule(self):
        if not self._pending:
            self._pending = True
            self.after_idle(self.redraw)

    def redraw(self):
        self._pending = False
        self.delete("all")
        total = int(self.text.index("end-1c").split(".")[0])
        w = self.font.measure("0") * max(3, len(str(total))) + 16
        if int(self.cget("width")) != w:
            self.configure(width=w)
        cur = int(self.text.index("insert").split(".")[0])
        i = self.text.index("@0,0")
        while True:
            d = self.text.dlineinfo(i)
            if d is None:
                break
            ln = int(i.split(".")[0])
            self.create_text(w - 8, d[1], anchor="ne", text=str(ln), font=self.font,
                             fill=self.curfg if ln == cur else self.fg)
            nxt = self.text.index("%s+1line" % i)
            if nxt == i:
                break
            i = nxt


PAIRS = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}


class EditorTab(ttk.Frame):
    def __init__(self, app, path=None, remote=None, content=""):
        super().__init__(app.nb)
        self.app, self.path, self.remote, self.modified = app, path, remote, False
        self.lang = lang_for(path or remote or "")
        self._hl = None
        t = self.text = tk.Text(self, undo=True, maxundo=-1, wrap="word" if app.wrap.get() else "none",
                                font=app.font, bd=0, highlightthickness=0, padx=6, pady=2,
                                tabs=(app.font.measure(" " * 4),))
        self.ln = LineNumbers(self, t, app.font)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=t.yview)
        self.hsb = ttk.Scrollbar(self, orient="horizontal", command=t.xview)
        t.configure(yscrollcommand=self._yscroll, xscrollcommand=self.hsb.set)
        self.ln.grid(row=0, column=0, sticky="ns")
        t.grid(row=0, column=1, sticky="nsew")
        self.vsb.grid(row=0, column=2, sticky="ns")
        self.hsb.grid(row=1, column=1, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)
        t.insert("1.0", content)
        t.edit_reset()
        t.edit_modified(False)
        t.bind("<Return>", self.on_return)
        t.bind("<Tab>", self.on_tab)
        t.bind("<Shift-Tab>", self.on_untab)
        t.bind("<ISO_Left_Tab>", self.on_untab)
        t.bind("<Key>", self.on_key, add="+")
        t.bind("<KeyRelease>", self.on_move)
        t.bind("<ButtonRelease-1>", self.on_move)
        t.bind("<<Modified>>", self.on_modified)
        t.bind("<Configure>", lambda e: self.ln.schedule())
        t.bind("<Control-MouseWheel>", lambda e: (app.zoom(1 if e.delta > 0 else -1), "break")[1])
        t.bind("<Button-3>", app.editor_menu)
        t.bind("<Control-Button-4>", lambda e: (app.zoom(1), "break")[1])
        t.bind("<Control-Button-5>", lambda e: (app.zoom(-1), "break")[1])
        for seq, fn in app.keys.items():
            t.bind(seq, lambda e, f=fn: (f(), "break")[1])
        self.apply_theme(app.th)
        self.highlight()

    # ---- theme / highlight
    def apply_theme(self, th):
        t = self.text
        t.configure(bg=th["bg"], fg=th["fg"], insertbackground=th["fg"], selectbackground=th["sel"],
                    selectforeground=th["fg"], inactiveselectbackground=th["sel"])
        t.tag_configure("curline", background=th["cur"])
        for tag in HL_TAGS:
            t.tag_configure(tag, foreground=th[tag])
        t.tag_configure("found", background="#6b5b00")
        t.tag_lower("curline")
        t.tag_raise("sel")
        self.ln.configure(bg=th["gbg"])
        self.ln.fg, self.ln.curfg = th["gfg"], th["gcur"]
        self.ln.schedule()

    def schedule_highlight(self):
        if self._hl:
            self.after_cancel(self._hl)
        self._hl = self.after(120, self.highlight)

    def highlight(self):
        self._hl = None
        t = self.text
        rx = MASTER.get(self.lang)
        for tag in HL_TAGS:
            t.tag_remove(tag, "1.0", "end")
        if not rx:
            return
        total = int(t.index("end-1c").split(".")[0])
        first, last = 1, total
        if total > 3000:  # large file: only the visible window plus a margin
            first = max(1, int(t.index("@0,0").split(".")[0]) - 300)
            last = min(total, int(t.index("@0,%d" % (t.winfo_height() or 800)).split(".")[0]) + 300)
        src = t.get("%d.0" % first, "%d.0 lineend" % last)
        if len(src) > 600000:
            return
        starts = [0] + [m.end() for m in re.finditer("\n", src)]

        def pos(o):
            i = bisect.bisect_right(starts, o) - 1
            return "%d.%d" % (i + first, o - starts[i])
        for m in rx.finditer(src):
            g = m.lastgroup
            if g and m.end() > m.start():
                t.tag_add("func" if g == "call" else g, pos(m.start()), pos(m.end()))

    def get_text(self):
        return self.text.get("1.0", "end-1c")

    def set_lang(self, name):
        self.lang = lang_for(name)
        self.highlight()

    # ---- events
    def _yscroll(self, a, b):
        self.vsb.set(a, b)
        self.ln.schedule()
        if int(self.text.index("end-1c").split(".")[0]) > 3000:
            self.schedule_highlight()

    def on_modified(self, e=None):
        if self.text.edit_modified():
            if not self.modified:
                self.modified = True
                self.app.update_tab_title(self)
            self.text.edit_modified(False)
            self.schedule_highlight()
            self.ln.schedule()

    def on_move(self, e=None):
        t = self.text
        t.tag_remove("curline", "1.0", "end")
        t.tag_add("curline", "insert linestart", "insert lineend+1c")
        line, col = t.index("insert").split(".")
        self.app.status_cursor(int(line), int(col) + 1, self.lang)
        self.ln.schedule()

    def sel_lines(self):
        t = self.text
        if t.tag_ranges("sel"):
            a, b = int(t.index("sel.first").split(".")[0]), t.index("sel.last")
            bl, bc = b.split(".")
            return a, int(bl) - (1 if bc == "0" and int(bl) > a else 0)
        n = int(t.index("insert").split(".")[0])
        return n, n

    def on_return(self, e):
        t = self.text
        if t.tag_ranges("sel"):
            t.delete("sel.first", "sel.last")
        before = t.get("insert linestart", "insert")
        after = t.get("insert", "insert lineend")
        indent = re.match(r"[ \t]*", before).group()
        s, extra = before.rstrip(), ""
        if (self.lang == "python" and s.endswith(":")) or (self.lang == "cpp" and s.endswith("{")):
            extra = "    "
        if self.lang == "cpp" and s.endswith("{") and after.lstrip().startswith("}"):
            t.insert("insert", "\n" + indent + extra + "\n" + indent)
            t.mark_set("insert", "insert-1l lineend")
        else:
            t.insert("insert", "\n" + indent + extra)
        t.see("insert")
        return "break"

    def on_tab(self, e):
        t = self.text
        if t.tag_ranges("sel") and t.index("sel.first").split(".")[0] != t.index("sel.last").split(".")[0]:
            a, b = self.sel_lines()
            for n in range(a, b + 1):
                t.insert("%d.0" % n, "    ")
        else:
            if t.tag_ranges("sel"):
                t.delete("sel.first", "sel.last")
            col = int(t.index("insert").split(".")[1])
            t.insert("insert", " " * (4 - col % 4))
        return "break"

    def on_untab(self, e):
        t = self.text
        a, b = self.sel_lines()
        for n in range(a, b + 1):
            line = t.get("%d.0" % n, "%d.0 lineend" % n)
            k = 0
            while k < 4 and k < len(line) and line[k] == " ":
                k += 1
            if k == 0 and line.startswith("\t"):
                k = 1
            if k:
                t.delete("%d.0" % n, "%d.%d" % (n, k))
        return "break"

    def on_key(self, e):
        ch = e.char
        if not ch or len(ch) != 1 or (e.state & 0x4) or ch not in "()[]{}\"'":
            return None
        t = self.text
        nxt = t.get("insert", "insert+1c")
        if ch in ")]}\"'" and nxt == ch:
            t.mark_set("insert", "insert+1c")
            return "break"
        if ch in ")]}":
            return None
        if t.tag_ranges("sel"):
            s = t.get("sel.first", "sel.last")
            t.delete("sel.first", "sel.last")
            t.insert("insert", ch + s + PAIRS[ch])
            return "break"
        prev = t.get("insert-1c", "insert") if t.index("insert") != "1.0" else ""
        if ch in "\"'" and (prev.isalnum() or prev in "\"'"):
            return None
        if nxt and not nxt.isspace() and nxt not in ")]}":
            return None
        t.insert("insert", ch + PAIRS[ch])
        t.mark_set("insert", "insert-1c")
        return "break"

    # ---- edit commands
    def toggle_comment(self):
        pre = COMMENT.get(self.lang)
        if not pre:
            return
        t = self.text
        a, b = self.sel_lines()
        lines = [t.get("%d.0" % n, "%d.0 lineend" % n) for n in range(a, b + 1)]
        body = [l for l in lines if l.strip()]
        unc = body and all(l.lstrip().startswith(pre.strip()) for l in body)
        for n, l in zip(range(a, b + 1), lines):
            if not l.strip():
                continue
            ind = len(l) - len(l.lstrip())
            if unc:
                rest = l[ind:]
                k = len(pre) if rest.startswith(pre) else len(pre.strip())
                t.delete("%d.%d" % (n, ind), "%d.%d" % (n, ind + k))
            else:
                t.insert("%d.%d" % (n, ind), pre)

    def duplicate_line(self):
        t = self.text
        a, b = self.sel_lines()
        block = t.get("%d.0" % a, "%d.0 lineend" % b)
        t.insert("%d.0 lineend" % b, "\n" + block)

    def delete_line(self):
        a, b = self.sel_lines()
        self.text.delete("%d.0" % a, "%d.0 lineend+1c" % b)

    def move_line(self, d):
        t = self.text
        a, b = self.sel_lines()
        lines = self.get_text().split("\n")
        if (d < 0 and a == 1) or (d > 0 and b >= len(lines)):
            return
        blk = lines[a - 1:b]
        del lines[a - 1:b]
        na = a - 1 + d
        lines[na:na] = blk
        t.edit_separator()
        t.delete("1.0", "end-1c")
        t.insert("1.0", "\n".join(lines))
        t.edit_separator()
        t.mark_set("insert", "%d.0" % (na + 1))
        t.see("insert")

    def goto(self, line, col=0):
        t = self.text
        t.mark_set("insert", "%d.%d" % (line, max(0, col)))
        t.tag_remove("sel", "1.0", "end")
        t.tag_add("sel", "insert linestart", "insert lineend")
        t.see("insert")
        t.focus_set()
        self.on_move()

    def find(self, pat, forward=True, case=False, regex=False):
        t = self.text
        if not pat:
            return False
        sel = t.tag_ranges("sel")
        start = t.index("sel.last" if forward else "sel.first") if sel else t.index("insert")
        cnt = tk.IntVar()
        kw = dict(nocase=not case, regexp=regex, count=cnt)
        kw["forwards" if forward else "backwards"] = True
        try:
            idx = t.search(pat, start, "end" if forward else "1.0", **kw)
            if not idx:
                idx = t.search(pat, "1.0" if forward else "end", "end" if forward else "1.0", **kw)
        except tk.TclError:
            return False
        if not idx:
            return False
        end = "%s+%dc" % (idx, max(cnt.get(), 0))
        t.tag_remove("sel", "1.0", "end")
        t.tag_add("sel", idx, end)
        t.mark_set("insert", end if forward else idx)
        t.see(idx)
        self.on_move()
        return True

    def replace_all(self, pat, rep, case=False, regex=False):
        if not pat:
            return 0
        flags = 0 if case else re.I
        try:
            rx = re.compile(pat if regex else re.escape(pat), flags)
            src = self.get_text()
            new, n = rx.subn(rep if regex else (lambda m: rep), src)
        except re.error:
            return 0
        if n:
            t = self.text
            line = t.index("insert")
            t.edit_separator()
            t.delete("1.0", "end-1c")
            t.insert("1.0", new)
            t.edit_separator()
            t.mark_set("insert", line)
        return n


class FindDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Find / Replace")
        self.resizable(False, False)
        self.transient(app)
        self.fv, self.rv = tk.StringVar(), tk.StringVar()
        self.case, self.rx = tk.BooleanVar(), tk.BooleanVar()
        f = ttk.Frame(self, padding=10)
        f.pack()
        ttk.Label(f, text="Find").grid(row=0, column=0, sticky="w")
        self.fe = ttk.Entry(f, textvariable=self.fv, width=34)
        self.fe.grid(row=0, column=1, columnspan=3, pady=2)
        ttk.Label(f, text="Replace").grid(row=1, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.rv, width=34).grid(row=1, column=1, columnspan=3, pady=2)
        ttk.Checkbutton(f, text="Match case", variable=self.case).grid(row=2, column=1, sticky="w")
        ttk.Checkbutton(f, text="Regex", variable=self.rx).grid(row=2, column=2, sticky="w")
        self.msg = ttk.Label(f, text="")
        self.msg.grid(row=2, column=3, sticky="e")
        b = ttk.Frame(f)
        b.grid(row=3, column=0, columnspan=4, pady=(8, 0))
        for txt, c in [("◀ Prev", lambda: self.go(False)), ("Next ▶", lambda: self.go(True)),
                       ("Replace", self.replace), ("Replace all", self.replace_all)]:
            ttk.Button(b, text=txt, command=c).pack(side="left", padx=2)
        self.fe.bind("<Return>", lambda e: self.go(True))
        self.bind("<Escape>", lambda e: self.withdraw())
        self.protocol("WM_DELETE_WINDOW", self.withdraw)

    def tab(self):
        return self.app.cur_tab()

    def go(self, fwd):
        t = self.tab()
        if t:
            ok = t.find(self.fv.get(), fwd, self.case.get(), self.rx.get())
            self.msg.config(text="" if ok else "not found")

    def replace(self):
        t = self.tab()
        if not t:
            return
        tx = t.text
        if tx.tag_ranges("sel"):
            cur = tx.get("sel.first", "sel.last")
            pat = self.fv.get()
            hit = re.fullmatch(pat if self.rx.get() else re.escape(pat), cur, 0 if self.case.get() else re.I) \
                if pat else None
            if hit:
                tx.delete("sel.first", "sel.last")
                tx.insert("insert", hit.expand(self.rv.get()) if self.rx.get() else self.rv.get())
        self.go(True)

    def replace_all(self):
        t = self.tab()
        if t:
            n = t.replace_all(self.fv.get(), self.rv.get(), self.case.get(), self.rx.get())
            self.msg.config(text="%d replaced" % n)

    def show(self):
        t = self.tab()
        if t and t.text.tag_ranges("sel"):
            s = t.text.get("sel.first", "sel.last")
            if "\n" not in s:
                self.fv.set(s)
        self.deiconify()
        self.lift()
        self.fe.focus_set()
        self.fe.selection_range(0, "end")


# ==================================================================== app ==
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        UI["scale"] = max(1.0, float(self.tk.call("tk", "scaling")) * 72 / 96)
        self.cfg = load_cfg()
        self.title(APP_NAME)
        self.geometry(self.cfg.get("geometry", "1380x860"))
        self.b = Board()
        self.q = queue.Queue()
        self.ports, self.keys = {}, {}
        self.proc, self.stopped, self.busy, self.t0 = None, False, False, 0.0
        self.last_out, self.linebuf = collections.deque(maxlen=400), ""
        self.project, self.is_pio = None, False
        self.theme = self.cfg.get("theme", "dark")
        self.th = THEMES[self.theme]
        fams = set(tkfont.families())
        fam = next((f for f in ("Cascadia Mono", "Consolas", "Menlo", "JetBrains Mono", "Ubuntu Mono", "DejaVu Sans Mono", "Liberation Mono", "Noto Sans Mono", "Courier New") if f in fams),
                   "TkFixedFont")
        self.font = tkfont.Font(family=fam, size=self.cfg.get("font", 11))
        self.wrap = tk.BooleanVar(value=self.cfg.get("wrap", False))
        self.autoup = tk.BooleanVar(value=self.cfg.get("autoupload", True))
        self.board_kinds = {}
        self.fdlg = None
        self.hist, self.hidx = [], 0
        self.build_menu()
        self.build_ui()
        for seq, fn in self.keys.items():
            self.bind_all(seq, lambda e, f=fn: (f(), "break")[1])
        self.protocol("WM_DELETE_WINDOW", self.on_exit)
        self.refresh_ports()
        self.apply_theme()
        proj = self.cfg.get("last_project")
        if proj and os.path.isdir(proj):
            self.open_project(proj)
        if not self.tabs():
            self.new_tab(SAMPLE_PY)
        self.after(30, self.pump)
        self.after(200, self.banner)
        threading.Thread(target=self.monitor, daemon=True).start()

    # ------------------------------------------------------------ menus ----
    def add(self, menu, label, fn, seq=None, acc=""):
        menu.add_command(label=label, command=fn, accelerator=acc)
        if seq:
            self.keys[seq] = fn

    def build_menu(self):
        mb = tk.Menu(self)
        self.config(menu=mb)
        m = tk.Menu(mb, tearoff=0)
        mb.add_cascade(label="File", menu=m)
        self.add(m, "New file", lambda: self.new_tab(""), "<Control-n>", "Ctrl+N")
        self.add(m, "New sketch (Arduino C++)", self.new_sketch, "<Control-N>", "Ctrl+Shift+N")
        self.add(m, "Open file…", self.open_dialog, "<Control-o>", "Ctrl+O")
        self.add(m, "Open project folder…", self.open_project_dialog, "<Control-O>", "Ctrl+Shift+O")
        self.recent_menu = tk.Menu(m, tearoff=0, postcommand=self.fill_recent)
        m.add_cascade(label="Recent projects", menu=self.recent_menu)
        self.add(m, "New PlatformIO project (ESP32-S3 N16R8)…", self.new_pio_project)
        self.add(m, "Clone from GitHub…", self.clone_repo)
        m.add_separator()
        self.add(m, "Save", self.save_current, "<Control-s>", "Ctrl+S")
        self.add(m, "Save as…", lambda: self.save_tab(self.cur_tab(), True))
        self.add(m, "Save all", self.save_all, "<Control-S>", "Ctrl+Shift+S")
        self.add(m, "Close tab", lambda: self.close_tab(self.cur_tab()), "<Control-w>", "Ctrl+W")
        m.add_separator()
        self.add(m, "Exit", self.on_exit)

        m = tk.Menu(mb, tearoff=0)
        mb.add_cascade(label="Edit", menu=m)
        self.add(m, "Undo", lambda: self.tcmd("edit_undo"), None, "Ctrl+Z")
        self.add(m, "Redo", lambda: self.tcmd("edit_redo"), None, "Ctrl+Y")
        m.add_separator()
        self.add(m, "Cut", lambda: self.clip_event("<<Cut>>"), None, "Ctrl+X")
        self.add(m, "Copy", lambda: self.clip_event("<<Copy>>"), None, "Ctrl+C")
        self.add(m, "Paste", lambda: self.clip_event("<<Paste>>"), None, "Ctrl+V")
        self.add(m, "Select all", self.select_all, "<Control-a>", "Ctrl+A")
        self.add(m, "Copy all code", self.copy_all, "<Control-C>", "Ctrl+Shift+C")
        m.add_separator()
        self.add(m, "Find…", lambda: self.show_find(), "<Control-f>", "Ctrl+F")
        self.add(m, "Replace…", lambda: self.show_find(), "<Control-h>", "Ctrl+H")
        self.add(m, "Find in files…", self.find_in_files, "<Control-F>", "Ctrl+Shift+F")
        self.add(m, "Go to line…", self.goto_line, "<Control-g>", "Ctrl+G")
        m.add_separator()
        self.add(m, "Toggle comment", lambda: self.tedit("toggle_comment"), "<Control-slash>", "Ctrl+/")
        self.add(m, "Duplicate line", lambda: self.tedit("duplicate_line"), "<Control-d>", "Ctrl+D")
        self.add(m, "Delete line", lambda: self.tedit("delete_line"), "<Control-K>", "Ctrl+Shift+K")
        self.add(m, "Move line up", lambda: self.tedit("move_line", -1), "<Alt-Up>", "Alt+Up")
        self.add(m, "Move line down", lambda: self.tedit("move_line", 1), "<Alt-Down>", "Alt+Down")

        m = tk.Menu(mb, tearoff=0)
        mb.add_cascade(label="Run", menu=m)
        self.add(m, "▶ Run (Python → board RAM / C++ → build+upload+monitor)", self.run_current, "<F5>", "F5")
        self.add(m, "■ Stop", self.stop, "<Shift-F5>", "Shift+F5")
        m.add_separator()
        self.add(m, "🔨 Build (PlatformIO)", lambda: self.pio_run("build"), "<F7>", "F7")
        self.add(m, "⬆ Upload (PlatformIO)", lambda: self.pio_run("upload"), "<F8>", "F8")
        self.add(m, "Build + Upload + Monitor", lambda: self.pio_run("upload", True), "<F9>", "F9")
        self.add(m, "🧹 Clean build", lambda: self.pio_run("clean"))
        self.add(m, "Adapt project for the selected chip", self.adapt_chip)
        m.add_separator()
        self.add(m, "Save current file to board", self.save_to_board, "<Control-b>", "Ctrl+B")
        self.add(m, "Deploy as main.py + reboot", self.deploy, "<F6>", "F6")
        self.add(m, "Sync project folder → board", self.sync_project, "<F10>", "F10")
        m.add_checkbutton(label="Auto-upload to board when saving", variable=self.autoup)

        m = tk.Menu(mb, tearoff=0)
        mb.add_cascade(label="Board", menu=m)
        self.add(m, "Connect / Disconnect", self.toggle_connect, "<Control-m>", "Ctrl+M")
        self.add(m, "Soft reboot", self.soft_reboot)
        self.add(m, "Refresh ports", self.refresh_ports)
        m.add_separator()
        self.add(m, "Install MicroPython (built-in)", self.install_builtin)
        self.add(m, "Erase flash", self.erase)
        self.add(m, "Chip info", self.chip_info)
        self.add(m, "Install / update PlatformIO", self.install_pio)

        m = tk.Menu(mb, tearoff=0)
        mb.add_cascade(label="View", menu=m)
        self.add(m, "Zoom in", lambda: self.zoom(1), "<Control-equal>", "Ctrl +")
        self.add(m, "Zoom out", lambda: self.zoom(-1), "<Control-minus>", "Ctrl -")
        self.add(m, "Toggle dark / light theme", self.toggle_theme)
        m.add_checkbutton(label="Word wrap", variable=self.wrap, command=self.apply_wrap)
        self.add(m, "Clear console", self.clear_console, "<Control-l>", "Ctrl+L")

        m = tk.Menu(mb, tearoff=0)
        mb.add_cascade(label="Help", menu=m)
        self.add(m, "Shortcuts & tips", self.show_help)
        self.add(m, "About / License", self.show_about)

    def fill_recent(self):
        self.recent_menu.delete(0, "end")
        for p in self.cfg.get("recent", []):
            self.recent_menu.add_command(label=p, command=lambda p=p: self.open_project(p))

    # --------------------------------------------------------------- UI ----
    def build_ui(self):
        tb = ttk.Frame(self, padding=(6, 4))
        tb.pack(fill="x")
        self.port_var = tk.StringVar()
        self.port_cb = ttk.Combobox(tb, textvariable=self.port_var, width=34, state="readonly")
        self.port_cb.pack(side="left")
        ttk.Button(tb, text="⟳", width=3, command=self.refresh_ports).pack(side="left", padx=2)
        self.baud_var = tk.StringVar(value="115200")
        ttk.Combobox(tb, textvariable=self.baud_var, width=8,
                     values=["9600", "57600", "115200", "230400", "460800", "921600"]).pack(side="left")
        self.conn_btn = ttk.Button(tb, text="Connect", command=self.toggle_connect)
        self.conn_btn.pack(side="left", padx=4)
        ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=6)
        for t, c in [("▶ Run", self.run_current), ("🔨 Build", lambda: self.pio_run("build")),
                     ("⬆ Upload", lambda: self.pio_run("upload")), ("■ Stop", self.stop)]:
            ttk.Button(tb, text=t, command=c).pack(side="left", padx=2)
        ttk.Label(tb, text="  Env:").pack(side="left")
        self.env_var = tk.StringVar()
        self.env_cb = ttk.Combobox(tb, textvariable=self.env_var, width=22, state="readonly")
        self.env_cb.pack(side="left")
        self.env_cb.bind("<<ComboboxSelected>>", lambda e: self.sync_baud())
        ttk.Label(tb, text="  Chip:").pack(side="left")
        self.chip_names = {"auto": "auto"}
        self.chip_names.update({CHIPS[k]["name"]: k for k in CHIP_ORDER})
        c0 = self.cfg.get("chip", DEFAULT_CHIP)
        self.chip_var = tk.StringVar(value=CHIPS[c0]["name"] if c0 in CHIPS else "auto")
        ttk.Combobox(tb, textvariable=self.chip_var, width=10, state="readonly",
                     values=list(self.chip_names)).pack(side="left")
        self.theme_btn = ttk.Button(tb, text="◐", width=3, command=self.toggle_theme)
        self.theme_btn.pack(side="right")

        sb = ttk.Frame(self)
        sb.pack(side="bottom", fill="x")
        self.st_l = ttk.Label(sb, text="Ready", padding=(6, 1))
        self.st_l.pack(side="left")
        self.st_r = ttk.Label(sb, text="Disconnected", padding=(6, 1))
        self.st_r.pack(side="right")
        pf = ttk.Frame(self, padding=(6, 2))
        pf.pack(side="bottom", fill="x")
        self.pl = ttk.Label(pf, text="Idle", width=52, anchor="w")
        self.pl.pack(side="left")
        self.pvar = tk.DoubleVar(value=0)
        self.pbar = ttk.Progressbar(pf, variable=self.pvar, maximum=100, mode="determinate")
        self.pbar.pack(side="left", fill="x", expand=True, padx=6)
        self.ptime = ttk.Label(pf, text="", width=8, anchor="e")
        self.ptime.pack(side="left")

        pw = ttk.PanedWindow(self, orient="horizontal")
        pw.pack(fill="both", expand=True)
        self.left = ttk.Notebook(pw)
        pw.add(self.left, weight=1)
        rp = ttk.PanedWindow(pw, orient="vertical")
        pw.add(rp, weight=4)
        self.nb = ttk.Notebook(rp)
        rp.add(self.nb, weight=4)
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.on_tab_changed())
        self.nb.bind("<Button-2>", self.tab_click_close)
        self.nb.bind("<Button-3>", self.tab_menu)
        self.bot = ttk.Notebook(rp)
        rp.add(self.bot, weight=2)
        cf = ttk.Frame(self.bot)
        self.bot.add(cf, text="Console")
        self.build_problems_panel()
        self.console = tk.Text(cf, height=10, font=self.font, state="disabled", bd=0, highlightthickness=0, wrap="char")
        csb = ttk.Scrollbar(cf, command=self.console.yview)
        self.console.configure(yscrollcommand=csb.set)
        inp = ttk.Frame(cf)
        inp.pack(side="bottom", fill="x")
        csb.pack(side="right", fill="y")
        self.console.pack(fill="both", expand=True)
        self.cmd = ttk.Entry(inp)
        self.cmd.pack(side="left", fill="x", expand=True)
        self.cmd.bind("<Return>", lambda e: self.send_line())
        self.cmd.bind("<Up>", lambda e: self.hist_nav(-1))
        self.cmd.bind("<Down>", lambda e: self.hist_nav(1))
        self.eol = tk.StringVar(value="\\r\\n")
        ttk.Combobox(inp, textvariable=self.eol, width=5, values=["\\r\\n", "\\n", "\\r", "none"],
                     state="readonly").pack(side="left")
        ttk.Button(inp, text="Send", command=self.send_line).pack(side="left")
        ttk.Button(inp, text="Clear", command=self.clear_console).pack(side="left")
        self.console.bind("<Button-3>", self.console_menu)
        self.console.tag_bind("loc", "<Button-1>", self.on_loc_click)
        self.console.tag_bind("loc", "<Enter>", lambda e: self.console.configure(cursor="hand2"))
        self.console.tag_bind("loc", "<Leave>", lambda e: self.console.configure(cursor=""))
        self.build_project_panel()
        self.build_board_panel()
        self.build_fw_panel()

    def build_project_panel(self):
        f = ttk.Frame(self.left)
        self.left.add(f, text="Project")
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        for t, c in [("Open…", self.open_project_dialog), ("New file", self.p_new_file),
                     ("New folder", self.p_new_folder), ("⟳", self.p_refresh)]:
            ttk.Button(bar, text=t, command=c, width=0 if len(t) > 2 else 3).pack(side="left", padx=1, pady=2)
        self.plabel = ttk.Label(f, text="No project open", padding=(4, 0))
        self.plabel.pack(fill="x")
        self.ptree = ttk.Treeview(f, show="tree", selectmode="browse")
        self.ptree.pack(fill="both", expand=True)
        self.ptree.bind("<Double-1>", lambda e: self.p_open())
        self.ptree.bind("<<TreeviewOpen>>", self.p_expand)
        self.ptree.bind("<Button-3>", self.p_menu)
        self.pmenu = tk.Menu(self, tearoff=0)
        for t, c in [("Open", self.p_open), ("New file…", self.p_new_file), ("New folder…", self.p_new_folder),
                     ("Rename…", self.p_rename), ("Delete", self.p_delete),
                     ("Upload to board", self.p_upload), ("Refresh", self.p_refresh)]:
            self.pmenu.add_command(label=t, command=c)

    def build_board_panel(self):
        f = ttk.Frame(self.left)
        self.left.add(f, text="Board")
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        for t, c in [("⟳", lambda: self.bg(self._refresh_board)), ("Upload…", self.upload),
                     ("Download", self.download), ("New dir", self.mkdir), ("Delete", self.delete)]:
            ttk.Button(bar, text=t, command=c, width=0 if len(t) > 2 else 3).pack(side="left", padx=1, pady=2)
        ttk.Button(f, text="Sync project folder → board", command=self.sync_project).pack(fill="x", padx=2)
        self.btree = ttk.Treeview(f, columns=("size",), show="tree", selectmode="browse")
        self.btree.column("#0", width=170)
        self.btree.column("size", width=60, anchor="e")
        self.btree.pack(fill="both", expand=True)
        self.btree.bind("<Double-1>", lambda e: self.open_board_file())

    def build_fw_panel(self):
        f = ttk.Frame(self.left, padding=8)
        self.left.add(f, text="Firmware")
        ttk.Button(f, text="⚡ One-click install MicroPython", command=self.install_builtin).pack(fill="x", pady=2)
        ttk.Button(f, text="Erase flash", command=self.erase).pack(fill="x", pady=2)
        ttk.Button(f, text="Chip info", command=self.chip_info).pack(fill="x", pady=2)
        ttk.Separator(f).pack(fill="x", pady=6)
        ttk.Label(f, text="Flash any .bin").pack(anchor="w")
        self.fw_var, self.off_var, self.fwbaud = tk.StringVar(), tk.StringVar(value="0x0"), tk.StringVar(value="921600")
        ttk.Entry(f, textvariable=self.fw_var).pack(fill="x")
        ttk.Button(f, text="Browse…", command=lambda: self.fw_var.set(
            filedialog.askopenfilename(filetypes=[("Binary", "*.bin"), ("All", "*.*")]) or self.fw_var.get())).pack(fill="x")
        r = ttk.Frame(f)
        r.pack(fill="x", pady=4)
        ttk.Label(r, text="Offset").pack(side="left")
        ttk.Entry(r, textvariable=self.off_var, width=8).pack(side="left", padx=4)
        ttk.Label(r, text="Baud").pack(side="left")
        ttk.Combobox(r, textvariable=self.fwbaud, width=8, values=["115200", "460800", "921600", "1500000"]).pack(side="left")
        ttk.Button(f, text="Flash .bin", command=self.flash).pack(fill="x", pady=2)
        ttk.Label(f, wraplength=260, justify="left", text=(
            "If the port is not found: hold BOOT, tap RESET, release BOOT.\n"
            "Flashing disconnects the console; it reconnects after the one-click install.")).pack(anchor="w", pady=8)

    # ---------------------------------------------------------- theming ----
    def apply_theme(self):
        th = self.th = THEMES[self.theme]
        c = self.console
        c.configure(bg=th["cbg"], fg=th["cfg"], insertbackground=th["cfg"], selectbackground=th["sel"])
        for tag, key in (("err", "err"), ("warn", "warn"), ("ok", "ok"), ("loc", "loc")):
            c.tag_configure(tag, foreground=th[key])
        c.tag_configure("loc", underline=True)
        c.tag_raise("sel")
        for t in self.tabs():
            t.apply_theme(th)

    def toggle_theme(self):
        self.theme = "light" if self.theme == "dark" else "dark"
        self.apply_theme()

    def apply_wrap(self):
        for t in self.tabs():
            t.text.configure(wrap="word" if self.wrap.get() else "none")

    def zoom(self, d):
        self.font.configure(size=max(7, min(32, self.font.cget("size") + d)))
        for t in self.tabs():
            t.text.configure(tabs=(self.font.measure(" " * 4),))
            t.ln.schedule()

    # ------------------------------------------------------------- tabs ----
    def tabs(self):
        return [self.nb.nametowidget(t) for t in self.nb.tabs()]

    def cur_tab(self):
        s = self.nb.select()
        return self.nb.nametowidget(s) if s else None

    def tab_name(self, tab):
        n = os.path.basename(tab.path) if tab.path else (tab.remote.rsplit("/", 1)[-1] + " ⇄" if tab.remote else "untitled")
        return n + (" ●" if tab.modified else "")

    def update_tab_title(self, tab):
        try:
            self.nb.tab(tab, text=self.tab_name(tab))
        except tk.TclError:
            return
        self.on_tab_changed()

    def add_tab(self, tab):
        self.nb.add(tab, text=self.tab_name(tab))
        self.nb.select(tab)
        tab.text.focus_set()
        tab.on_move()
        return tab

    def new_tab(self, content=""):
        return self.add_tab(EditorTab(self, None, None, content))

    def on_tab_changed(self):
        t = self.cur_tab()
        what = (t.path or t.remote or "untitled") if t else ""
        self.title(APP_NAME + " — %s%s" % (os.path.basename(self.project) + " · " if self.project else "", what))
        if t:
            t.on_move()

    def clip_event(self, ev):
        w = self.focus_get() or (self.cur_tab().text if self.cur_tab() else None)
        if w is not None:
            w.event_generate(ev)

    def select_all(self):
        """Ctrl+A: select everything in whatever has focus (Tk on Linux would jump to line start instead)."""
        w = self.focus_get()
        if w is None:
            t = self.cur_tab()
            w = t.text if t else None
        if isinstance(w, tk.Text):
            w.tag_add("sel", "1.0", "end-1c")
        elif isinstance(w, (tk.Entry, ttk.Entry, ttk.Combobox)):
            w.selection_range(0, "end")
            w.icursor("end")
        elif isinstance(w, tk.Listbox):
            w.selection_set(0, "end")

    def copy_all(self):
        """Copy the whole file in the current editor tab to the clipboard."""
        t = self.cur_tab()
        if not t:
            return self.log("⚠ No file open")
        txt = t.get_text()
        self.clipboard_clear()
        self.clipboard_append(txt)
        self.update()  # lets a clipboard manager keep it after the app closes
        self.log("✔ Copied the whole file (%d lines, %d characters) to the clipboard" % (txt.count("\n") + 1, len(txt)))

    def copy_console(self):
        txt = self.console.get("1.0", "end-1c")
        self.clipboard_clear()
        self.clipboard_append(txt)
        self.update()
        self.log("✔ Copied the console output to the clipboard")

    def editor_menu(self, e):
        m = tk.Menu(self, tearoff=0)
        for label, ev in (("Cut", "<<Cut>>"), ("Copy", "<<Copy>>"), ("Paste", "<<Paste>>")):
            m.add_command(label=label, command=lambda ev=ev, w=e.widget: w.event_generate(ev))
        m.add_separator()
        m.add_command(label="Select all", command=self.select_all, accelerator="Ctrl+A")
        m.add_command(label="Copy all code", command=self.copy_all, accelerator="Ctrl+Shift+C")
        m.tk_popup(e.x_root, e.y_root)
        return "break"

    def console_menu(self, e):
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Copy", command=lambda: self.console.event_generate("<<Copy>>"))
        m.add_command(label="Select all", command=lambda: self.console.tag_add("sel", "1.0", "end-1c"))
        m.add_command(label="Copy all output", command=self.copy_console)
        m.add_separator()
        m.add_command(label="Clear", command=self.clear_console)
        m.tk_popup(e.x_root, e.y_root)
        return "break"

    def tcmd(self, name):
        t = self.cur_tab()
        if t:
            try:
                getattr(t.text, name)()
            except tk.TclError:
                pass

    def tedit(self, name, *a):
        t = self.cur_tab()
        if t:
            getattr(t, name)(*a)

    def tab_click_close(self, e):
        try:
            self.close_tab(self.nb.nametowidget(self.nb.tabs()[self.nb.index("@%d,%d" % (e.x, e.y))]))
        except Exception:
            pass

    def tab_menu(self, e):
        try:
            i = self.nb.index("@%d,%d" % (e.x, e.y))
        except tk.TclError:
            return
        tab = self.nb.nametowidget(self.nb.tabs()[i])
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Close", command=lambda: self.close_tab(tab))
        m.add_command(label="Close others", command=lambda: [self.close_tab(x) for x in self.tabs() if x is not tab])
        m.add_command(label="Save", command=lambda: self.save_tab(tab))
        m.tk_popup(e.x_root, e.y_root)

    def close_tab(self, tab):
        if tab is None:
            return False
        if tab.modified:
            r = messagebox.askyesnocancel("Unsaved changes", "Save changes to %s?" % self.tab_name(tab).replace(" ●", ""))
            if r is None:
                return False
            if r and not self.save_tab(tab):
                return False
        self.nb.forget(tab)
        tab.destroy()
        return True

    def open_dialog(self):
        for p in filedialog.askopenfilenames(title="Open file"):
            self.open_file(p)

    def open_file(self, path, line=None):
        path = os.path.abspath(path)
        for t in self.tabs():
            if t.path and os.path.normcase(t.path) == os.path.normcase(path):
                self.nb.select(t)
                if line:
                    t.goto(line)
                return t
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as e:
            return self.log("❌ %s" % e)
        if b"\0" in data[:4096]:
            return self.log("⚠ %s looks like a binary file" % os.path.basename(path))
        if len(data) > 3_000_000:
            return self.log("⚠ File too large for the editor")
        try:
            txt = data.decode("utf-8")
        except UnicodeDecodeError:
            txt = data.decode("latin-1")
        tab = self.add_tab(EditorTab(self, path, None, txt.replace("\r\n", "\n")))
        if line:
            tab.goto(line)
        return tab

    def open_remote_tab(self, remote, text):
        for t in self.tabs():
            if t.remote == remote and not t.path:
                self.nb.select(t)
                return
        self.add_tab(EditorTab(self, None, remote, text))

    def save_tab(self, tab, ask=False, upload=None):
        if tab is None:
            return False
        if (tab.path is None and tab.remote is None) or ask:
            p = filedialog.asksaveasfilename(initialfile=os.path.basename(tab.path or "main.py"),
                                             initialdir=self.project or None)
            if not p:
                return False
            tab.path = p
            tab.set_lang(p)
        if tab.path:
            try:
                with open(tab.path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(tab.get_text())
            except OSError as e:
                self.log("❌ %s" % e)
                return False
            self.log("✔ Saved %s" % tab.path)
        tab.modified = False
        self.update_tab_title(tab)
        if tab.remote and self.b.connected and (upload or (upload is None and (self.autoup.get() or not tab.path))):
            self.upload_tab(tab, tab.remote)
        return True

    def save_current(self):
        self.save_tab(self.cur_tab())

    def save_all(self):
        for t in self.tabs():
            if t.modified and (t.path or t.remote):
                self.save_tab(t)

    # ------------------------------------------------------ edit dialogs ----
    def show_find(self):
        if self.fdlg is None or not self.fdlg.winfo_exists():
            self.fdlg = FindDialog(self)
        self.fdlg.show()

    def goto_line(self):
        t = self.cur_tab()
        if t:
            n = simpledialog.askinteger("Go to line", "Line number:", parent=self)
            if n:
                t.goto(n)

    def find_in_files(self):
        if not self.project:
            return self.log("⚠ Open a project folder first")
        d = tk.Toplevel(self)
        d.title("Find in files")
        d.geometry("760x420")
        v = tk.StringVar()
        top = ttk.Frame(d, padding=6)
        top.pack(fill="x")
        e = ttk.Entry(top, textvariable=v)
        e.pack(side="left", fill="x", expand=True)
        lb = tk.Listbox(d, font=self.font)
        results = []

        found = queue.Queue()
        state = {"id": 0}

        def scan(q, token):
            n = 0
            for root, dirs, files in os.walk(self.project):
                dirs[:] = [x for x in dirs if x not in IGNORE]
                for fn in files:
                    if state["id"] != token:
                        return
                    fp = os.path.join(root, fn)
                    try:
                        if os.path.getsize(fp) > 1_000_000 or os.path.splitext(fn)[1].lower() in (".bin", ".elf", ".o", ".a", ".png", ".jpg", ".zip"):
                            continue
                        with open(fp, encoding="utf-8", errors="ignore") as f:
                            for ln_no, line in enumerate(f, 1):
                                if q in line.lower():
                                    found.put((fp, ln_no, "%s:%d:  %s" % (os.path.relpath(fp, self.project), ln_no, line.strip()[:120])))
                                    n += 1
                                    if n >= 500:
                                        return
                    except OSError:
                        pass

        def poll(token):
            if state["id"] != token or not d.winfo_exists():
                return
            for _ in range(200):
                try:
                    fp, ln_no, label = found.get_nowait()
                except queue.Empty:
                    break
                results.append((fp, ln_no))
                lb.insert("end", label)
            d.after(80, poll, token)

        def search(*_):
            lb.delete(0, "end")
            results.clear()
            state["id"] += 1
            q = v.get().lower()
            if q:
                threading.Thread(target=scan, args=(q, state["id"]), daemon=True).start()
                poll(state["id"])
        ttk.Button(top, text="Search", command=search).pack(side="left", padx=4)
        lb.pack(fill="both", expand=True)
        e.bind("<Return>", search)
        lb.bind("<Double-1>", lambda ev: lb.curselection() and self.open_file(*results[lb.curselection()[0]]))
        e.focus_set()

    # ------------------------------------------------------- plumbing ------
    def log(self, s):
        self.q.put(("log", s if s.endswith("\n") else s + "\n"))

    def ui(self, fn, *a):
        self.q.put(("call", fn, a))

    def bg(self, fn, *a):
        if not self.b.connected:
            return self.log("⚠ Not connected. Pick a port and click Connect.")

        def run():
            try:
                fn(*a)
            except Exception as e:
                if self.b.abort:
                    return  # connection was closed on purpose (Disconnect / Upload)
                self.log("❌ %s" % e)
                self.prog_done(False, "Error")
        threading.Thread(target=run, daemon=True).start()

    def prog_indet(self, text):
        self.q.put(("prog", "indet", text))

    def prog_det(self, pct, text):
        self.q.put(("prog", "det", pct, text))

    def prog_done(self, ok, text):
        self.q.put(("prog", "done", ok, text))

    def on_prog(self, a):
        kind = a[0]
        if kind in ("indet", "det") and not self.busy:
            self.busy, self.t0 = True, time.time()
        if kind == "indet":
            self.pbar.configure(mode="indeterminate")
            self.pbar.start(15)
            self.pl.config(text=a[1])
        elif kind == "det":
            self.pbar.stop()
            self.pbar.configure(mode="determinate")
            self.pvar.set(a[1])
            self.pl.config(text=a[2])
        else:
            self.busy = False
            self.pbar.stop()
            self.pbar.configure(mode="determinate")
            self.pvar.set(100 if a[1] else 0)
            self.pl.config(text=("✔ " if a[1] else "❌ ") + a[2] + "  (%.1fs)" % (time.time() - self.t0))
            self.ptime.config(text="")

    def pump(self):
        """Drain the message queue in small slices so the window stays responsive during heavy output."""
        end = time.perf_counter() + 0.010
        logs, size = [], 0

        def flush():
            nonlocal size
            if logs:
                text = "".join(logs)
                logs.clear()
                size = 0
                if len(text) > 60000:  # a flood: show only the tail, nobody can read the rest anyway
                    self.collect(text)
                    text = "... (%d characters skipped)\n" % (len(text) - 30000) + text[-30000:]
                    self.console_write(text)
                else:
                    self.console_write(text)
                    self.collect(text)
        try:
            while time.perf_counter() < end and size < 20000:
                m = self.q.get_nowait()
                k = m[0]
                if k == "log":
                    logs.append(m[1])
                    size += len(m[1])
                    continue
                flush()
                try:
                    if k == "call":
                        m[1](*m[2])
                    elif k == "tree":
                        self.fill_board_tree(m[1])
                    elif k == "editor":
                        self.open_remote_tab(m[1], m[2])
                    elif k == "conn":
                        self.conn_btn.config(text="Disconnect" if m[1] else "Connect")
                        self.st_r.config(text=m[2])
                    elif k == "prog":
                        self.on_prog(m[1:])
                except Exception as e:
                    print("UI error:", e, file=sys.stderr)
        except queue.Empty:
            pass
        try:
            flush()
        except Exception as e:
            print("UI error:", e, file=sys.stderr)
        if self.busy:
            sec = int(time.time() - self.t0)
            self.ptime.config(text="%d:%02d" % (sec // 60, sec % 60))
        self.after(5 if not self.q.empty() else 30, self.pump)

    def console_write(self, s):
        s = ANSI.sub("", s).replace("\r", "").replace("\x04", "")
        if not s:
            return
        c = self.console
        c.configure(state="normal")
        start = c.index("end-1c")
        c.insert("end", s)
        off = 0
        for ln in s.split("\n"):
            tag = "err" if ERR_RX.search(ln) else "warn" if WARN_RX.search(ln) else \
                "ok" if ("SUCCESS" in ln or ln.startswith("✔")) else None
            if tag:
                c.tag_add(tag, "%s+%dc" % (start, off), "%s+%dc" % (start, off + len(ln)))
            if LOC_RX.match(ln):
                c.tag_add("loc", "%s+%dc" % (start, off), "%s+%dc" % (start, off + len(ln)))
            off += len(ln) + 1
        if int(c.index("end-1c").split(".")[0]) > 6000:
            c.delete("1.0", "1500.0")
        c.see("end")
        c.configure(state="disabled")

    def on_loc_click(self, e):
        c = self.console
        i = c.index("@%d,%d" % (e.x, e.y))
        m = LOC_RX.match(c.get(i + " linestart", i + " lineend"))
        if not m:
            return
        f = m.group("f")
        if not os.path.isabs(f) and self.project:
            f = os.path.join(self.project, f)
        if os.path.isfile(f):
            self.open_file(f, int(m.group("l")))

    def clear_console(self):
        self.console.configure(state="normal")
        self.console.delete("1.0", "end")
        self.console.configure(state="disabled")

    def status_cursor(self, line, col, lang):
        self.st_l.config(text="Ln %d, Col %d   |   %s   |   %s" % (
            line, col, lang, ("PlatformIO · " + self.env_var.get()) if self.is_pio else
            ("Folder: " + os.path.basename(self.project)) if self.project else "no project"))

    def monitor(self):
        while True:
            time.sleep(0.02)
            b = self.b
            if not b.connected or not b.lock.acquire(False):
                continue
            try:
                n = b.ser.in_waiting
                if n:
                    self.q.put(("log", b.ser.read(n).decode(errors="replace")))
            except Exception:
                b.close()
                self.q.put(("conn", False, "Disconnected"))
            finally:
                b.lock.release()

    # ----------------------------------------------------- connection -------
    def refresh_ports(self):
        self.ports, ports = {}, []
        try:
            ports = list(ser_mod().tools.list_ports.comports())
        except RuntimeError as e:
            self.log("❌ %s" % e)
        ports.sort(key=lambda p: -classify_port(p)[0])
        for p in ports:
            label = "%s – %s" % (p.device, classify_port(p)[1] if classify_port(p)[0] > 1 else (p.description or "serial"))
            self.ports[label] = p.device
        self.port_cb["values"] = list(self.ports)
        best = best_port(ports, self.cfg.get("last_port"))
        if best and self.port_var.get() not in self.ports:
            self.port_var.set(next(k for k, v in self.ports.items() if v == best.device))

    def chip(self):
        """Selected chip key ('esp32s3' ...) or 'auto'."""
        return self.chip_names.get(self.chip_var.get(), "auto")

    def cur_port(self):
        return self.ports.get(self.port_var.get())

    def toggle_connect(self):
        if self.b.connected:
            return self.disconnect()
        dev = self.cur_port()
        if not dev:
            return self.log("⚠ No port selected")
        try:
            self.b.open(dev, int(self.baud_var.get() or 115200))
        except Exception as e:
            self.log("❌ Cannot open %s: %s" % (dev, e))
            self.refresh_ports()
            hint = diagnose_best(str(e))
            return self.problem_text(str(e), "port") if hint else None
        self.cfg["last_port"] = dev
        self.q.put(("conn", True, "Connected %s @ %s" % (dev, self.baud_var.get())))
        self.log("✔ Connected to %s" % dev)

        def first():
            time.sleep(0.6)
            try:
                self._refresh_board(True)
            except Exception:
                pass  # not MicroPython (e.g. Arduino firmware): console still works
        self.bg(first)

    def disconnect(self):
        self.b.close()
        self.q.put(("conn", False, "Disconnected"))

    def stop(self):
        self.stopped = True
        if self.proc:
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)], creationflags=NOWIN,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    import signal
                    os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
            except Exception:
                pass
        elif self.b.connected:
            self.b.ser.write(b"\x03")

    def soft_reboot(self):
        def f():
            with self.b.lock:
                self.b.ser.write(b"\r\x03\x03\x04")
        self.bg(f)

    def send_line(self):
        t = self.cmd.get()
        self.cmd.delete(0, "end")
        if t:
            self.hist.append(t)
        self.hidx = len(self.hist)
        eol = {"\\r\\n": b"\r\n", "\\n": b"\n", "\\r": b"\r", "none": b""}[self.eol.get()]

        def f():
            with self.b.lock:
                self.b.ser.write(t.encode() + eol)
        self.bg(f)

    def hist_nav(self, d):
        if not self.hist:
            return
        self.hidx = max(0, min(len(self.hist), self.hidx + d))
        self.cmd.delete(0, "end")
        if self.hidx < len(self.hist):
            self.cmd.insert(0, self.hist[self.hidx])

    # ------------------------------------------------- process runner -------
    def run_proc(self, cmd, cwd=None, title="", parser=None, on_done=None):
        if self.proc:
            return self.log("⚠ Another task is running. Press Stop first.")
        self.stopped = False
        self.prog_indet(title)

        def work():
            ok, rc = False, -1
            try:
                self.last_out = collections.deque(maxlen=400)
                self.log("$ " + " ".join(str(c) for c in cmd))
                env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
                p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", bufsize=1, creationflags=NOWIN, env=env,
                                     start_new_session=(os.name != "nt"))
                self.proc = p
                for line in p.stdout:
                    self.last_out.append(line)
                    res = parser(line) if parser else None
                    if not (res and res.get("hide")):
                        self.q.put(("log", line))
                    if res:
                        if res.get("pct") is not None:
                            self.prog_det(res["pct"], res.get("text", ""))
                        elif res.get("indet"):
                            self.prog_indet(res.get("text", ""))
                rc = p.wait()
                ok = rc == 0 and not self.stopped
            except FileNotFoundError as e:
                self.log("❌ %s" % e)
            except Exception as e:
                self.log("❌ %s" % e)
            finally:
                self.proc = None
            self.prog_done(ok, (title.rstrip("…") + (" finished" if ok else " stopped" if self.stopped else " failed")))
            if on_done:
                self.ui(on_done, ok)
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------ PlatformIO ------
    def pio_venv(self):
        return os.path.join(os.path.expanduser("~"), ".espgateway", "pio-venv")

    def pio_venv_bin(self, name):
        d = self.pio_venv()
        p = os.path.join(d, "Scripts" if os.name == "nt" else "bin", name + (".exe" if os.name == "nt" else ""))
        return p if os.path.isfile(p) else None

    def pio_base(self):
        if importlib.util.find_spec("platformio"):
            return [sys.executable, "-m", "platformio"]
        p = self.pio_venv_bin("pio")
        if p:
            return [p]
        for n in ("pio", "platformio"):
            p = shutil.which(n)
            if p:
                return [p]
        return None

    def install_pio(self):
        if os.name == "nt":
            return self.run_proc([sys.executable, "-m", "pip", "install", "-U", "platformio"], title="Installing PlatformIO…")
        # Linux/macOS: system pip is usually locked ("externally managed"), so use a private environment
        d = self.pio_venv()

        def pip_step(ok):
            vp = self.pio_venv_bin("python")
            if ok and vp:
                self.run_proc([vp, "-m", "pip", "install", "-U", "platformio"], title="Installing PlatformIO…",
                              on_done=lambda ok2: ok2 and self.log("✔ PlatformIO installed - press Upload again."))
        if self.pio_venv_bin("python"):
            return pip_step(True)
        os.makedirs(os.path.dirname(d), exist_ok=True)
        self.run_proc([sys.executable, "-m", "venv", d], title="Preparing PlatformIO environment…", on_done=pip_step)

    def is_cpp_text(self, tab):
        return bool(tab) and (tab.lang == "cpp" or (tab.lang == "text" and not tab.path and re.search(r"\bvoid\s+(setup|loop)\s*\(", tab.get_text())))

    def sketch_from_tab(self):
        """Arduino-style: turn the current C++ tab into a hidden project so Build/Upload just work."""
        tab = self.cur_tab()
        if not self.is_cpp_text(tab):
            return False
        if tab.path and os.path.isfile(tab.path) and self.project:
            return False
        ck = self.chip() if self.chip() != "auto" else DEFAULT_CHIP
        base_dir = os.path.join(os.path.expanduser("~"), "espgateway_sketches", "sketch_" + time.strftime("%Y%m%d_%H%M%S"))
        root, n = base_dir, 1
        while os.path.exists(root):
            n += 1
            root = "%s_%d" % (base_dir, n)
        try:
            os.makedirs(os.path.join(root, "src"))
            ini_txt = new_ini(ck)
            if ck != "esp8266":  # same generation of the Arduino core as today's Arduino IDE
                ini_txt = ini_txt.replace("platform = espressif32", "platform = " + PIOARDUINO_URL, 1)
            with open(os.path.join(root, "platformio.ini"), "w", encoding="utf-8", newline="\n") as f:
                f.write(ini_txt)
            # .ino = Arduino-style: PlatformIO adds #include <Arduino.h> and function prototypes itself,
            # so functions can be used before they are defined, exactly like in the Arduino IDE
            main = os.path.join(root, "src", "main.ino")
            code = tab.get_text()
            cleaned = code.replace(SAMPLE_PY, "").rstrip("\n") + "\n" if SAMPLE_PY in code else code
            with open(main, "w", encoding="utf-8", newline="\n") as f:
                f.write(cleaned)
            if cleaned != code:
                tab.text.delete("1.0", "end")
                tab.text.insert("1.0", cleaned)
                tab.text.edit_modified(False)
                self.log("ℹ Removed the leftover Python sample text from your sketch.")
        except OSError as e:
            self.log("❌ Could not create the sketch folder: %s" % e)
            return False
        tab.path, tab.remote, tab.modified = main, None, False
        tab.set_lang(main)
        self.open_project(root)
        self.update_tab_title(tab)
        self.log("✔ Sketch saved in %s  (chip: %s)" % (root, CHIPS[ck]["name"]))
        return True

    def new_sketch(self):
        ck = self.chip() if self.chip() != "auto" else DEFAULT_CHIP
        tab = self.new_tab(new_main(ck))
        tab.set_lang("sketch.cpp")

    def pio_run(self, action, monitor=False):
        tab0 = self.cur_tab()
        if tab0 is not None and not tab0.path and not tab0.remote and self.is_cpp_text(tab0):
            # an unsaved C++ tab is a NEW sketch, even if another project is open
            if not self.sketch_from_tab():
                return
        elif not (self.project and self.is_pio):
            return self.log("⚠ Paste or open C++ code (setup/loop) in the editor, or open a PlatformIO project folder.")
        base = self.pio_base()
        if not base:
            if messagebox.askyesno("PlatformIO", "PlatformIO is not installed. Install it now? (pip install platformio)"):
                self.install_pio()
            return
        self.save_all()
        env, args = self.env_var.get(), ["run"]
        if env:
            args += ["-e", env]
        if action == "upload":
            port = self.cur_port()
            if not port:
                return self.log("⚠ No port selected")
            self.disconnect()
            args += ["-t", "upload", "--upload-port", port]
        elif action == "clean":
            args += ["-t", "clean"]
        key = "%s|%s" % (self.project, env)
        parser = PioProgress(self.cfg.get("compiles", {}).get(key))
        titles = {"build": "Building…", "upload": "Build + upload…", "clean": "Cleaning…"}

        def done(ok):
            if ok and parser.n > 0:
                self.cfg.setdefault("compiles", {})[key] = parser.n
                save_cfg(self.cfg)
            if ok and action == "upload" and monitor:
                self.after(1800, lambda: None if self.b.connected else self.toggle_connect())
        self.run_proc(base + args, self.project, titles[action], parser.feed, done)

    def load_envs(self):
        envs, default, speed = [], None, None
        if self.is_pio:
            try:
                with open(os.path.join(self.project, "platformio.ini"), encoding="utf-8", errors="replace") as f:
                    txt = f.read()
                envs = re.findall(r"^\[env:([^\]]+)\]", txt, re.M)
                m = re.search(r"^default_envs\s*=\s*([^\n]+)", txt, re.M)
                default = m.group(1).split(",")[0].strip() if m else None
                m = re.search(r"^monitor_speed\s*=\s*(\d+)", txt, re.M)
                speed = m.group(1) if m else None
                cur = default if default in envs else (envs[0] if envs else "")
                ck = chip_for_board(ini_get(txt, cur, "board")) if cur else None
                if ck:
                    self.chip_var.set(CHIPS[ck]["name"])
            except OSError:
                pass
        self.env_cb["values"] = envs
        self.env_var.set(default if default in envs else (envs[0] if envs else ""))
        if speed:
            self.baud_var.set(speed)

    def sync_baud(self):
        try:
            with open(os.path.join(self.project, "platformio.ini"), encoding="utf-8", errors="replace") as f:
                m = re.search(r"^monitor_speed\s*=\s*(\d+)", f.read(), re.M)
            if m:
                self.baud_var.set(m.group(1))
        except Exception:
            pass

    def adapt_chip(self):
        if not (self.project and self.is_pio):
            return self.log("⚠ Open a PlatformIO project first")
        chip = self.chip()
        if chip == "auto":
            return self.log("⚠ Pick a specific chip in the Chip box first")
        self.save_all()
        ini = os.path.join(self.project, "platformio.ini")
        with open(ini, encoding="utf-8", errors="replace") as f:
            txt = f.read()
        name = chip + ("_n16r8" if chip == "esp32s3" else "")
        if "[env:%s]" % name in txt:
            self.env_var.set(name)
            return self.log("ℹ Environment %s already exists – selected it." % name)
        if not messagebox.askyesno("Adapt project", "Add a new environment '%s' to platformio.ini for %s, copying "
                                   "libraries/flags from the first env?" % (name, CHIPS[chip]["name"])):
            return
        with open(ini, "a", encoding="utf-8", newline="\n") as f:
            f.write(("" if txt.endswith("\n") else "\n") + build_chip_env(txt, chip, name))
        for t in self.tabs():
            if t.path and os.path.normcase(t.path) == os.path.normcase(ini) and not t.modified:
                self.nb.forget(t)
                t.destroy()
        self.load_envs()
        self.env_var.set(name)
        self.open_file(ini)
        self.log("✔ Added env %s – selected. Press F5 to build + upload." % name)

    def new_pio_project(self):
        parent = filedialog.askdirectory(title="Where to create the project?")
        if not parent:
            return
        name = simpledialog.askstring("New project", "Project name:", initialvalue="esp32s3_project", parent=self)
        if not name:
            return
        root = os.path.join(parent, name)
        os.makedirs(os.path.join(root, "src"), exist_ok=True)
        ck = self.chip() if self.chip() != "auto" else DEFAULT_CHIP
        for rel, txt in (("platformio.ini", new_ini(ck)), ("src/main.cpp", new_main(ck)), (".gitignore", ".pio\n.vscode\n")):
            with open(os.path.join(root, rel), "w", encoding="utf-8", newline="\n") as f:
                f.write(txt)
        self.open_project(root)
        self.open_file(os.path.join(root, "src", "main.cpp"))

    def clone_repo(self):
        if not shutil.which("git"):
            return messagebox.showinfo("Git needed", "Install Git (git-scm.com) or download the repo as ZIP and use "
                                       "File → Open project folder.")
        url = simpledialog.askstring("Clone", "GitHub URL:", parent=self)
        dest = url and filedialog.askdirectory(title="Clone into which folder?")
        if not url or not dest:
            return
        name = url.rstrip("/").split("/")[-1]
        name = name[:-4] if name.endswith(".git") else name
        target = os.path.join(dest, name)
        self.run_proc(["git", "clone", "--depth", "1", url, target], title="Cloning %s…" % name,
                      on_done=lambda ok: ok and self.open_project(target))

    # ----------------------------------------------------------- project ----
    def open_project_dialog(self):
        p = filedialog.askdirectory(title="Open project folder")
        if p:
            self.open_project(p)

    def open_project(self, path):
        path = os.path.abspath(path)
        self.project = path
        self.is_pio = os.path.isfile(os.path.join(path, "platformio.ini"))
        rec = [p for p in self.cfg.get("recent", []) if p != path]
        self.cfg["recent"] = ([path] + rec)[:8]
        self.cfg["last_project"] = path
        save_cfg(self.cfg)
        self.load_envs()
        self.plabel.config(text="%s  (%s)" % (os.path.basename(path), "PlatformIO" if self.is_pio else "folder"))
        self.p_refresh()
        self.left.select(0)
        self.on_tab_changed()
        self.log("✔ Opened %s%s" % (path, "  [PlatformIO: env %s]" % self.env_var.get() if self.is_pio else ""))
        if self.is_pio:
            main = os.path.join(path, "src", "main.cpp")
            if os.path.isfile(main) and not self.tabs():
                self.open_file(main)

    def p_refresh(self):
        self.ptree.delete(*self.ptree.get_children())
        if self.project:
            r = self.ptree.insert("", "end", iid=self.project, text="📁 " + os.path.basename(self.project), open=True)
            self.p_fill(r, self.project)

    def p_fill(self, node, path):
        for c in self.ptree.get_children(node):
            self.ptree.delete(c)
        try:
            names = sorted(os.listdir(path), key=lambda n: (not os.path.isdir(os.path.join(path, n)), n.lower()))
        except OSError:
            return
        for n in names:
            if n in IGNORE:
                continue
            fp = os.path.join(path, n)
            isd = os.path.isdir(fp)
            self.ptree.insert(node, "end", iid=fp, text=("📁 " if isd else "📄 ") + n)
            if isd:
                self.ptree.insert(fp, "end", iid="dummy:" + fp, text="")

    def p_expand(self, e):
        node = self.ptree.focus()
        kids = self.ptree.get_children(node)
        if kids and kids[0].startswith("dummy:"):
            self.p_fill(node, node)

    def p_sel(self):
        s = self.ptree.selection()
        return s[0] if s else self.project

    def p_dir(self):
        s = self.p_sel()
        return s if s and os.path.isdir(s) else os.path.dirname(s or "") or self.project

    def p_menu(self, e):
        i = self.ptree.identify_row(e.y)
        if i:
            self.ptree.selection_set(i)
        self.pmenu.tk_popup(e.x_root, e.y_root)

    def p_open(self):
        s = self.p_sel()
        if s and os.path.isfile(s):
            self.open_file(s)

    def p_new_file(self):
        if not self.project:
            return self.log("⚠ Open a project folder first")
        n = simpledialog.askstring("New file", "File name:", parent=self)
        if n:
            p = os.path.join(self.p_dir(), n)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "a").close()
            self.p_refresh()
            self.open_file(p)

    def p_new_folder(self):
        if not self.project:
            return self.log("⚠ Open a project folder first")
        n = simpledialog.askstring("New folder", "Folder name:", parent=self)
        if n:
            os.makedirs(os.path.join(self.p_dir(), n), exist_ok=True)
            self.p_refresh()

    def p_rename(self):
        s = self.p_sel()
        if s and s != self.project:
            n = simpledialog.askstring("Rename", "New name:", initialvalue=os.path.basename(s), parent=self)
            if n:
                os.rename(s, os.path.join(os.path.dirname(s), n))
                self.p_refresh()

    def p_delete(self):
        s = self.p_sel()
        if s and s != self.project and messagebox.askyesno("Delete", "Delete %s ?" % s):
            shutil.rmtree(s) if os.path.isdir(s) else os.remove(s)
            self.p_refresh()

    def p_upload(self):
        s = self.p_sel()
        if s and os.path.isfile(s):
            self.upload_paths([(s, self.remote_path(s))])

    # ------------------------------------------------------ board files -----
    def remote_path(self, local):
        if self.project:
            try:
                rel = os.path.relpath(local, self.project)
                if not rel.startswith(".."):
                    return "/" + rel.replace("\\", "/")
            except ValueError:
                pass
        return "/" + os.path.basename(local)

    def remote_for(self, tab):
        return tab.remote or (self.remote_path(tab.path) if tab.path else "/main.py")

    def _refresh_board(self, quick=False):
        with self.b.session(quick):
            out = self.b.exec(LS_CODE, 15)
        import ast
        self.q.put(("tree", ast.literal_eval(out.decode().strip())))

    def fill_board_tree(self, items):
        self.btree.delete(*self.btree.get_children())
        self.board_kinds = {}
        for path, isdir, size in items:
            par = path.rsplit("/", 1)[0]
            par = par if par in self.board_kinds else ""
            self.btree.insert(par, "end", iid=path, text=("📁 " if isdir else "📄 ") + path.rsplit("/", 1)[1],
                              values=("" if isdir else "{:,}".format(size)), open=True)
            self.board_kinds[path] = bool(isdir)

    def bsel(self):
        s = self.btree.selection()
        return s[0] if s else None

    def board_dir(self):
        s = self.bsel()
        return "/" if not s else s if self.board_kinds.get(s) else (s.rsplit("/", 1)[0] or "/")

    def upload(self):
        files = filedialog.askopenfilenames(title="Upload to board")
        if files:
            d = self.board_dir().rstrip("/")
            self.upload_paths([(f, d + "/" + os.path.basename(f)) for f in files])

    def upload_paths(self, pairs):
        def f():
            blobs = []
            for lp, rp in pairs:
                with open(lp, "rb") as fh:
                    blobs.append((rp, fh.read()))
            total = max(1, sum(len(d) for _, d in blobs))
            with self.b.session():
                self.b.put_many(blobs, lambda n: self.prog_det(100.0 * n / total, "Uploading %d file(s)…" % len(blobs)))
                for rp, data in blobs:
                    self.log("✔ %s  (%s B)" % (rp, "{:,}".format(len(data))))
                out = self.b.exec(LS_CODE, 15)
            import ast
            self.q.put(("tree", ast.literal_eval(out.decode().strip())))
            self.prog_done(True, "Uploaded %d file(s), %s B" % (len(blobs), "{:,}".format(total)))
        self.bg(f)

    def upload_tab(self, tab, remote):
        data = tab.get_text().encode()

        def f():
            with self.b.session():
                self.b.put(remote, data, lambda n: self.prog_det(100.0 * n / max(1, len(data)), "Uploading " + remote))
            self.log("✔ Uploaded %s (%d B)" % (remote, len(data)))
            self.prog_done(True, "Uploaded " + remote)
        self.bg(f)

    def save_to_board(self):
        tab = self.cur_tab()
        if not tab:
            return
        if tab.remote is None:
            r = simpledialog.askstring("Save to board", "Remote path:", initialvalue=self.remote_for(tab), parent=self)
            if not r:
                return
            tab.remote = r
            self.update_tab_title(tab)
        self.save_tab(tab, upload=True)

    def deploy(self):
        tab = self.cur_tab()
        if not tab:
            return
        data = tab.get_text().encode()

        def f():
            with self.b.lock:
                with self.b.session():
                    self.b.put("/main.py", data, lambda n: self.prog_det(100.0 * n / max(1, len(data)), "Uploading /main.py"))
                self.log("✔ Uploaded /main.py – rebooting")
                self.prog_done(True, "Deployed main.py")
                self.b.ser.write(b"\x04")
        self.bg(f)

    def sync_project(self):
        if not self.project:
            return self.log("⚠ Open a project folder first")
        pairs = []
        for root, dirs, files in os.walk(self.project):
            dirs[:] = [d for d in dirs if d not in IGNORE and d != ".vscode"]
            for fn in files:
                if os.path.splitext(fn)[1].lower() in TEXT_EXT and fn != "platformio.ini":
                    lp = os.path.join(root, fn)
                    pairs.append((lp, self.remote_path(lp)))
        if not pairs:
            return self.log("⚠ No uploadable files (.py, .json, .html …) found in project")
        self.save_all()
        self.log("Syncing %d files…" % len(pairs))
        self.upload_paths(pairs)

    def download(self):
        s = self.bsel()
        if not s or self.board_kinds.get(s):
            return self.log("⚠ Select a file on the board first")
        dest = filedialog.asksaveasfilename(initialfile=s.rsplit("/", 1)[-1])
        if not dest:
            return

        def f():
            with self.b.session():
                data = self.b.get(s)
            with open(dest, "wb") as fh:
                fh.write(data)
            self.log("✔ Saved %s (%d B)" % (dest, len(data)))
        self.bg(f)

    def mkdir(self):
        n = simpledialog.askstring("New folder on board", "Folder name:", parent=self)
        if n:
            p = self.board_dir().rstrip("/") + "/" + n

            def f():
                with self.b.session():
                    self.b.exec(MKDIRS_CODE % p)
                self._refresh_board()
            self.bg(f)

    def delete(self):
        s = self.bsel()
        if not s or not messagebox.askyesno("Delete", "Delete %s from the board?" % s):
            return

        def f():
            with self.b.session():
                self.b.exec(RM_CODE % s)
            self.log("🗑 Deleted " + s)
            self._refresh_board()
        self.bg(f)

    def open_board_file(self):
        s = self.bsel()
        if not s or self.board_kinds.get(s):
            return

        def f():
            with self.b.session():
                data = self.b.get(s)
            try:
                self.q.put(("editor", s, data.decode().replace("\r\n", "\n")))
            except UnicodeDecodeError:
                self.log("⚠ Binary file – use Download instead")
        self.bg(f)

    # ------------------------------------------------------------- run ------
    def run_current(self):
        tab = self.cur_tab()
        if tab is None:
            return
        if tab.lang == "python" and not (self.is_pio and tab.path and tab.path.endswith("extra_script.py")):
            return self.run_on_board(tab)
        if self.is_cpp_text(tab) and (not tab.path or not (self.is_pio and self.project)):
            return self.pio_run("upload", True)
        if self.is_pio:
            return self.pio_run("upload", True)
        self.log("⚠ To build C++ open the project folder (with platformio.ini). For Python, open a .py file.")

    def run_on_board(self, tab):
        code = tab.get_text()
        try:
            compile(code, "<editor>", "exec")
        except SyntaxError as e:
            self.log("❌ SyntaxError: %s (line %s)" % (e.msg, e.lineno))
            if e.lineno:
                tab.goto(e.lineno)
            return
        if not self.b.connected:
            return self.log("⚠ Not connected. Pick a port and click Connect.")

        def f():
            self.stopped = False
            self.prog_indet("Running on board… (Stop to interrupt)")
            self.log("▶ Running…")
            ok = True
            with self.b.session():
                try:
                    self.b.exec(code, timeout=1e9, cb=lambda d: self.q.put(("log", d.decode(errors="replace"))))
                except RuntimeError as e:
                    ok = False
                    self.log("\n" + str(e))
            self.prog_done(ok, "Run finished" if ok else "Run stopped / error")
        self.bg(f)

    # --------------------------------------------------------- firmware -----
    def esp_jobs(self, jobs, title, cleanup=None, auto_connect=False):
        dev = self.cur_port()
        if not dev:
            return self.log("⚠ No port selected")
        self.disconnect()
        ladder = baud_ladder(int(self.fwbaud.get() or 921600))
        major = esptool_major()

        def step(i, bi=0):
            if i >= len(jobs):
                if cleanup:
                    cleanup()
                if auto_connect:
                    self.after(2500, lambda: None if self.b.connected else self.toggle_connect())
                return
            args = [esp_name(a, major) if not a.startswith("-") or a.startswith("--") else a for a in jobs[i]]
            cmd = esp_base(self.chip(), dev, ladder[bi], major) + args
            parser = EspProgress()

            def done(ok):
                text = "".join(self.last_out)
                ck = chip_from_text(text)
                if ck and self.chip() == "auto":
                    self.chip_var.set(CHIPS[ck]["name"])
                if ok:
                    return step(i + 1, bi)
                if is_baud_error(text) and bi + 1 < len(ladder):
                    self.log("↻ Retrying at %d baud…" % ladder[bi + 1])
                    return step(i, bi + 1)
                self.problem_text(text, "flash")
                if cleanup:
                    cleanup()
            self.run_proc(cmd, title=title, parser=parser.feed, on_done=done)
        step(0)

    def install_builtin(self):
        chip = self.chip()
        if chip not in ("esp32s3", "auto") or not FW_B64.strip():
            c = CHIPS.get(chip)
            if not c or not c.get("mp"):
                return messagebox.showinfo("MicroPython", "No ready MicroPython build for this chip here. Flash a .bin below "
                                           "or use PlatformIO (C++/Arduino) instead.")
            import webbrowser
            webbrowser.open("https://micropython.org/download/%s/" % c["mp"])
            self.fw_var.set("")
            self.off_var.set(hex(c["boot"]))
            return messagebox.showinfo("MicroPython for %s" % c["name"], "The download page opened. Download the .bin, "
                                       "pick it under 'Flash any .bin' (offset %s is already filled in) and press "
                                       "'Flash .bin'." % hex(c["boot"]))
        if chip == "auto":
            self.chip_var.set(CHIPS["esp32s3"]["name"])
        if not messagebox.askyesno("Install MicroPython", "Erase the whole flash and install the built-in MicroPython "
                                   "(ESP32-S3 SPIRAM_OCT build)?\n(All files on the board are lost.)"):
            return
        import base64, zlib, tempfile
        path = os.path.join(tempfile.gettempdir(), "esp32s3_micropython.bin")
        with open(path, "wb") as f:
            f.write(zlib.decompress(base64.b64decode(FW_B64)))

        def cleanup():
            try:
                os.remove(path)
            except OSError:
                pass
        self.esp_jobs([["erase_flash"], ["write_flash", "-z", "0x0", path]], "Installing MicroPython…", cleanup, True)

    def flash(self):
        fw = self.fw_var.get()
        if not os.path.isfile(fw):
            return self.log("⚠ Choose a firmware .bin first")
        self.esp_jobs([["write_flash", "-z", self.off_var.get(), fw]], "Flashing…")

    def erase(self):
        if messagebox.askyesno("Erase", "Erase the entire flash (all files lost)?"):
            self.esp_jobs([["erase_flash"]], "Erasing flash…")

    def chip_info(self):
        self.esp_jobs([["flash_id"]], "Reading chip info…")

    # -------------------------------------------------------------- misc ----
    # ------------------------------------------------------- problems ------
    def build_problems_panel(self):
        f = ttk.Frame(self.bot)
        self.bot.add(f, text="Problems")
        bar = ttk.Frame(f)
        bar.pack(side="top", fill="x")
        for t, c in [("Explain / Fix", self.prob_explain), ("Go to line", self.prob_goto), ("Decode backtrace", self.prob_decode),
                     ("Clear", self.prob_clear)]:
            ttk.Button(bar, text=t, command=c).pack(side="left", padx=2, pady=2)
        self.ptable = ttk.Treeview(f, columns=("sev", "where", "msg"), show="headings", selectmode="browse", height=6)
        for c_, w_, t_ in (("sev", 70, "Type"), ("where", 190, "Where"), ("msg", 700, "Message")):
            self.ptable.heading(c_, text=t_)
            self.ptable.column(c_, width=w_, stretch=(c_ == "msg"))
        self.ptable.pack(fill="both", expand=True)
        self.ptable.bind("<Double-1>", lambda e: self.prob_goto())
        self.problems, self.collectors = {}, {}

    def collect(self, text):
        self.linebuf += text.replace("\r", "")
        *lines, self.linebuf = self.linebuf.split("\n")
        self.linebuf = self.linebuf[-2000:]
        col = self.collectors.setdefault("main", ProblemCollector("run"))
        for ln in lines:
            if ln.lstrip().startswith(("❌", "⚠", "✔", "▶", "$", "↻", "ℹ")):
                continue
            for kind, p in col.feed(ln):
                self.show_problem(kind, p)

    def problem_text(self, text, origin="run"):
        col = ProblemCollector(origin)
        for ln in text.splitlines():
            for kind, p in col.feed(ln):
                self.show_problem(kind, p)
        return None

    def show_problem(self, kind, p):
        where = ("%s:%s" % (os.path.basename(p.file), p.line)) if p.file else p.origin
        vals = (p.sev, where, (p.msg + ("  (×%d)" % p.count if p.count > 1 else ""))[:240])
        if kind == "new" or id(p) not in self.problems:
            iid = self.ptable.insert("", "end", values=vals)
            self.problems[iid] = p
            self.problems[id(p)] = iid
            if p.sev == "error":
                self.bot.select(1)
        else:
            self.ptable.item(self.problems[id(p)], values=vals)

    def prob_sel(self):
        s = self.ptable.selection()
        return self.problems.get(s[0]) if s else None

    def prob_clear(self):
        self.ptable.delete(*self.ptable.get_children())
        self.problems, self.collectors = {}, {}

    def prob_goto(self):
        p = self.prob_sel()
        if p and p.file:
            f = p.file if os.path.isabs(p.file) else os.path.join(self.project or "", p.file)
            if os.path.isfile(f):
                self.open_file(f, p.line)

    def prob_explain(self):
        p = self.prob_sel()
        if not p:
            return
        d = p.diag
        if not d:
            return messagebox.showinfo("Error Doctor", "No known fix for this one yet.\nCheck the Console tab for the full message.")
        extra = ""
        for label, kind, arg in d.fixes:
            if kind == "ini_platform" and self.project and self.is_pio:
                ini = os.path.join(self.project, "platformio.ini")
                try:
                    with open(ini, encoding="utf-8", errors="replace") as fh:
                        txt = fh.read()
                    env = self.env_var.get() or (ini_envs(txt) or [""])[0]
                    new = ini_set_key(txt, env, "platform", PIOARDUINO_URL)
                    if new is None:
                        return self.log("❌ Environment %s not found in platformio.ini" % env)
                    if messagebox.askyesno("Switch platform", "Set platform = pioarduino (Arduino core 3.x) for env '%s'?\n"
                                           "The old file is saved as platformio.ini.bak. The next build downloads the new toolchain "
                                           "(a few minutes, once)." % env):
                        import shutil as _sh
                        _sh.copyfile(ini, ini + ".bak")
                        with open(ini, "w", encoding="utf-8", newline="\n") as fh:
                            fh.write(new)
                        for t in self.tabs():
                            if t.path and os.path.normcase(t.path) == os.path.normcase(ini) and not t.modified:
                                self.nb.forget(t)
                                t.destroy()
                        self.load_envs()
                        self.log("✔ Platform switched to pioarduino. Press Build / Upload.")
                except OSError as e:
                    self.log("❌ %s" % e)
                return
            if kind == "ini" and self.project:
                ini = os.path.join(self.project, "platformio.ini")
                ck = self.chip() if self.chip() != "auto" else DEFAULT_CHIP
                if messagebox.askyesno("Repair platformio.ini", "Save the current platformio.ini as platformio.ini.bak and write a valid one for %s?" % CHIPS[ck]["name"]):
                    try:
                        import shutil as _sh
                        if os.path.isfile(ini):
                            _sh.copyfile(ini, ini + ".bak")
                        with open(ini, "w", encoding="utf-8", newline="\n") as fh:
                            fh.write(new_ini(ck))
                        for t in self.tabs():
                            if t.path and os.path.normcase(t.path) == os.path.normcase(ini) and not t.modified:
                                self.nb.forget(t)
                                t.destroy()
                        self.load_envs()
                        self.open_file(ini)
                        self.log("✔ platformio.ini repaired (old one saved as platformio.ini.bak). Press Build.")
                    except OSError as e:
                        self.log("❌ %s" % e)
                return
            if kind == "lib":
                import webbrowser
                webbrowser.open("https://registry.platformio.org/search?q=header%%3A%s" % arg["header"])
                extra = "\n\n(Opened the PlatformIO library search for %s.)" % arg["header"]
        messagebox.showinfo(d.title, "Why: %s\n\nFix: %s%s" % (d.why, d.fix, extra))

    def prob_decode(self):
        p = self.prob_sel()
        bt = p.extra.get("bt") if p else None
        if not bt:
            return messagebox.showinfo("Backtrace", "Select a crash (Guru Meditation) that printed a Backtrace line.")
        ck = self.chip() if self.chip() != "auto" else DEFAULT_CHIP
        tool = find_addr2line(ck)
        elf = os.path.join(self.project or "", ".pio", "build", self.env_var.get() or "", "firmware.elf")
        if not (tool and os.path.isfile(elf)):
            return messagebox.showinfo("Backtrace", "Need a PlatformIO build (firmware.elf) and its toolchain. Build the project first.")
        out = subprocess.run([tool, "-pfiaC", "-e", elf] + bt, capture_output=True, text=True, creationflags=NOWIN).stdout
        self.log("Backtrace decoded:\n" + out)

    def banner(self):
        self.log("%s v%s" % (APP_NAME, __version__))
        if not credit_ok():
            self.log("⚠ This copy has altered credit/licence text and is not the original by Advik Kenjale.")

    def show_about(self):
        ok = credit_ok()
        messagebox.showinfo("About " + APP_NAME, "%s\n%s\n%s\n\nVersion %s\nIntegrity: %s\n\n"
                            "Free for non-commercial use, sharing and modification, with credit to the author kept. "
                            "Commercial use needs the author's written permission. See LICENSE.\n"
                            "Built-in MicroPython firmware is MIT-licensed (see THIRD_PARTY_NOTICES.md)." % (
                                APP_NAME, CREDIT, NOTICE, __version__,
                                "original" if ok else "MODIFIED COPY - credit/notice altered"))

    def show_help(self):
        messagebox.showinfo("Shortcuts & tips", (
            "F5  Run: .py → runs instantly on the board (RAM) | C++ project → build + upload + monitor\n"
            "F6  Deploy current file as main.py + reboot      F10  Sync project folder to board\n"
            "F7  Build   F8  Upload   F9  Build+Upload+Monitor   Shift+F5  Stop\n"
            "Ctrl+S save (also uploads if the tab is linked to the board)   Ctrl+B save to board\n"
            "Ctrl+F find, Ctrl+H replace, Ctrl+Shift+F find in files, Ctrl+G go to line\n"
            "Ctrl+/ comment, Ctrl+D duplicate line, Alt+Up/Down move line, Ctrl+wheel zoom\n\n"
            "Click an error line in the console to jump to the file.\n"
            "GitHub PlatformIO projects: File → Clone / Open project folder → Run → 'Adapt project for my ESP32-S3 N16R8'.\n"
            "Python / PlatformIO need internet on first build (toolchain download)."))

    def on_exit(self):
        for t in self.tabs():
            if t.modified and not self.close_tab(t):
                return
        self.cfg.update(chip=self.chip(), theme=self.theme, font=self.font.cget("size"), wrap=self.wrap.get(),
                        autoupload=self.autoup.get(), geometry=self.geometry())
        save_cfg(self.cfg)
        self.b.close()
        self.destroy()


# ============================================================================ Error Doctor ==
# [AK-WM] espgateway - Error Doctor by Advik Kenjale
PIOARDUINO_URL = "https://github.com/pioarduino/platform-espressif32/releases/download/stable/platform-espressif32.zip"


class Diag:
    def __init__(self, id, title, why, fix, prio=1, fixes=()):
        self.id, self.title, self.why, self.fix, self.prio, self.fixes = id, title, why, fix, prio, list(fixes)


_DIAG_RULES = []


def _rule(id, rx, title, why, fix, prio=1, fixes=(), scope="any"):
    _DIAG_RULES.append((re.compile(rx, re.I | re.S), scope, Diag(id, title, why, fix, prio, fixes)))


_rule("missing_header", r"fatal error: ([\w./+\-]+\.h(?:pp)?): No such file", "Missing library header",
      "The code includes a header that no installed library provides.",
      "Add the matching library to lib_deps in platformio.ini (Libraries button), then build again.", 1)
_rule("esp8266_header", r"fatal error: (ESP8266\w*\.h|ESP8266WiFi\.h)", "ESP8266 code on an ESP32",
      "This sketch was written for the ESP8266.", "Replace ESP8266WiFi.h with WiFi.h (and ESP8266WebServer.h with WebServer.h).", 3)
_rule("no_setup_loop", r"undefined reference to `(?:setup|loop)\(\)'", "setup()/loop() missing",
      "The main file is not in src/ or setup()/loop() is misspelled.", "Put main.cpp in src/ and define void setup() and void loop().", 3)
_rule("undefined_ref", r"undefined reference to `", "Linker error: undefined reference",
      "A function is declared but never defined, or a library is missing.", "Check the name/spelling and that the library is in lib_deps.", 1)
_rule("not_declared", r"'([\w:]+)' was not declared in this scope", "Name not declared",
      "Typo, missing #include, or the function is defined later in the file.", "Check spelling; add the #include or a prototype.", 1)
_rule("connect_fail", r"Failed to connect to|No serial data received|Wrong boot mode detected", "Cannot connect to the chip",
      "The chip is not in download mode, the cable is charge-only, or another program holds the port.",
      "1. Put the board in download mode: hold BOOT, tap RESET, release BOOT.\n2. Press the refresh button (⟳) next to the port box and pick the port again - with native USB the COM number can change.\n3. Set the Chip box to your chip (e.g. ESP32-S3), not 'auto'.\n4. PlatformIO project: Run → Adapt project for the selected chip, then press Upload (F8).\n5. MicroPython only: Firmware tab → One-click install MicroPython.\nStill stuck? Try another USB cable (data cable, not charge-only) or another USB port, and close any other serial monitor.", 3)
_rule("empty_flash", r"invalid header: 0xffffffff|flash read err, 1000", "Flash is empty or has no valid firmware",
      "The board reboots in a loop because nothing valid is flashed.", "1. Put the board in download mode: hold BOOT, tap RESET, release BOOT.\n2. Press the refresh button (⟳) next to the port box and pick the port again - with native USB the COM number can change.\n3. Set the Chip box to your chip (e.g. ESP32-S3), not 'auto'.\n4. PlatformIO project: Run → Adapt project for the selected chip, then press Upload (F8).\n5. MicroPython only: Firmware tab → One-click install MicroPython.\nStill stuck? Try another USB cable (data cable, not charge-only) or another USB port, and close any other serial monitor.", 2)
_rule("brownout", r"Brownout detector was triggered", "Brown-out reset",
      "Supply voltage dipped (weak USB port/cable, Wi-Fi or motor spikes).", "Use a better cable/port or powered hub; add a 100-470 µF capacitor.", 2)
_rule("guru", r"Guru Meditation Error|panic'ed", "Crash (Guru Meditation)",
      "The program accessed bad memory or hit an unhandled exception.", "Decode the backtrace (Problems → Decode) to find the line.", 2)
_rule("stack_overflow", r"Stack canary watchpoint|stack overflow", "Stack overflow",
      "A task used more stack than it has.", "Avoid big local arrays; add -DARDUINO_LOOP_STACK_SIZE=16384 or use heap/PSRAM.", 3)
_rule("psram_missing", r"PSRAM ID read error|PSRAM chip not found", "PSRAM not found",
      "Firmware expects PSRAM that the chip/module or memory_type setting does not match.",
      "Match board_build.arduino.memory_type to your module (N16R8 = qio_opi; N8R2 = qio_qspi) or remove -DBOARD_HAS_PSRAM.", 2)
_rule("partition_small", r"program size.*greater than maximum|region `(?:iram0_0_seg|drom0_0_seg)' overflowed|text section exceeds", "Firmware too big for the partition",
      "The app does not fit the partition.", "Use a bigger partition table (e.g. default_16MB.csv / huge_app.csv) or shrink the code.", 2)
_rule("dram_overflow", r"region `dram0_0_seg' overflowed", "Static RAM overflow",
      "Too much static data for internal RAM.", "Move big buffers to PSRAM (ps_malloc) or heap.", 3)
_rule("pio_python", r"No module named '(?:imp|distutils)'", "PlatformIO incompatible with this Python",
      "An old PlatformIO core runs on a very new Python.", "Use Board → Install / update PlatformIO, or run the IDE with Python 3.11-3.13.", 2)
_rule("mp_oserror", r"OSError: \[Errno (\d+)\]", "MicroPython OSError",
      "A hardware or file operation failed (errno 116 = timeout, 19 = no device, 2 = file missing, 12 = out of memory).",
      "Check wiring/pull-ups/addresses for the device you are talking to.", 1)
_rule("mp_import", r"ImportError: no module named '(\w+)'", "MicroPython module missing",
      "That module is not in the firmware or on the board's filesystem.", "Upload the .py file to the board (Board tab) or use mip.install().", 1)
_rule("mp_memory", r"MemoryError", "Out of memory", "Heap is exhausted.", "Call gc.collect(), use smaller buffers or a PSRAM firmware build.", 1)
_rule("invalid_ini", r"InvalidProjectConfError|Invalid '[^']*platformio\.ini'", "platformio.ini is not a valid config file",
      "PlatformIO cannot read this project's platformio.ini - it must contain settings like [env:...], board = ..., not program code (the file may have been overwritten or saved with the wrong content).",
      "Press Explain / Fix and choose Yes: the IDE saves your current file as platformio.ini.bak and writes a valid platformio.ini for the selected chip. Then press Build. Your C++ code belongs in src/main.cpp.", 4)
_rule("no_venv", r"ensurepip is not available|No module named venv|python3-venv", "Python 'venv' package missing",
      "Linux splits the venv module into its own package, and the IDE needs it to install PlatformIO privately.",
      "Open a terminal and run:  sudo apt install python3-venv   (Fedora: sudo dnf install python3-virtualenv). Then Board → Install / update PlatformIO.", 4)
_rule("idf5_api", r"wifi_sta_mac_ip_list_t|esp_wifi_ap_get_sta_list_with_ip|esp_netif_pair_mac_ip_t|'(?:ESP_ARDUINO_VERSION_MAJOR|WiFi\.(?:setTxPower)).*not declared", "Needs a newer ESP32 Arduino core (3.x)",
      "PlatformIO's official ESP32 platform is stuck on Arduino core 2.x. This code uses features that only exist in core 3.x (the one the Arduino IDE ships today).",
      "Press Explain / Fix and choose Yes: the IDE switches this project's platform to pioarduino (Arduino core 3.x). The first build downloads a lot, then it is fast.", 3)
_rule("py_in_cpp", r"'(?:import|from|print)' does not name a type|expected unqualified-id before '(?:import|from)'", "Python code inside a C++ sketch",
      "Lines like 'import time' or 'print(...)' are Python and cannot be compiled as C++.",
      "Delete the Python lines at the line shown (often the old sample text left in the editor).", 3)
_rule("port_gone", r"could not open port.*(?:FileNotFoundError|cannot find the file|No such file)|FileNotFoundError.*could not open port", "Port not found (board reset or unplugged)",
      "The selected COM/tty port no longer exists. Boards with native USB drop the port and bring it back (often with another number) whenever they reset.",
      "1. Put the board in download mode: hold BOOT, tap RESET, release BOOT.\n2. Press the refresh button (⟳) next to the port box and pick the port again - with native USB the COM number can change.\n3. Set the Chip box to your chip (e.g. ESP32-S3), not 'auto'.\n4. PlatformIO project: Run → Adapt project for the selected chip, then press Upload (F8).\n5. MicroPython only: Firmware tab → One-click install MicroPython.\nStill stuck? Try another USB cable (data cable, not charge-only) or another USB port, and close any other serial monitor.", 4)
_rule("port_busy", r"could not open port|Could not open|Permission(?:Error| denied)|Access is denied|port is busy", "Serial port busy or no permission",
      "Another program uses the port, or (Linux) your user is not in the 'dialout' group.",
      "Close other monitors. Linux: sudo usermod -aG dialout $USER, then log out/in. (Arch: group 'uucp')", 2)
_rule("wrong_chip", r"This chip is (ESP[\w\-]+) not|Wrong --chip", "Wrong chip selected",
      "The Chip box does not match the connected board.", "Choose the correct chip in the toolbar (or 'auto').", 3)
_rule("unknown_board", r"Unknown board ID", "Unknown PlatformIO board", "The board name in platformio.ini does not exist.",
      "Use the Chip box + 'Adapt project' to write a valid board.", 2)
_rule("watchdog", r"Task watchdog got triggered|Interrupt wdt timeout", "Watchdog reset",
      "A task blocked for too long.", "Add delay(1)/yield() in long loops.", 1)
_rule("baud_fail", r"Packet content transfer stopped|Invalid head of packet|Serial data stream stopped", "Flash speed too high",
      "Cable or adapter cannot keep up with this baud rate.", "The IDE retries slower automatically; or pick 460800 / 115200.", 2)
_rule("no_upload_port", r"Please specify .upload_port", "No upload port", "No board port was selected.", "Pick a port and press Upload.", 1)


def diagnose_all(text, scope="any"):
    out = []
    for rx, sc, d in _DIAG_RULES:
        m = rx.search(text or "")
        if m:
            out.append((d.prio, d, m))
    return sorted(out, key=lambda x: -x[0])


def diagnose_best(text, scope="any"):
    r = diagnose_all(text, scope)
    if not r:
        return None
    prio, d, m = r[0]
    d = Diag(d.id, d.title, d.why, d.fix, d.prio, d.fixes)
    if d.id == "missing_header":
        d.fixes = [("Search library for this header", "lib", dict(header=m.group(1)))]
    elif d.id == "idf5_api":
        d.fixes = [("Switch to the pioarduino platform (Arduino core 3.x)", "ini_platform", {})]
    elif d.id == "invalid_ini":
        d.fixes = [("Replace with a valid platformio.ini", "ini", {})]
    elif d.id == "mp_oserror":
        code = m.group(1)
        names = {"116": "ETIMEDOUT - I2C/SPI/UART device did not answer (check wiring, address, pull-ups)",
                 "19": "ENODEV - no such device / pin", "2": "ENOENT - file or folder not found",
                 "12": "ENOMEM - out of memory", "5": "EIO - I/O error", "110": "ETIMEDOUT (network)"}
        d.title = "OSError %s" % code
        d.why = names.get(code, d.why)
    return d


BT_RX = re.compile(r"0x4[0-9a-fA-F]{7}(?::0x[0-9a-fA-F]{8})?")


def parse_backtrace(line):
    m = re.search(r"Backtrace:\s*(.*)", line)
    return [x.split(":")[0] for x in BT_RX.findall(m.group(1))] if m else []


def suggest_names(bad, src):
    import difflib
    return difflib.get_close_matches(bad, sorted(set(re.findall(r"[A-Za-z_]\w+", src))), 1, 0.7) if False else \
        [w for w in difflib.get_close_matches(bad, sorted(set(re.findall(r"[A-Za-z_]\w+", src)) - {bad}), 3, 0.75)]


class Problem:
    def __init__(self, sev, msg, file, line, col, diag, origin):
        self.sev, self.msg, self.file, self.line, self.col, self.diag, self.origin = sev, msg, file, line, col, diag, origin
        self.count, self.notes, self.extra = 1, [], {}


_KEY_RX = re.compile(r"venv|ensurepip|error|fail|fatal|panic|guru|brownout|watchdog|invalid|packet|wrong|overflow|undefined|permission|denied|port|memory|boot|psram|stack|conf|chip|baud|upload", re.I)
_GCC_RX = re.compile(r"^(?P<f>(?:[A-Za-z]:[\\/])?[^:\n]+?):(?P<l>\d+):(?:(?P<c>\d+):)? (?P<s>fatal error|error|warning|note): (?P<m>.*)$")
_PYTB_RX = re.compile(r'^\s*File "(?P<f>[^"]+)", line (?P<l>\d+)')


class ProblemCollector:
    """Feed output lines; get events [('new'|'update', Problem)]. Identical repeated errors are merged (count)."""

    def __init__(self, origin="build"):
        self.origin, self.last, self.seen, self.pyloc, self.bt = origin, None, {}, None, []

    def _emit(self, sev, msg, file, line, col, diag_text):
        key = (sev, msg, file, line)
        if key in self.seen:
            p = self.seen[key]
            p.count += 1
            self.last = p
            return [("update", p)]
        p = Problem(sev, msg, file, line, col, diagnose_best(diag_text or msg), self.origin)
        self.seen[key] = self.last = p
        return [("new", p)]

    def feed(self, raw):
        ln = ANSI.sub("", raw).rstrip("\r\n")
        if ln.startswith("Exception ignored in") or "atexit callback" in ln:
            return []
        bt = parse_backtrace(ln)
        if bt:
            self.bt = bt
            return []
        m = _GCC_RX.match(ln)
        if m:
            s = m.group("s")
            if s == "note":
                if self.last:
                    self.last.notes.append(m.group("m"))
                return []
            ev = self._emit("warning" if s == "warning" else "error", m.group("m"), m.group("f"), int(m.group("l")),
                            int(m.group("c") or 1), ln)
            return ev
        m = _PYTB_RX.match(ln)
        if m:
            self.pyloc = (m.group("f"), int(m.group("l")))
            return []
        if re.match(r"^\w*(?:Error|Exception)\b.*:|^(?:OSError|ImportError|MemoryError)", ln) and self.pyloc:
            f, l = self.pyloc
            self.pyloc = None
            return self._emit("error", ln.strip(), f, l, 1, ln)
        if len(ln) > 600 or not _KEY_RX.search(ln):
            return []
        d = diagnose_best(ln)
        if d and d.prio >= 1 and (d.id in ("connect_fail", "empty_flash", "brownout", "guru", "stack_overflow",
                                           "psram_missing", "partition_small", "dram_overflow", "port_busy", "port_gone", "invalid_ini", "no_venv",
                                           "watchdog", "baud_fail", "wrong_chip", "unknown_board", "pio_python",
                                           "no_upload_port", "undefined_ref", "mp_memory")):
            ev = self._emit("error", ln.strip()[:200], None, None, None, ln)
            if d.id == "guru" and self.bt:
                self.last.extra["bt"] = self.bt
            return ev
        return []


def _wm_guard():
    """Soft integrity check: warns (never blocks) when the credit/notice text was altered."""
    if not credit_ok():
        IDE_LOG.warn("Credit/notice altered - this is not the original copy by Advik Kenjale.")


if __name__ == "__main__":
    _wm_guard()
    enable_dpi_awareness()
    App().mainloop()
