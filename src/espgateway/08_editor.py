def _master(*parts):
    return re.compile("|".join("(?P<%s>%s)" % (n, p) for n, p in parts), re.M)


def _words(s):
    return r"\b(?:%s)\b" % "|".join(s.split())


_NUM = r"\b(?:0[xX][0-9a-fA-F]+|\d+\.?\d*(?:[eE][-+]?\d+)?)\b"
_DQ = r'"(?:\\.|[^"\\\n])*"?'
_SQ = r"'(?:\\.|[^'\\\n])*'?"
_PY_STR = '"""[\\s\\S]*?(?:"""|\\Z)' + "|" + "'''[\\s\\S]*?(?:'''|\\Z)" + "|" + _DQ + "|" + _SQ

PY_KW = ("False None True and as assert async await break class continue def del elif else except finally "
         "for from global if import in is lambda nonlocal not or pass raise return try while with yield")
PY_BI = ("print len range int str float list dict set tuple bytes bytearray open isinstance super enumerate zip map "
         "filter sorted min max sum abs round input type hasattr getattr setattr id repr hex bin ord chr bool self")
CPP_KW = ("if else for while do switch case break continue return goto default sizeof typedef struct class enum "
          "union namespace using template typename public private protected static const constexpr volatile inline "
          "virtual override new delete this nullptr true false try catch throw extern auto operator explicit "
          "friend mutable HIGH LOW INPUT OUTPUT")
CPP_TY = ("void int char float double long short unsigned signed bool byte uint8_t uint16_t uint32_t uint64_t "
          "int8_t int16_t int32_t int64_t size_t String boolean word IPAddress WiFiClient WebServer")

MASTER = {
    "python": _master(("comment", r"#[^\n]*"), ("string", _PY_STR), ("deco", r"@\w+"), ("number", _NUM),
                      ("func", r"(?<=def )\w+|(?<=class )\w+"), ("kw", _words(PY_KW)),
                      ("builtin", _words(PY_BI)), ("call", r"\b[A-Za-z_]\w*(?=\()")),
    "cpp": _master(("comment", r"//[^\n]*|/\*[\s\S]*?(?:\*/|\Z)"), ("string", _DQ + "|" + _SQ),
                   ("pre", r"^[ \t]*#[ \t]*\w+(?:[ \t]*<[^>\n]*>)?"), ("number", _NUM),
                   ("kw", _words(CPP_KW)), ("type", _words(CPP_TY)), ("call", r"\b[A-Za-z_]\w*(?=\s*\()")),
    "ini": _master(("comment", r"^[ \t]*[;#][^\n]*"), ("kw", r"^\[[^\]\n]*\]"),
                   ("func", r"^[ \t]*[\w.\-]+(?=[ \t]*[=:])")),
    "json": _master(("string", _DQ), ("number", _NUM), ("kw", r"\b(?:true|false|null)\b")),
}
HL_TAGS = ["kw", "builtin", "type", "func", "number", "deco", "pre", "string", "comment"]
EXT_LANG = {".py": "python", ".pyi": "python", ".c": "cpp", ".cc": "cpp", ".cpp": "cpp", ".h": "cpp",
            ".hpp": "cpp", ".ino": "cpp", ".ini": "ini", ".cfg": "ini", ".json": "json"}
COMMENT = {"python": "# ", "cpp": "// ", "ini": "; "}

THEMES = {
    "dark": dict(bg="#1e1e1e", fg="#d4d4d4", sel="#264f78", cur="#2a2d2e", gbg="#252526", gfg="#858585",
                 gcur="#c6c6c6", kw="#569cd6", builtin="#4ec9b0", type="#4ec9b0", func="#dcdcaa",
                 number="#b5cea8", deco="#c586c0", pre="#c586c0", string="#ce9178", comment="#6a9955",
                 cbg="#111111", cfg="#dddddd", err="#f48771", warn="#e5c07b", ok="#6fcf97", loc="#7aa2f7"),
    "light": dict(bg="#ffffff", fg="#1f1f1f", sel="#add6ff", cur="#f2f6fb", gbg="#f3f3f3", gfg="#999999",
                  gcur="#333333", kw="#0000ff", builtin="#267f99", type="#267f99", func="#795e26",
                  number="#098658", deco="#af00db", pre="#af00db", string="#a31515", comment="#008000",
                  cbg="#fafafa", cfg="#222222", err="#c62828", warn="#b26a00", ok="#2e7d32", loc="#1a56db"),
}
IGNORE = {".git", ".pio", "__pycache__", "node_modules", ".DS_Store", ".venv", "venv"}
TEXT_EXT = {".py", ".json", ".txt", ".html", ".css", ".js", ".csv", ".cfg", ".ini", ".md", ".mpy", ".toml", ".yaml"}
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
LOC_RX = re.compile(r"^(?P<f>(?:[A-Za-z]:[\\/])?[^:\n]+?):(?P<l>\d+)(?::(?P<c>\d+))?: (?:fatal )?(?:error|warning|note)")
ERR_RX = re.compile(r"\b(error|fatal|failed|traceback|exception)\b", re.I)
WARN_RX = re.compile(r"\bwarning\b", re.I)
WRITE_RX = re.compile(r"Writing at 0x[0-9a-fA-F]+\.*\s*\((\d+)\s*%\)")


def lang_for(name):
    n = (name or "").lower()
    if n.endswith("platformio.ini"):
        return "ini"
    return EXT_LANG.get(os.path.splitext(n)[1], "text")


# ======================================================= progress parsers ==
class PioProgress:
    """Turns PlatformIO output into (percent, text). Build = 0-62%, upload = 70-100%."""

    def __init__(self, est=None):
        self.n, self.est = 0, est or 0

    def feed(self, line):
        s = line.strip()
        if not s:
            return None
        m = WRITE_RX.search(s)
        if m:
            p = int(m.group(1))
            return dict(pct=72 + 28 * p / 100.0, text="Uploading… %d%%" % p, hide=True)
        if s.startswith("Compiling "):
            self.n += 1
            if self.est:
                pct = min(59.0, 60.0 * self.n / self.est)
            else:
                pct = 59.0 * (1 - math.exp(-self.n / 70.0))
            name = os.path.basename(s.split()[-1].replace("\\", "/"))
            tot = "/%d" % self.est if self.est else ""
            return dict(pct=pct, text="Compiling %d%s: %s" % (self.n, tot, name))
        if s.startswith("Linking"):
            return dict(pct=62, text="Linking…")
        if s.startswith(("Retrieving maximum program size", "Checking size")):
            return dict(pct=65, text="Checking size…")
        if s.startswith("Building .pio"):
            return dict(pct=68, text="Creating firmware image…")
        if s.startswith(("Configuring upload protocol", "Looking for upload port", "Auto-detected")):
            return dict(pct=70, text="Connecting to board…")
        if s.startswith("Uploading"):
            return dict(pct=71, text="Uploading…")
        if "Hard resetting" in s:
            return dict(pct=99, text="Resetting board…")
        if "[SUCCESS]" in s:
            return dict(pct=100, text="Done")
        if re.search(r"Downloading|Installing|Unpacking|Tool Manager|Library Manager|Platform Manager", s):
            return dict(indet=True, text="Installing toolchain / libraries (first run is slow)…")
        if s.startswith("Processing"):
            return dict(indet=True, text="Preparing " + s.split()[1])
        return None


class EspProgress:
    def feed(self, line):
        s = line.strip()
        m = WRITE_RX.search(s)
        if m:
            p = int(m.group(1))
            return dict(pct=p, text="Writing flash… %d%%" % p, hide=True)
        if "Erasing flash" in s:
            return dict(indet=True, text="Erasing flash (takes ~30 s)…")
        if "Connecting" in s:
            return dict(indet=True, text="Connecting to chip…")
        return None


# ================================================================ widgets ==
class LineNumbers(tk.Canvas):
    def __init__(self, master, text, font):
        super().__init__(master, width=44, highlightthickness=0, bd=0)
        self.text, self.font, self._pending = text, font, False
        self.fg, self.curfg = "#888", "#ccc"

    def schedule(self):
        if not self._pending:
            self._pending = True
            self.after_idle(self.redraw)

    def redraw(self):
        self._pending = False
        self.delete("all")
        total = int(self.text.index("end-1c").split(".")[0])
        w = self.font.measure("0") * max(3, len(str(total))) + 16
        if int(self.cget("width")) != w:
            self.configure(width=w)
        cur = int(self.text.index("insert").split(".")[0])
        i = self.text.index("@0,0")
        while True:
            d = self.text.dlineinfo(i)
            if d is None:
                break
            ln = int(i.split(".")[0])
            self.create_text(w - 8, d[1], anchor="ne", text=str(ln), font=self.font,
                             fill=self.curfg if ln == cur else self.fg)
            nxt = self.text.index("%s+1line" % i)
            if nxt == i:
                break
            i = nxt


PAIRS = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}


class EditorTab(ttk.Frame):
    def __init__(self, app, path=None, remote=None, content=""):
        super().__init__(app.nb)
        self.app, self.path, self.remote, self.modified = app, path, remote, False
        self.lang = lang_for(path or remote or "")
        self._hl = None
        t = self.text = tk.Text(self, undo=True, maxundo=-1, wrap="word" if app.wrap.get() else "none",
                                font=app.font, bd=0, highlightthickness=0, padx=6, pady=2,
                                tabs=(app.font.measure(" " * 4),))
        self.ln = LineNumbers(self, t, app.font)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=t.yview)
        self.hsb = ttk.Scrollbar(self, orient="horizontal", command=t.xview)
        t.configure(yscrollcommand=self._yscroll, xscrollcommand=self.hsb.set)
        self.ln.grid(row=0, column=0, sticky="ns")
        t.grid(row=0, column=1, sticky="nsew")
        self.vsb.grid(row=0, column=2, sticky="ns")
        self.hsb.grid(row=1, column=1, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)
        t.insert("1.0", content)
        t.edit_reset()
        t.edit_modified(False)
        t.bind("<Return>", self.on_return)
        t.bind("<<Paste>>", self.on_paste)
        t.bind("<Control-y>", self.on_redo)   # the Edit menu says Ctrl+Y; on Linux Tk redo is Ctrl+Shift+Z
        t.bind("<Control-Y>", self.on_redo)
        t.bind("<Tab>", self.on_tab)
        t.bind("<Shift-Tab>", self.on_untab)
        t.bind("<ISO_Left_Tab>", self.on_untab)
        t.bind("<Key>", self.on_key, add="+")
        t.bind("<KeyRelease>", self.on_move)
        t.bind("<ButtonRelease-1>", self.on_move)
        t.bind("<<Modified>>", self.on_modified)
        t.bind("<Configure>", lambda e: self.ln.schedule())
        t.bind("<Control-MouseWheel>", lambda e: (app.zoom(1 if e.delta > 0 else -1), "break")[1])
        t.bind("<Button-3>", app.editor_menu)
        t.bind("<Control-Button-4>", lambda e: (app.zoom(1), "break")[1])
        t.bind("<Control-Button-5>", lambda e: (app.zoom(-1), "break")[1])
        for seq, fn in app.keys.items():
            t.bind(seq, lambda e, f=fn: (f(), "break")[1])
        self.apply_theme(app.th)
        self.highlight()

    # ---- theme / highlight
    def apply_theme(self, th):
        t = self.text
        t.configure(bg=th["bg"], fg=th["fg"], insertbackground=th["fg"], selectbackground=th["sel"],
                    selectforeground=th["fg"], inactiveselectbackground=th["sel"])
        t.tag_configure("curline", background=th["cur"])
        for tag in HL_TAGS:
            t.tag_configure(tag, foreground=th[tag])
        t.tag_configure("found", background="#6b5b00")
        t.tag_lower("curline")
        t.tag_raise("sel")
        self.ln.configure(bg=th["gbg"])
        self.ln.fg, self.ln.curfg = th["gfg"], th["gcur"]
        self.ln.schedule()

    def schedule_highlight(self):
        if self._hl:
            self.after_cancel(self._hl)
        self._hl = self.after(120, self.highlight)

    def highlight(self):
        self._hl = None
        t = self.text
        rx = MASTER.get(self.lang)
        for tag in HL_TAGS:
            t.tag_remove(tag, "1.0", "end")
        if not rx:
            return
        total = int(t.index("end-1c").split(".")[0])
        first, last = 1, total
        if total > 3000:  # large file: only the visible window plus a margin
            first = max(1, int(t.index("@0,0").split(".")[0]) - 300)
            last = min(total, int(t.index("@0,%d" % (t.winfo_height() or 800)).split(".")[0]) + 300)
        src = t.get("%d.0" % first, "%d.0 lineend" % last)
        if len(src) > 600000:
            return
        starts = [0] + [m.end() for m in re.finditer("\n", src)]

        def pos(o):
            i = bisect.bisect_right(starts, o) - 1
            return "%d.%d" % (i + first, o - starts[i])
        for m in rx.finditer(src):
            g = m.lastgroup
            if g and m.end() > m.start():
                t.tag_add("func" if g == "call" else g, pos(m.start()), pos(m.end()))

    def get_text(self):
        return self.text.get("1.0", "end-1c")

    def set_lang(self, name):
        self.lang = lang_for(name)
        self.highlight()

    # ---- events
    def _yscroll(self, a, b):
        self.vsb.set(a, b)
        self.ln.schedule()
        if int(self.text.index("end-1c").split(".")[0]) > 3000:
            self.schedule_highlight()

    def on_modified(self, e=None):
        if self.text.edit_modified():
            if not self.modified:
                self.modified = True
                self.app.update_tab_title(self)
            self.text.edit_modified(False)
            self.schedule_highlight()
            self.ln.schedule()

    def on_move(self, e=None):
        t = self.text
        t.tag_remove("curline", "1.0", "end")
        t.tag_add("curline", "insert linestart", "insert lineend+1c")
        line, col = t.index("insert").split(".")
        self.app.status_cursor(int(line), int(col) + 1, self.lang)
        self.ln.schedule()

    def sel_lines(self):
        t = self.text
        if t.tag_ranges("sel"):
            a, b = int(t.index("sel.first").split(".")[0]), t.index("sel.last")
            bl, bc = b.split(".")
            return a, int(bl) - (1 if bc == "0" and int(bl) > a else 0)
        n = int(t.index("insert").split(".")[0])
        return n, n

    def on_redo(self, e=None):
        try:
            self.text.edit_redo()
        except tk.TclError:
            pass
        return "break"

    @contextlib.contextmanager
    def atomic(self):
        """Everything done inside is ONE undo step (Tk would otherwise split delete+insert and Ctrl+Z would empty the file)."""
        t = self.text
        t.edit_separator()
        t.configure(autoseparators=False)
        try:
            yield
        finally:
            t.configure(autoseparators=True)
            t.edit_separator()

    def on_paste(self, e=None):
        """Paste like every editor: the selected text is replaced. (Tk on Linux inserts next to the selection instead.)"""
        t = self.text
        try:
            data = t.clipboard_get()
        except tk.TclError:
            return "break"
        data = data.replace("\r\n", "\n").replace("\r", "\n")
        with self.atomic():
            if t.tag_ranges("sel"):
                t.delete("sel.first", "sel.last")
            t.insert("insert", data)
        t.see("insert")
        return "break"

    def on_return(self, e):
        t = self.text
        if t.tag_ranges("sel"):
            t.delete("sel.first", "sel.last")
        before = t.get("insert linestart", "insert")
        after = t.get("insert", "insert lineend")
        indent = re.match(r"[ \t]*", before).group()
        s, extra = before.rstrip(), ""
        if (self.lang == "python" and s.endswith(":")) or (self.lang == "cpp" and s.endswith("{")):
            extra = "    "
        if self.lang == "cpp" and s.endswith("{") and after.lstrip().startswith("}"):
            t.insert("insert", "\n" + indent + extra + "\n" + indent)
            t.mark_set("insert", "insert-1l lineend")
        else:
            t.insert("insert", "\n" + indent + extra)
        t.see("insert")
        return "break"

    def on_tab(self, e):
        t = self.text
        if t.tag_ranges("sel") and t.index("sel.first").split(".")[0] != t.index("sel.last").split(".")[0]:
            a, b = self.sel_lines()
            for n in range(a, b + 1):
                t.insert("%d.0" % n, "    ")
        else:
            if t.tag_ranges("sel"):
                t.delete("sel.first", "sel.last")
            col = int(t.index("insert").split(".")[1])
            t.insert("insert", " " * (4 - col % 4))
        return "break"

    def on_untab(self, e):
        t = self.text
        a, b = self.sel_lines()
        for n in range(a, b + 1):
            line = t.get("%d.0" % n, "%d.0 lineend" % n)
            k = 0
            while k < 4 and k < len(line) and line[k] == " ":
                k += 1
            if k == 0 and line.startswith("\t"):
                k = 1
            if k:
                t.delete("%d.0" % n, "%d.%d" % (n, k))
        return "break"

    def on_key(self, e):
        ch = e.char
        if not ch or len(ch) != 1 or (e.state & 0x4) or ch not in "()[]{}\"'":
            return None
        t = self.text
        nxt = t.get("insert", "insert+1c")
        if ch in ")]}\"'" and nxt == ch:
            t.mark_set("insert", "insert+1c")
            return "break"
        if ch in ")]}":
            return None
        if t.tag_ranges("sel"):
            s = t.get("sel.first", "sel.last")
            t.delete("sel.first", "sel.last")
            t.insert("insert", ch + s + PAIRS[ch])
            return "break"
        prev = t.get("insert-1c", "insert") if t.index("insert") != "1.0" else ""
        if ch in "\"'" and (prev.isalnum() or prev in "\"'"):
            return None
        if nxt and not nxt.isspace() and nxt not in ")]}":
            return None
        t.insert("insert", ch + PAIRS[ch])
        t.mark_set("insert", "insert-1c")
        return "break"

    # ---- edit commands
    def toggle_comment(self):
        pre = COMMENT.get(self.lang)
        if not pre:
            return
        t = self.text
        a, b = self.sel_lines()
        lines = [t.get("%d.0" % n, "%d.0 lineend" % n) for n in range(a, b + 1)]
        body = [l for l in lines if l.strip()]
        unc = body and all(l.lstrip().startswith(pre.strip()) for l in body)
        for n, l in zip(range(a, b + 1), lines):
            if not l.strip():
                continue
            ind = len(l) - len(l.lstrip())
            if unc:
                rest = l[ind:]
                k = len(pre) if rest.startswith(pre) else len(pre.strip())
                t.delete("%d.%d" % (n, ind), "%d.%d" % (n, ind + k))
            else:
                t.insert("%d.%d" % (n, ind), pre)

    def duplicate_line(self):
        t = self.text
        a, b = self.sel_lines()
        block = t.get("%d.0" % a, "%d.0 lineend" % b)
        t.insert("%d.0 lineend" % b, "\n" + block)

    def delete_line(self):
        a, b = self.sel_lines()
        self.text.delete("%d.0" % a, "%d.0 lineend+1c" % b)

    def move_line(self, d):
        t = self.text
        a, b = self.sel_lines()
        lines = self.get_text().split("\n")
        if (d < 0 and a == 1) or (d > 0 and b >= len(lines)):
            return
        blk = lines[a - 1:b]
        del lines[a - 1:b]
        na = a - 1 + d
        lines[na:na] = blk
        with self.atomic():
            t.delete("1.0", "end-1c")
            t.insert("1.0", "\n".join(lines))
        t.mark_set("insert", "%d.0" % (na + 1))
        t.see("insert")

    def goto(self, line, col=0):
        t = self.text
        t.mark_set("insert", "%d.%d" % (line, max(0, col)))
        t.tag_remove("sel", "1.0", "end")
        t.tag_add("sel", "insert linestart", "insert lineend")
        t.see("insert")
        t.focus_set()
        self.on_move()

    def find(self, pat, forward=True, case=False, regex=False):
        t = self.text
        if not pat:
            return False
        sel = t.tag_ranges("sel")
        start = t.index("sel.last" if forward else "sel.first") if sel else t.index("insert")
        cnt = tk.IntVar()
        kw = dict(nocase=not case, regexp=regex, count=cnt)
        kw["forwards" if forward else "backwards"] = True
        try:
            idx = t.search(pat, start, "end" if forward else "1.0", **kw)
            if not idx:
                idx = t.search(pat, "1.0" if forward else "end", "end" if forward else "1.0", **kw)
        except tk.TclError:
            return False
        if not idx:
            return False
        end = "%s+%dc" % (idx, max(cnt.get(), 0))
        t.tag_remove("sel", "1.0", "end")
        t.tag_add("sel", idx, end)
        t.mark_set("insert", end if forward else idx)
        t.see(idx)
        self.on_move()
        return True

    def replace_all(self, pat, rep, case=False, regex=False):
        if not pat:
            return 0
        flags = 0 if case else re.I
        try:
            rx = re.compile(pat if regex else re.escape(pat), flags)
            src = self.get_text()
            new, n = rx.subn(rep if regex else (lambda m: rep), src)
        except re.error:
            return 0
        if n:
            t = self.text
            line = t.index("insert")
            with self.atomic():
                t.delete("1.0", "end-1c")
                t.insert("1.0", new)
            t.mark_set("insert", line)
        return n


class FindDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Find / Replace")
        self.resizable(False, False)
        self.transient(app)
        self.fv, self.rv = tk.StringVar(), tk.StringVar()
        self.case, self.rx = tk.BooleanVar(), tk.BooleanVar()
        f = ttk.Frame(self, padding=10)
        f.pack()
        ttk.Label(f, text="Find").grid(row=0, column=0, sticky="w")
        self.fe = ttk.Entry(f, textvariable=self.fv, width=34)
        self.fe.grid(row=0, column=1, columnspan=3, pady=2)
        ttk.Label(f, text="Replace").grid(row=1, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.rv, width=34).grid(row=1, column=1, columnspan=3, pady=2)
        ttk.Checkbutton(f, text="Match case", variable=self.case).grid(row=2, column=1, sticky="w")
        ttk.Checkbutton(f, text="Regex", variable=self.rx).grid(row=2, column=2, sticky="w")
        self.msg = ttk.Label(f, text="")
        self.msg.grid(row=2, column=3, sticky="e")
        b = ttk.Frame(f)
        b.grid(row=3, column=0, columnspan=4, pady=(8, 0))
        for txt, c in [("◀ Prev", lambda: self.go(False)), ("Next ▶", lambda: self.go(True)),
                       ("Replace", self.replace), ("Replace all", self.replace_all)]:
            ttk.Button(b, text=txt, command=c).pack(side="left", padx=2)
        self.fe.bind("<Return>", lambda e: self.go(True))
        self.bind("<Escape>", lambda e: self.withdraw())
        self.protocol("WM_DELETE_WINDOW", self.withdraw)

    def tab(self):
        return self.app.cur_tab()

    def go(self, fwd):
        t = self.tab()
        if t:
            ok = t.find(self.fv.get(), fwd, self.case.get(), self.rx.get())
            self.msg.config(text="" if ok else "not found")

    def replace(self):
        t = self.tab()
        if not t:
            return
        tx = t.text
        if tx.tag_ranges("sel"):
            cur = tx.get("sel.first", "sel.last")
            pat = self.fv.get()
            hit = re.fullmatch(pat if self.rx.get() else re.escape(pat), cur, 0 if self.case.get() else re.I) \
                if pat else None
            if hit:
                with t.atomic():
                    tx.delete("sel.first", "sel.last")
                    tx.insert("insert", hit.expand(self.rv.get()) if self.rx.get() else self.rv.get())
        self.go(True)

    def replace_all(self):
        t = self.tab()
        if t:
            n = t.replace_all(self.fv.get(), self.rv.get(), self.case.get(), self.rx.get())
            self.msg.config(text="%d replaced" % n)

    def show(self):
        t = self.tab()
        if t and t.text.tag_ranges("sel"):
            s = t.text.get("sel.first", "sel.last")
            if "\n" not in s:
                self.fv.set(s)
        self.deiconify()
        self.lift()
        self.fe.focus_set()
        self.fe.selection_range(0, "end")


