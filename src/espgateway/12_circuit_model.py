# ============================================================================ circuit model (pure logic) ==
# [AK-WM] espgateway - Advik Kenjale
def _parse_row(spec):
    out = []
    for tok in spec.split():
        if ":" in tok:
            nm, g = tok.split(":")
            out.append((nm, "gpio", int(g)))
        elif tok == "3V3":
            out.append(("3V3", "3v3", None))
        elif tok in ("5V", "VIN"):
            out.append((tok, "5v", None))
        elif tok == "GND":
            out.append(("GND", "gnd", None))
        elif tok in ("RST", "EN"):
            out.append((tok, "rst", None))
        else:
            out.append((tok, "gpio", int(tok)))
    return out


_N_S3 = {0: ("warn", "Strapping pin / BOOT button: keep it high while resetting"),
         3: ("warn", "Strapping pin (JTAG source)"), 45: ("warn", "Strapping pin (flash voltage): leave alone"),
         46: ("warn", "Strapping pin (boot messages): leave alone"),
         19: ("warn", "USB D- (native USB port)"), 20: ("warn", "USB D+ (native USB port)"),
         43: ("info", "UART0 TX (serial monitor)"), 44: ("info", "UART0 RX (serial monitor)"),
         48: ("info", "Onboard RGB LED on DevKitC-1 v1.0"), 38: ("info", "Onboard RGB LED on DevKitC-1 v1.1")}
for _g in range(26, 38):
    _N_S3[_g] = ("bad", "Used by the flash / octal PSRAM of N16R8 modules: do not use")
_N_ESP32 = {0: ("warn", "Strapping pin / BOOT button"), 2: ("warn", "Strapping pin, onboard LED on many boards"),
            5: ("warn", "Strapping pin (outputs PWM at boot)"), 12: ("warn", "Strapping pin: must be LOW at boot"),
            15: ("warn", "Strapping pin (boot log)"), 1: ("info", "UART0 TX (serial monitor)"),
            3: ("info", "UART0 RX (serial monitor)"), 21: ("info", "Default I2C SDA"), 22: ("info", "Default I2C SCL"),
            34: ("info", "Input only"), 35: ("info", "Input only"), 36: ("info", "Input only"), 39: ("info", "Input only")}
for _g in range(6, 12):
    _N_ESP32[_g] = ("bad", "Connected to the on-board flash: do not use")

_GENERIC_GPIO = {"esp32c3": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 18, 19, 20, 21],
                 "esp32c6": list(range(0, 24)), "esp32s2": list(range(0, 22)), "esp32h2": [0, 1, 2, 3, 4, 5, 8, 9, 10, 11, 12, 13, 14, 22, 25, 26, 27],
                 "esp32c2": list(range(0, 21)), "esp8266": [0, 2, 4, 5, 12, 13, 14, 15, 16]}

BOARDS = {
    "esp32s3_devkitc1": dict(
        name="ESP32-S3-DevKitC-1 (N16R8, 44 pins)", chip="esp32s3", exact=True, size=(69.6, 25.4), gap=22.86,
        rows=(("J1", _parse_row("3V3 3V3 RST 4 5 6 7 15 16 17 18 8 3 46 9 10 11 12 13 14 5V GND")),
              ("J3", _parse_row("GND TX:43 RX:44 1 2 42 41 40 39 38 37 36 35 0 45 48 47 21 20 19 GND GND"))),
        i2c=(8, 9), rgb=(48, 38), notes=_N_S3, input_only=set(), usb=2, module=(25.5, 18.0)),
    "esp32_devkit_v1": dict(
        name="ESP32 DevKit V1 (30 pins, DOIT)", chip="esp32", exact=True, size=(51.5, 28.5), gap=25.4,
        rows=(("left", _parse_row("EN VP:36 VN:39 34 35 32 33 25 26 27 14 12 13 GND VIN")),
              ("right", _parse_row("23 22 TX0:1 RX0:3 21 19 18 5 TX2:17 RX2:16 4 2 15 GND 3V3"))),
        i2c=(21, 22), rgb=(), notes=_N_ESP32, input_only={34, 35, 36, 39}, usb=1, module=(25.5, 18.0)),
}
for _k, _g in _GENERIC_GPIO.items():
    _h = (len(_g) + 1) // 2
    BOARDS["generic_" + _k] = dict(
        name="Generic %s board (approximate pins)" % _k.replace("esp", "ESP").upper().replace("ESP32", "ESP32-"), chip=_k, exact=False,
        size=(2.54 * (_h + 2) + 12, 25.4), gap=22.86,
        rows=(("A", _parse_row("5V GND " + " ".join(str(x) for x in _g[:_h]))),
              ("B", _parse_row("3V3 GND " + " ".join(str(x) for x in _g[_h:])))),
        i2c=(8, 9) if _k in ("esp32c3", "esp32c6", "esp32s2") else (4, 5), rgb=(), notes={}, input_only=set(), usb=1, module=(20.0, 16.0))

PART_TYPES = {
    "led": dict(label="LED (+ resistor)", size=(6, 10, 6), color="#e53935", roles=[("SIG", "out")], power=("gnd",)),
    "button": dict(label="Push button", size=(12, 5, 12), color="#455a64", roles=[("SIG", "in")], power=("gnd",)),
    "pot": dict(label="Potentiometer", size=(14, 12, 14), color="#1e88e5", roles=[("WIPER", "analog")], power=("3v3", "gnd")),
    "analog": dict(label="Analog sensor (LDR, MQ...)", size=(14, 6, 10), color="#8e24aa", roles=[("AOUT", "analog")], power=("3v3", "gnd")),
    "buzzer": dict(label="Buzzer", size=(12, 9, 12), color="#212121", roles=[("SIG", "out")], power=("gnd",)),
    "relay": dict(label="Relay module", size=(26, 16, 20), color="#1565c0", roles=[("IN", "out")], power=("5v", "gnd")),
    "servo": dict(label="Servo", size=(22, 22, 12), color="#1976d2", roles=[("SIG", "pwm")], power=("5v", "gnd")),
    "neopixel": dict(label="NeoPixel / WS2812", size=(30, 3, 8), color="#fdd835", roles=[("DIN", "out")], power=("5v", "gnd")),
    "dht": dict(label="DHT11 / DHT22", size=(15, 20, 8), color="#4fc3f7", roles=[("DATA", "io")], power=("3v3", "gnd")),
    "ds18b20": dict(label="DS18B20 (1-Wire)", size=(5, 12, 5), color="#37474f", roles=[("DATA", "io")], power=("3v3", "gnd")),
    "hcsr04": dict(label="HC-SR04 ultrasonic", size=(45, 20, 18), color="#1e88e5", roles=[("TRIG", "out"), ("ECHO", "in")], power=("5v", "gnd")),
    "pir": dict(label="PIR motion sensor", size=(32, 24, 24), color="#eceff1", roles=[("OUT", "in")], power=("5v", "gnd")),
    "oled": dict(label="OLED display (I2C)", size=(28, 4, 28), color="#263238", roles=[("SDA", "bus"), ("SCL", "bus")], power=("3v3", "gnd")),
    "i2c": dict(label="I2C sensor / module", size=(18, 3, 14), color="#43a047", roles=[("SDA", "bus"), ("SCL", "bus")], power=("3v3", "gnd")),
    "uart": dict(label="UART device (GPS...)", size=(24, 4, 18), color="#6d4c41", roles=[("ESP_RX", "in"), ("ESP_TX", "out")], power=("3v3", "gnd")),
    "generic": dict(label="Generic part", size=(16, 6, 12), color="#78909c", roles=[("SIG", "io")], power=("3v3", "gnd")),
}
ROLE_COLOR = {"SDA": "#2979ff", "SCL": "#ffd600", "TRIG": "#00e676", "ECHO": "#ff9100", "ESP_RX": "#18ffff", "ESP_TX": "#e040fb"}
RAIL_COLOR = {"3v3": "#ff5252", "5v": "#ff9100", "gnd": "#9e9e9e"}
SIG_COLORS = ["#00e676", "#e040fb", "#18ffff", "#ffea00", "#ff80ab", "#69f0ae"]


def board_gpios(key):
    return sorted({g for _, row in BOARDS[key]["rows"] for _, k, g in row if k == "gpio"})


def default_board_for_chip(chip):
    return {"esp32s3": "esp32s3_devkitc1", "esp32": "esp32_devkit_v1"}.get(chip) or (
        "generic_" + chip if "generic_" + chip in BOARDS else "esp32s3_devkitc1")


# ---------------------------------------------------------------- detect connections from source code ----
_CONST_C = re.compile(r"^\s*(?:#define\s+(\w+)\s+(\d+)\b|(?:static\s+)?(?:const(?:expr)?\s+)?(?:int|uint8_t|byte|gpio_num_t|unsigned\s+int|short|long)\s+(\w+)\s*=\s*(?:GPIO_NUM_)?(\d+)\s*;)", re.M)
_CONST_PY = re.compile(r"^([A-Za-z_]\w*)\s*=\s*(\d+)\s*(?:#.*)?$", re.M)
_HINTS = [("trig", "hcsr04"), ("echo", "hcsr04"), ("servo", "servo"), ("relay", "relay"), ("buzz", "buzzer"), ("speaker", "buzzer"),
          ("pir", "pir"), ("dht", "dht"), ("ldr", "analog"), ("pot", "pot"), ("btn", "button"), ("button", "button"),
          ("switch", "button"), ("led", "led"), ("neo", "neopixel"), ("strip", "neopixel")]
_KIND_OK = {"out": {"led", "relay", "buzzer", "servo", "neopixel", "hcsr04", "generic"},
            "in": {"button", "pir", "hcsr04", "generic"}, "analog": {"pot", "analog", "generic"}}
_I2C_LIBS = [("oled", r"Adafruit_SSD1306|U8g2lib|SSD1306|SH1106|ssd1306"), ("i2c", r"LiquidCrystal_I2C|Adafruit_BME280|Adafruit_BMP280|Adafruit_MPU6050|MPU6050|RTClib|Adafruit_ADS1X15|BH1750|VL53L0X|Adafruit_INA219|Adafruit_AHTX0|Adafruit_SHT31|bme280|bmp280|mpu6050")]


def _consts(src, lang):
    d = {}
    if lang == "python":
        for n, v in _CONST_PY.findall(src):
            d[n] = int(v)
    else:
        for m in _CONST_C.finditer(src):
            d[m.group(1) or m.group(3)] = int(m.group(2) or m.group(4))
    return d


def _pin(tok, consts):
    tok = (tok or "").strip()
    m = re.fullmatch(r"(?:GPIO_NUM_|GPIO|IO)?(\d+)", tok)
    return int(m.group(1)) if m else consts.get(tok)


def detect_circuit(src, lang, board_key):
    """Guess which parts the program expects on which pins. lang: 'cpp' or 'python'. Pure; returns [{type,name,pins}]."""
    b = BOARDS[board_key]
    consts, parts, seen, used = _consts(src, lang), [], set(), set()
    py = lang == "python"
    trig = {}

    def add(typ, name, pins):
        pins = {k: v for k, v in pins.items() if v is not None}
        key = (typ, tuple(sorted(pins.items())))
        if key in seen or not pins:
            return
        seen.add(key)
        parts.append(dict(type=typ, name=name, pins=pins))
        used.update(v for k, v in pins.items() if k not in ("SDA", "SCL"))

    def hint(tok, kind, default):
        nm = tok.strip().lower()
        for frag, typ in _HINTS:
            if frag in nm and typ in _KIND_OK.get(kind, {default}):
                return typ
        return default

    def label(tok, pin):
        return tok.strip() if not re.fullmatch(r"\d+", tok.strip()) else "GPIO%d" % pin
    # I2C bus + devices
    sda_scl = None
    m = (re.search(r"scl\s*=\s*Pin\(\s*(\w+)\s*\).*?sda\s*=\s*Pin\(\s*(\w+)", src, re.S) if py else None)
    if m:
        sda_scl = (_pin(m.group(2), consts), _pin(m.group(1), consts))
    m = (re.search(r"sda\s*=\s*Pin\(\s*(\w+)\s*\).*?scl\s*=\s*Pin\(\s*(\w+)", src, re.S) if py and not sda_scl else None)
    if m:
        sda_scl = (_pin(m.group(1), consts), _pin(m.group(2), consts))
    m = re.search(r"Wire\.begin\(\s*(\w+)\s*,\s*(\w+)", src) if not py else None
    if m:
        sda_scl = (_pin(m.group(1), consts), _pin(m.group(2), consts))
    libs = [(t, re.search(rx, src)) for t, rx in _I2C_LIBS]
    dev = next(((t, mm.group(0)) for t, mm in libs if mm), None)
    if py and re.search(r"SSD1306_I2C|ssd1306", src):
        dev = ("oled", "SSD1306")
    if dev or sda_scl:
        sda, scl = sda_scl if sda_scl and None not in sda_scl else b["i2c"]
        add(dev[0] if dev else "i2c", (dev[1] if dev else "I2C device"), {"SDA": sda, "SCL": scl})
    # servo / NeoPixel / FastLED / DHT / 1-Wire / UART
    if py:
        pats = [(r"NeoPixel\(\s*Pin\(\s*(\w+)\s*\)", "neopixel", "NeoPixel"), (r"DHT(?:11|22)\(\s*Pin\(\s*(\w+)", "dht", "DHT"),
                (r"OneWire\(\s*Pin\(\s*(\w+)", "ds18b20", "DS18B20")]
    else:
        pats = [(r"Adafruit_NeoPixel\s+\w+\s*\(\s*\w+\s*,\s*(\w+)", "neopixel", "NeoPixel"), (r"FastLED\.addLeds\s*<\s*\w+\s*,\s*(\w+)", "neopixel", "FastLED"),
                (r"neopixelWrite\(\s*(\w+)", "neopixel", "NeoPixel"), (r"\bDHT\s+\w+\s*\(\s*(\w+)", "dht", "DHT"),
                (r"OneWire\s+\w+\s*\(\s*(\w+)", "ds18b20", "DS18B20"),
                (r"\w+\.attach\(\s*(\w+)", "servo", "Servo")]
    for rx, typ, nm in pats:
        for mm in re.finditer(rx, src):
            tok = mm.group(1)
            p = _pin(tok, consts)
            if p is None:
                continue
            if typ == "neopixel" and p in b["rgb"] and ("RGB_BUILTIN" in src or "neopixelWrite" in src or py or re.search(r"NeoPixel\s+\w+\s*\(\s*1\s*,", src)):
                continue  # the onboard LED needs no wiring
            if typ == "servo" and not re.search(r"Servo", src):
                continue
            add(typ, label(tok, p) if not re.fullmatch(r"\d+", tok) else nm, {PART_TYPES[typ]["roles"][0][0]: p})
    if not py:
        for mm in re.finditer(r"Serial[12]\.begin\(\s*[^,()]+,\s*[^,()]+,\s*(\w+)\s*,\s*(\w+)\s*\)", src):
            add("uart", "UART device", {"ESP_RX": _pin(mm.group(1), consts), "ESP_TX": _pin(mm.group(2), consts)})
    # generic pins
    gen = ([(r"Pin\(\s*(\w+)\s*,\s*Pin\.OUT", "out"), (r"Pin\(\s*(\w+)\s*,\s*Pin\.IN", "in"), (r"ADC\(\s*Pin\(\s*(\w+)", "analog"),
            (r"PWM\(\s*Pin\(\s*(\w+)", "out")] if py else
           [(r"pinMode\(\s*(\w+)\s*,\s*OUTPUT", "out"), (r"pinMode\(\s*(\w+)\s*,\s*INPUT", "in"), (r"analogRead\(\s*(\w+)", "analog"),
            (r"ledcAttach(?:Pin)?\(\s*(\w+)", "out")])
    for rx, kind in gen:
        for mm in re.finditer(rx, src):
            tok = mm.group(1)
            p = _pin(tok, consts)
            if p is None or p in used:
                continue
            typ = hint(tok, kind, {"out": "led", "in": "button", "analog": "analog"}[kind])
            nm = label(tok, p)
            if typ == "hcsr04":
                trig["ECHO" if "echo" in tok.lower() else "TRIG"] = p
                used.add(p)
                continue
            add(typ, nm, {PART_TYPES[typ]["roles"][0][0]: p})
    if trig:
        add("hcsr04", "HC-SR04", trig)
    return parts


def check_circuit(board_key, parts):
    """List of (severity, text, gpio). severity: bad / warn / info."""
    b, out, uses = BOARDS[board_key], [], {}
    valid = set(board_gpios(board_key))
    for p in parts:
        for role, kind in PART_TYPES[p["type"]]["roles"]:
            g = p["pins"].get(role)
            if g is None:
                out.append(("warn", "%s: pin for %s not chosen" % (p["name"], role), None))
                continue
            uses.setdefault(g, []).append((p, role, kind))
    for g, lst in sorted(uses.items()):
        who = ", ".join("%s/%s" % (p["name"], r) for p, r, _ in lst)
        if valid and g not in valid:
            out.append(("bad", "GPIO%d is not on this board's headers (%s)" % (g, who), g))
        note = b["notes"].get(g)
        if note and note[0] in ("bad", "warn"):
            out.append((note[0], "GPIO%d: %s (%s)" % (g, note[1], who), g))
        bus = {r for _, r, k in lst if k == "bus"}
        if len(lst) > 1 and not (len(bus) == 1 and all(k == "bus" for _, _, k in lst)):
            out.append(("bad", "GPIO%d is used twice: %s" % (g, who), g))
        if g in b["input_only"] and any(k in ("out", "pwm") for _, _, k in lst):
            out.append(("bad", "GPIO%d is input-only but %s needs an output" % (g, who), g))
    return out


def wiring_text(board_key, parts):
    b = BOARDS[board_key]
    where = {}
    for rname, row in b["rows"]:
        for i, (nm, k, g) in enumerate(row):
            if g is not None:
                where[g] = "%s pin %d" % (rname, i + 1)
    lines = ["Board: " + b["name"], ""]
    for p in parts:
        t = PART_TYPES[p["type"]]
        lines.append("%s  (%s)" % (p["name"], t["label"]))
        for role, _ in t["roles"]:
            g = p["pins"].get(role)
            lines.append("    %-8s -> %s" % (role, ("GPIO%d  [%s]" % (g, where.get(g, "?"))) if g is not None else "(not set)"))
        for rail in t["power"]:
            lines.append("    %-8s -> %s" % ({"3v3": "VCC 3V3", "5v": "VCC 5V", "gnd": "GND"}[rail], {"3v3": "3V3", "5v": "5V", "gnd": "GND"}[rail]))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ------------------------------------------------------------------------------------ board pin geometry ----
def pin_positions(board_key):
    """[(row_name, index, label, kind, gpio, (x, y, z))]. Row 0 is at +z, row 1 at -z; x runs from the antenna end (+) to the USB end (-)."""
    b, out = BOARDS[board_key], []
    for r, (rname, row) in enumerate(b["rows"]):
        n, z = len(row), (b["gap"] / 2) * (1 if r == 0 else -1)
        for i, (nm, k, g) in enumerate(row):
            out.append((rname, i, nm, k, g, ((n - 1) * 2.54 / 2 - i * 2.54 + (4 if b["exact"] else 0), 3.2, z)))
    return out


