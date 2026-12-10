"""Shared test helpers (standard library + optional Pillow). [AK-WM] espgateway - Advik Kenjale"""
import importlib.util, os, sys, tempfile, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_HOME = tempfile.mkdtemp(prefix="eg-test-home-")
os.environ["HOME"] = _HOME            # the app writes ~/.esp32_fast.json; never touch the real one
os.environ["USERPROFILE"] = _HOME
_MOD = None


def eg():
    """The built single-file espgateway.py, imported once (never executes its __main__ block)."""
    global _MOD
    if _MOD is None:
        path = os.path.join(ROOT, "espgateway.py")
        spec = importlib.util.spec_from_file_location("espgateway_under_test", path)
        _MOD = importlib.util.module_from_spec(spec)
        sys.modules["espgateway_under_test"] = _MOD
        spec.loader.exec_module(_MOD)
    return _MOD


def have_display():
    if not os.environ.get("DISPLAY") and sys.platform.startswith("linux"):
        return False
    try:
        import tkinter
        r = tkinter.Tk()
        r.destroy()
        return True
    except Exception:
        return False


needs_display = unittest.skipUnless(have_display(), "needs a display (run under xvfb-run)")


def pump(widget, ms=60):
    """Run the Tk event loop for a short time so idle callbacks and redraws happen."""
    end = time.time() + ms / 1000.0
    while time.time() < end:
        widget.update()
        time.sleep(0.005)
    widget.update()


def press(widget, keysym, state=0):
    """Real key event through Tk's binding machinery (what a user's keyboard does)."""
    widget.focus_force()
    widget.update()
    widget.event_generate("<KeyPress>", keysym=keysym, state=state)
    widget.event_generate("<KeyRelease>", keysym=keysym, state=state)
    widget.update()


CTRL, SHIFT = 0x4, 0x1


def ctrl(widget, key, shift=False):
    """Ctrl+<key> as a real key sequence. Tk's modifier state is sent explicitly."""
    widget.focus_force()
    widget.update()
    widget.event_generate("<Control-%s>" % (key.upper() if shift else key.lower()))
    widget.update()


def grab(widget, path):
    """Screenshot of one window from the X display (Pillow required). Returns the PIL image or None."""
    try:
        from PIL import ImageGrab
    except ImportError:
        return None
    widget.update_idletasks()
    widget.update()
    x, y, w, h = widget.winfo_rootx(), widget.winfo_rooty(), widget.winfo_width(), widget.winfo_height()
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h), xdisplay=os.environ.get("DISPLAY"))
    img.save(path)
    return img


def image_diff(a, b):
    """Fraction of pixels that differ noticeably (sizes must match)."""
    from PIL import ImageChops
    if a.size != b.size:
        return 1.0
    d = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).convert("L").point(lambda v: 255 if v > 24 else 0)
    return sum(1 for v in d.getdata() if v) / float(a.size[0] * a.size[1])


class FakeSerial:
    """Simulated pyserial port. mode: 'silent' | 'bootloop' | 'repl' (answers the raw-REPL handshake)."""
    BOOT = (b"ets Jul 29 2019 12:21:46\r\nrst:0x3 (SW_RESET),boot:0x8 (SPI_FAST_FLASH_BOOT)\r\n"
            b"Guru Meditation Error: Core 1 panic'ed (LoadProhibited)\r\n")

    def __init__(self, mode="silent"):
        self.mode, self.is_open, self.port, self.baudrate, self.timeout = mode, False, None, 115200, 0.05
        self.dtr = self.rts = False
        self._out = bytearray()
        self.written = bytearray()
        self.closed_at = None

    def open(self):
        self.is_open = True

    def close(self):
        self.is_open, self.closed_at = False, time.time()

    @property
    def in_waiting(self):
        if self.mode == "bootloop":
            return len(self.BOOT)
        return len(self._out)

    def read(self, n=1):
        if not self.is_open:
            raise OSError("port closed")
        if self.mode == "bootloop":
            time.sleep(0.002)
            return self.BOOT
        if self._out:
            d, self._out = bytes(self._out[:n]), self._out[n:]
            return d
        time.sleep(self.timeout)
        return b""

    def write(self, data):
        self.written += data
        if self.mode == "repl" and b"\x01" in data and b"\x05A" not in data:
            self._out += b"raw REPL; CTRL-B to exit\r\n>"
        return len(data)

    def reset_input_buffer(self):
        self._out = bytearray()
