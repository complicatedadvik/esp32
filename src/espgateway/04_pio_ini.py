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


