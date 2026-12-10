

# ================================================================ libraries · examples · self-test ==
# [AK-WM] espgateway - Advik Kenjale
FW_SHA256 = "ab24eadfe3ef0e6ee38834d730e648def7cd82f3fa51ee0bbc59c29a6e1bd176"  # checked before every flash

# header -> PlatformIO registry name(s). Built-in Arduino-ESP32 libraries (WiFi, Wire, SPI ...) need nothing.
LIB_MAP = {
    "Adafruit_NeoPixel.h": "adafruit/Adafruit NeoPixel",
    "Adafruit_GFX.h": "adafruit/Adafruit GFX Library",
    "Adafruit_SSD1306.h": "adafruit/Adafruit SSD1306",
    "Adafruit_Sensor.h": "adafruit/Adafruit Unified Sensor",
    "Adafruit_BME280.h": "adafruit/Adafruit BME280 Library",
    "Adafruit_BMP280.h": "adafruit/Adafruit BMP280 Library",
    "Adafruit_MPU6050.h": "adafruit/Adafruit MPU6050",
    "Adafruit_ST7735.h": "adafruit/Adafruit ST7735 and ST7789 Library",
    "Adafruit_ILI9341.h": "adafruit/Adafruit ILI9341",
    "Adafruit_PWMServoDriver.h": "adafruit/Adafruit PWM Servo Driver Library",
    "RTClib.h": "adafruit/RTClib",
    "DHT.h": "adafruit/DHT sensor library",
    "PubSubClient.h": "knolleary/PubSubClient",
    "ArduinoJson.h": "bblanchon/ArduinoJson",
    "FastLED.h": "fastled/FastLED",
    "TFT_eSPI.h": "bodmer/TFT_eSPI",
    "U8g2lib.h": "olikraus/U8g2",
    "OneWire.h": "paulstoffregen/OneWire",
    "DallasTemperature.h": "milesburton/DallasTemperature",
    "LiquidCrystal_I2C.h": "marcoschwartz/LiquidCrystal_I2C",
    "WiFiManager.h": "tzapu/WiFiManager",
    "ESP32Servo.h": "madhephaestus/ESP32Servo",
    "AsyncTCP.h": "ESP32Async/AsyncTCP",
    "ESPAsyncWebServer.h": ["ESP32Async/AsyncTCP", "ESP32Async/ESPAsyncWebServer"],
    "NTPClient.h": "arduino-libraries/NTPClient",
    "TinyGPSPlus.h": "mikalhart/TinyGPSPlus",
    "ElegantOTA.h": "ayushsharma82/ElegantOTA",
    "WebSocketsServer.h": "links2004/WebSockets",
    "WebSocketsClient.h": "links2004/WebSockets",
    "LoRa.h": "sandeepmistry/LoRa",
    "ESP32Time.h": "fbiego/ESP32Time",
    "HX711.h": "bogde/HX711",
    "IRremote.h": "z3t0/IRremote",
    "MFRC522.h": "miguelbalboa/MFRC522",
}
INC_RX = re.compile(r'^\s*#\s*include\s*[<"]([^>"]+)[>"]', re.M)


def libs_for_source(src):
    """Registry names for every known third-party #include in `src` (pure)."""
    out = []
    for h in INC_RX.findall(src or ""):
        v = LIB_MAP.get(h) or LIB_MAP.get(os.path.basename(h))
        for spec in ([v] if isinstance(v, str) else (v or [])):
            if spec not in out:
                out.append(spec)
    return out


def apply_libs(ini_text, env, specs):
    """Add missing libraries to lib_deps of `env`. Returns (new_text, [added]) - unchanged if nothing to add (pure)."""
    t, added = ini_text, []
    for sp in specs:
        n = ini_add_item(t, env, "lib_deps", sp)
        if n is None:
            return ini_text, []
        if n != t:
            added.append(sp)
            t = n
    return t, added


def esp_args(job, major):
    """Rename only the esptool command and --options for esptool 5; paths/offsets stay exactly as given (pure)."""
    return [esp_name(a, major) if (k == 0 or a.startswith("--")) else a for k, a in enumerate(job)]


EXAMPLES = [
    ("Arduino C++", [
        ("Wi-Fi scanner", r"""#include <WiFi.h>

void setup() {
  Serial.begin(115200);
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  delay(100);
}

void loop() {
  Serial.println("Scanning...");
  int n = WiFi.scanNetworks();
  if (n <= 0) {
    Serial.println("No networks found");
  } else {
    for (int i = 0; i < n; i++) {
      Serial.printf("%2d  %-32s  %4d dBm  ch %d\n", i + 1, WiFi.SSID(i).c_str(), WiFi.RSSI(i), WiFi.channel(i));
    }
  }
  WiFi.scanDelete();
  delay(5000);
}
"""),
        ("Wi-Fi access point + web page", r"""#include <WiFi.h>
#include <WebServer.h>

const char* AP_SSID = "espgateway";
const char* AP_PASS = "12345678";   // at least 8 characters, or NULL for an open network

WebServer server(80);

void handleRoot() {
  String page = "<h1>Hello from ESP32!</h1><p>Uptime: ";
  page += String(millis() / 1000);
  page += " s</p>";
  server.send(200, "text/html", page);
}

void setup() {
  Serial.begin(115200);
  WiFi.mode(WIFI_AP);
  WiFi.softAP(AP_SSID, AP_PASS);
  Serial.println("Join the Wi-Fi network and open this address:");
  Serial.println(WiFi.softAPIP());
  server.on("/", handleRoot);
  server.begin();
}

void loop() {
  server.handleClient();
}
"""),
        ("I2C scanner", r"""#include <Wire.h>

void setup() {
  Serial.begin(115200);
  Wire.begin();   // default pins; use Wire.begin(SDA, SCL) to choose your own
}

void loop() {
  int found = 0;
  for (uint8_t addr = 1; addr < 127; addr++) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) {
      Serial.printf("Found device at 0x%02X\n", addr);
      found++;
    }
  }
  if (!found) Serial.println("No I2C devices found");
  delay(3000);
}
"""),
        ("Chip, flash and PSRAM info", r"""void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.printf("Chip: %s rev %d, %d core(s) @ %d MHz\n", ESP.getChipModel(), ESP.getChipRevision(), ESP.getChipCores(), ESP.getCpuFreqMHz());
  Serial.printf("Flash: %u bytes\n", ESP.getFlashChipSize());
  Serial.printf("Heap free: %u / %u bytes\n", ESP.getFreeHeap(), ESP.getHeapSize());
  Serial.printf("PSRAM: %s, %u bytes (free %u)\n", psramFound() ? "yes" : "no", ESP.getPsramSize(), ESP.getFreePsram());
}

void loop() {}
"""),
        ("Serial echo", r"""void setup() {
  Serial.begin(115200);
  Serial.println("Type something and press Send:");
}

void loop() {
  while (Serial.available()) {
    Serial.write(Serial.read());
  }
}
"""),
    ]),
    ("MicroPython", [
        ("Blink the onboard RGB LED (S3)", r"""import time
import neopixel
from machine import Pin

# Onboard RGB LED: GPIO48 on DevKitC-1 v1.0, GPIO38 on v1.1 - change it if nothing lights up
np = neopixel.NeoPixel(Pin(48), 1)

while True:
    for colour in ((40, 0, 0), (0, 40, 0), (0, 0, 40)):
        np[0] = colour
        np.write()
        time.sleep(0.4)
"""),
        ("Wi-Fi scanner", r"""import network

wlan = network.WLAN(network.STA_IF)
wlan.active(True)
for ssid, bssid, channel, rssi, auth, hidden in wlan.scan():
    print("%-32s ch %2d  %4d dBm" % (ssid.decode(), channel, rssi))
"""),
        ("Wi-Fi access point", r"""import network

ap = network.WLAN(network.AP_IF)
ap.active(True)
ap.config(essid="espgateway", password="12345678", authmode=network.AUTH_WPA_WPA2_PSK)
print("Access point ready:", ap.ifconfig())
"""),
        ("I2C scanner", r"""from machine import I2C, Pin

i2c = I2C(0, scl=Pin(9), sda=Pin(8))   # change the pins to match your wiring
print("I2C devices:", [hex(a) for a in i2c.scan()])
"""),
        ("Memory info", r"""import gc
import micropython

gc.collect()
print("Free heap:", gc.mem_free(), "bytes")
micropython.mem_info()
"""),
    ]),
]


def selftest():
    """`python espgateway.py --selftest` - checks that the file itself is intact. Exit code 0 = all good."""
    import zlib, base64, hashlib, tempfile
    res = []

    def check(name, fn):
        try:
            ok = bool(fn())
        except Exception as e:
            ok, name = False, "%s (%s: %s)" % (name, type(e).__name__, e)
        res.append((name, ok))
    check("author credit and notice intact", credit_ok)
    check("embedded MicroPython firmware matches its checksum",
          lambda: hashlib.sha256(zlib.decompress(base64.b64decode(FW_B64))).hexdigest() == FW_SHA256)
    check("esptool 5 renaming leaves file paths alone",
          lambda: esp_args(["write_flash", "-z", "0x0", "/tmp/my_fw/a_b.bin"], 5) == ["write-flash", "-z", "0x0", "/tmp/my_fw/a_b.bin"])
    check("error doctor knows the common failures",
          lambda: all((diagnose_best(t) or Diag("", "", "", "")).id == i for t, i in (
              ("invalid header: 0xffffffff", "empty_flash"), ("Failed to connect to ESP32-S3", "connect_fail"),
              ("could not open port 'COM7': FileNotFoundError(2, 'x')", "port_gone"),
              ("InvalidProjectConfError: Invalid 'x/platformio.ini'", "invalid_ini"))))
    check("libraries are detected from #include lines",
          lambda: libs_for_source('#include <Adafruit_NeoPixel.h>\n#include <WiFi.h>\n') == ["adafruit/Adafruit NeoPixel"])
    check("platformio.ini library editing is idempotent", lambda: (
        lambda a: a[1] == ["adafruit/Adafruit NeoPixel"] and apply_libs(a[0], "e", ["adafruit/Adafruit NeoPixel"])[1] == [])(
        apply_libs("[env:e]\nboard = x\n", "e", ["adafruit/Adafruit NeoPixel"])))

    def uploads():
        tmp = tempfile.mkdtemp()
        items = [(tmp + "/a/b.txt", b"hi\n" * 900), (tmp + "/bin", bytes(range(256)) * 20)]
        ns = {}
        for code, _ in put_plan(items, max_code=3000):
            exec(code, ns)
        return all(open(p, "rb").read() == d for p, d in items)
    check("file upload scripts reproduce files byte for byte", uploads)
    check("every MicroPython example is valid Python", lambda: all(
        compile(code, t, "exec") for g, items in EXAMPLES if g == "MicroPython" for t, code in items))
    check("examples are present", lambda: sum(len(i) for _, i in EXAMPLES) >= 8)
    check("circuit view: real header sizes (S3 22+22, ESP32 15+15)",
          lambda: [len(r) for _, r in BOARDS["esp32s3_devkitc1"]["rows"]] == [22, 22] and [len(r) for _, r in BOARDS["esp32_devkit_v1"]["rows"]] == [15, 15])
    sample = "#include <Adafruit_SSD1306.h>\n#define LED_PIN 4\nvoid setup(){ Wire.begin(8, 9); pinMode(LED_PIN, OUTPUT); }"
    check("circuit view: parts detected from code",
          lambda: {p["type"] for p in detect_circuit(sample, "cpp", "esp32s3_devkitc1")} == {"oled", "led"})
    check("circuit view: reserved pins and double use are flagged", lambda: len(check_circuit("esp32s3_devkitc1", [
        dict(type="led", name="a", pins={"SIG": 35}), dict(type="led", name="b", pins={"SIG": 4}), dict(type="buzzer", name="c", pins={"SIG": 4})])) >= 2)

    def layout_ok():
        parts = detect_circuit(sample, "cpp", "esp32s3_devkitc1")
        layout_parts("esp32s3_devkitc1", parts)
        return all(abs(q["pos"][1]) > 20 for q in parts) and len(compute_wires("esp32s3_devkitc1", parts)) >= 4
    check("circuit editor: parts are placed clear of the board and wired", layout_ok)
    width = max(len(n) for n, _ in res)
    for n, ok in res:
        print("%s  %s" % ("PASS" if ok else "FAIL", n.ljust(width)))
    bad = [n for n, ok in res if not ok]
    print("\n%d/%d checks passed" % (len(res) - len(bad), len(res)))
    return 1 if bad else 0


