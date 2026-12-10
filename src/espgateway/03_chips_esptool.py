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


