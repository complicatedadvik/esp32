#!/usr/bin/env python3
"""Build the single-file espgateway.py from src/ (fragments + firmware).

    python tools/build.py            # writes espgateway.py next to this tools/ folder
    python tools/build.py --check    # exit 1 if the committed espgateway.py differs from a fresh build

Safety rails (lesson learned: a bulk regex edit once silently deleted the 1.5 MB firmware):
  * the firmware lives in src/firmware/ and is injected here, never edited inside the big file;
  * its SHA-256 is verified against src/firmware/*.sha256 AND against FW_SHA256 in the source;
  * the built file must contain the blob, compile, and be at least MIN_BYTES long.
[AK-WM] espgateway - Advik Kenjale. Credit and licence text must stay in the output.
"""
import base64, hashlib, os, py_compile, re, sys, tempfile, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src", "espgateway")
FW_DIR = os.path.join(ROOT, "src", "firmware")
OUT = os.path.join(ROOT, "espgateway.py")
MIN_BYTES = 1_500_000          # the firmware alone is ~1.57 MB of base64
FW_FRAGMENT = "10_firmware.py"  # the fragment after which the blob is placed


def read(p):
    with open(p, "rb") as f:
        return f.read().decode("utf-8")


def firmware_block():
    payload = read(os.path.join(FW_DIR, "esp32s3_micropython.b64"))
    want = read(os.path.join(FW_DIR, "esp32s3_micropython.sha256")).strip()
    raw = zlib.decompress(base64.b64decode("".join(payload.split())))
    got = hashlib.sha256(raw).hexdigest()
    if got != want:
        sys.exit("build: firmware checksum mismatch (%s != %s)" % (got, want))
    return 'FW_B64 = """\n' + payload + '"""\n', got


def build():
    names = sorted(n for n in os.listdir(SRC) if n.endswith(".py"))
    if FW_FRAGMENT not in names:
        sys.exit("build: missing fragment " + FW_FRAGMENT)
    blk, sha = firmware_block()
    parts = []
    for n in names:
        parts.append(read(os.path.join(SRC, n)))
        if n == FW_FRAGMENT:
            parts.append(blk)
    text = "".join(parts)
    m = re.search(r'^FW_SHA256 = "([0-9a-f]{64})"', text, re.M)
    if not m or m.group(1) != sha:
        sys.exit("build: FW_SHA256 in the source (%s) does not match the firmware file (%s)" % (m and m.group(1), sha))
    if len(text.encode("utf-8")) < MIN_BYTES or text.count('FW_B64 = """') != 1:
        sys.exit("build: output is too small or has no firmware blob - refusing to write it")
    for needle in ("By Advik Kenjale", "[AK-WM]", "def credit_ok"):
        if needle not in text:
            sys.exit("build: credit marker missing: " + needle)
    return text


def main():
    text = build()
    data = text.encode("utf-8")
    if "--check" in sys.argv:
        cur = open(OUT, "rb").read() if os.path.exists(OUT) else b""
        if cur != data:
            sys.exit("build --check: espgateway.py is out of date; run tools/build.py")
        print("build --check: espgateway.py is up to date (%d bytes)" % len(data))
        return
    tmp = os.path.join(tempfile.gettempdir(), "espgateway_build_check.py")
    with open(tmp, "wb") as f:
        f.write(data)
    py_compile.compile(tmp, doraise=True)
    with open(OUT, "wb") as f:
        f.write(data)
    print("built %s  %d bytes  sha256 %s" % (OUT, len(data), hashlib.sha256(data).hexdigest()))


if __name__ == "__main__":
    main()
