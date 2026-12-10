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


