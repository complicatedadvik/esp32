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


