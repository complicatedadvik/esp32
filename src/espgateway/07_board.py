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


