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
_rule("no_esptool", r"No module named '?esptool'?", "esptool is not installed for this Python",
      "Flashing needs the esptool package, and it is missing from the Python that runs this IDE.",
      "Open a terminal and run:  pip install esptool   (if Linux says 'externally-managed-environment': pip install --break-system-packages esptool, or sudo apt install esptool). Then try again.", 4)
_rule("lib_unknown", r"UnknownPackageError|Could not find the package with", "Library name not found in the registry",
      "A name in lib_deps does not exist in the PlatformIO registry (typo, or the library was renamed).",
      "Open platformio.ini, fix the name in lib_deps, or search https://registry.platformio.org for the right one.", 3)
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
                                           "psram_missing", "partition_small", "dram_overflow", "port_busy", "port_gone", "invalid_ini", "no_venv", "no_esptool", "lib_unknown",
                                           "watchdog", "baud_fail", "wrong_chip", "unknown_board", "pio_python",
                                           "no_upload_port", "undefined_ref", "mp_memory")):
            ev = self._emit("error", ln.strip()[:200], None, None, None, ln)
            if d.id == "guru" and self.bt:
                self.last.extra["bt"] = self.bt
            return ev
        return []


