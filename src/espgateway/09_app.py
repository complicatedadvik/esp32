# ==================================================================== app ==
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        UI["scale"] = max(1.0, float(self.tk.call("tk", "scaling")) * 72 / 96)
        self.cfg = load_cfg()
        self.title(APP_NAME)
        self.geometry(self.cfg.get("geometry", "1380x860"))
        self.b = Board()
        self.q = queue.Queue()
        self.ports, self.keys = {}, {}
        self.proc, self.stopped, self.busy, self.t0 = None, False, False, 0.0
        self.last_out, self.linebuf = collections.deque(maxlen=400), ""
        self.project, self.is_pio = None, False
        self.theme = self.cfg.get("theme", "dark")
        self.th = THEMES[self.theme]
        fams = set(tkfont.families())
        fam = next((f for f in ("Cascadia Mono", "Consolas", "Menlo", "JetBrains Mono", "Ubuntu Mono", "DejaVu Sans Mono", "Liberation Mono", "Noto Sans Mono", "Courier New") if f in fams),
                   "TkFixedFont")
        self.font = tkfont.Font(family=fam, size=self.cfg.get("font", 11))
        self.wrap = tk.BooleanVar(value=self.cfg.get("wrap", False))
        self.autoup = tk.BooleanVar(value=self.cfg.get("autoupload", True))
        self.board_kinds = {}
        self.fdlg = None
        self.hist, self.hidx = [], 0
        self.build_menu()
        self.build_ui()
        for seq, fn in self.keys.items():
            self.bind_all(seq, lambda e, f=fn: (f(), "break")[1])
        self.protocol("WM_DELETE_WINDOW", self.on_exit)
        self.refresh_ports()
        self.apply_theme()
        proj = self.cfg.get("last_project")
        if proj and os.path.isdir(proj):
            self.open_project(proj)
        if not self.tabs():
            self.new_tab(SAMPLE_PY)
        self.after(30, self.pump)
        self.after(200, self.banner)
        threading.Thread(target=self.monitor, daemon=True).start()
        self.want_conn, self._ports_seen = False, None
        threading.Thread(target=self.port_watch, daemon=True).start()

    # ------------------------------------------------------------ menus ----
    def add(self, menu, label, fn, seq=None, acc=""):
        menu.add_command(label=label, command=fn, accelerator=acc)
        if seq:
            self.keys[seq] = fn

    def build_menu(self):
        mb = tk.Menu(self)
        self.config(menu=mb)
        m = tk.Menu(mb, tearoff=0)
        mb.add_cascade(label="File", menu=m)
        self.add(m, "New file", lambda: self.new_tab(""), "<Control-n>", "Ctrl+N")
        self.add(m, "New sketch (Arduino C++)", self.new_sketch, "<Control-N>", "Ctrl+Shift+N")
        ex = tk.Menu(m, tearoff=0)
        m.add_cascade(label="Examples", menu=ex)
        for group, items in EXAMPLES:
            sub = tk.Menu(ex, tearoff=0)
            ex.add_cascade(label=group, menu=sub)
            for title, code in items:
                sub.add_command(label=title, command=lambda c=code, g=group: self.open_example(c, g))
        self.add(m, "Open file…", self.open_dialog, "<Control-o>", "Ctrl+O")
        self.add(m, "Open project folder…", self.open_project_dialog, "<Control-O>", "Ctrl+Shift+O")
        self.recent_menu = tk.Menu(m, tearoff=0, postcommand=self.fill_recent)
        m.add_cascade(label="Recent projects", menu=self.recent_menu)
        self.add(m, "New PlatformIO project (ESP32-S3 N16R8)…", self.new_pio_project)
        self.add(m, "Clone from GitHub…", self.clone_repo)
        m.add_separator()
        self.add(m, "Save", self.save_current, "<Control-s>", "Ctrl+S")
        self.add(m, "Save as…", lambda: self.save_tab(self.cur_tab(), True))
        self.add(m, "Save all", self.save_all, "<Control-S>", "Ctrl+Shift+S")
        self.add(m, "Close tab", lambda: self.close_tab(self.cur_tab()), "<Control-w>", "Ctrl+W")
        m.add_separator()
        self.add(m, "Exit", self.on_exit)

        m = tk.Menu(mb, tearoff=0)
        mb.add_cascade(label="Edit", menu=m)
        self.add(m, "Undo", lambda: self.tcmd("edit_undo"), None, "Ctrl+Z")
        self.add(m, "Redo", lambda: self.tcmd("edit_redo"), None, "Ctrl+Y")
        m.add_separator()
        self.add(m, "Cut", lambda: self.clip_event("<<Cut>>"), None, "Ctrl+X")
        self.add(m, "Copy", lambda: self.clip_event("<<Copy>>"), None, "Ctrl+C")
        self.add(m, "Paste", lambda: self.clip_event("<<Paste>>"), None, "Ctrl+V")
        self.add(m, "Select all", self.select_all, "<Control-a>", "Ctrl+A")
        self.add(m, "Copy all code", self.copy_all, "<Control-C>", "Ctrl+Shift+C")
        m.add_separator()
        self.add(m, "Find…", lambda: self.show_find(), "<Control-f>", "Ctrl+F")
        self.add(m, "Replace…", lambda: self.show_find(), "<Control-h>", "Ctrl+H")
        self.add(m, "Find in files…", self.find_in_files, "<Control-F>", "Ctrl+Shift+F")
        self.add(m, "Go to line…", self.goto_line, "<Control-g>", "Ctrl+G")
        m.add_separator()
        self.add(m, "Toggle comment", lambda: self.tedit("toggle_comment"), "<Control-slash>", "Ctrl+/")
        self.add(m, "Duplicate line", lambda: self.tedit("duplicate_line"), "<Control-d>", "Ctrl+D")
        self.add(m, "Delete line", lambda: self.tedit("delete_line"), "<Control-K>", "Ctrl+Shift+K")
        self.add(m, "Move line up", lambda: self.tedit("move_line", -1), "<Alt-Up>", "Alt+Up")
        self.add(m, "Move line down", lambda: self.tedit("move_line", 1), "<Alt-Down>", "Alt+Down")

        m = tk.Menu(mb, tearoff=0)
        mb.add_cascade(label="Run", menu=m)
        self.add(m, "▶ Run (Python → board RAM / C++ → build+upload+monitor)", self.run_current, "<F5>", "F5")
        self.add(m, "■ Stop", self.stop, "<Shift-F5>", "Shift+F5")
        m.add_separator()
        self.add(m, "🔨 Build (PlatformIO)", lambda: self.pio_run("build"), "<F7>", "F7")
        self.add(m, "⬆ Upload (PlatformIO)", lambda: self.pio_run("upload"), "<F8>", "F8")
        self.add(m, "Build + Upload + Monitor", lambda: self.pio_run("upload", True), "<F9>", "F9")
        self.add(m, "🧹 Clean build", lambda: self.pio_run("clean"))
        self.add(m, "Adapt project for the selected chip", self.adapt_chip)
        m.add_separator()
        self.add(m, "Save current file to board", self.save_to_board, "<Control-b>", "Ctrl+B")
        self.add(m, "Deploy as main.py + reboot", self.deploy, "<F6>", "F6")
        self.add(m, "Sync project folder → board", self.sync_project, "<F10>", "F10")
        m.add_checkbutton(label="Auto-upload to board when saving", variable=self.autoup)

        m = tk.Menu(mb, tearoff=0)
        mb.add_cascade(label="Board", menu=m)
        self.add(m, "Connect / Disconnect", self.toggle_connect, "<Control-m>", "Ctrl+M")
        self.add(m, "Soft reboot", self.soft_reboot)
        self.add(m, "Refresh ports", self.refresh_ports)
        m.add_separator()
        self.add(m, "Install MicroPython (built-in)", self.install_builtin)
        self.add(m, "Erase flash", self.erase)
        self.add(m, "Chip info", self.chip_info)
        self.add(m, "Install / update PlatformIO", self.install_pio)

        m = tk.Menu(mb, tearoff=0)
        mb.add_cascade(label="View", menu=m)
        self.add(m, "Circuit editor…", self.open_circuit, "<Control-e>", "Ctrl+E")
        m.add_separator()
        self.add(m, "Zoom in", lambda: self.zoom(1), "<Control-equal>", "Ctrl +")
        self.add(m, "Zoom out", lambda: self.zoom(-1), "<Control-minus>", "Ctrl -")
        self.add(m, "Toggle dark / light theme", self.toggle_theme)
        m.add_checkbutton(label="Word wrap", variable=self.wrap, command=self.apply_wrap)
        self.add(m, "Clear console", self.clear_console, "<Control-l>", "Ctrl+L")

        m = tk.Menu(mb, tearoff=0)
        mb.add_cascade(label="Help", menu=m)
        self.add(m, "Shortcuts & tips", self.show_help)
        self.add(m, "About / License", self.show_about)

    def fill_recent(self):
        self.recent_menu.delete(0, "end")
        for p in self.cfg.get("recent", []):
            self.recent_menu.add_command(label=p, command=lambda p=p: self.open_project(p))

    # --------------------------------------------------------------- UI ----
    def build_ui(self):
        tb = ttk.Frame(self, padding=(6, 4))
        tb.pack(fill="x")
        self.port_var = tk.StringVar()
        self.port_cb = ttk.Combobox(tb, textvariable=self.port_var, width=34, state="readonly")
        self.port_cb.pack(side="left")
        ttk.Button(tb, text="⟳", width=3, command=self.refresh_ports).pack(side="left", padx=2)
        self.baud_var = tk.StringVar(value="115200")
        ttk.Combobox(tb, textvariable=self.baud_var, width=8,
                     values=["9600", "57600", "115200", "230400", "460800", "921600"]).pack(side="left")
        self.conn_btn = ttk.Button(tb, text="Connect", command=self.toggle_connect)
        self.conn_btn.pack(side="left", padx=4)
        ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=6)
        for t, c in [("▶ Run", self.run_current), ("🔨 Build", lambda: self.pio_run("build")),
                     ("⬆ Upload", lambda: self.pio_run("upload")), ("■ Stop", self.stop)]:
            ttk.Button(tb, text=t, command=c).pack(side="left", padx=2)
        ttk.Label(tb, text="  Env:").pack(side="left")
        self.env_var = tk.StringVar()
        self.env_cb = ttk.Combobox(tb, textvariable=self.env_var, width=22, state="readonly")
        self.env_cb.pack(side="left")
        self.env_cb.bind("<<ComboboxSelected>>", lambda e: self.sync_baud())
        ttk.Label(tb, text="  Chip:").pack(side="left")
        self.chip_names = {"auto": "auto"}
        self.chip_names.update({CHIPS[k]["name"]: k for k in CHIP_ORDER})
        c0 = self.cfg.get("chip", DEFAULT_CHIP)
        self.chip_var = tk.StringVar(value=CHIPS[c0]["name"] if c0 in CHIPS else "auto")
        ttk.Combobox(tb, textvariable=self.chip_var, width=10, state="readonly",
                     values=list(self.chip_names)).pack(side="left")
        ttk.Button(tb, text="🔌 Circuit", command=self.open_circuit).pack(side="left", padx=8)
        self.theme_btn = ttk.Button(tb, text="◐", width=3, command=self.toggle_theme)
        self.theme_btn.pack(side="right")

        sb = ttk.Frame(self)
        sb.pack(side="bottom", fill="x")
        self.st_l = ttk.Label(sb, text="Ready", padding=(6, 1))
        self.st_l.pack(side="left")
        self.st_r = ttk.Label(sb, text="Disconnected", padding=(6, 1))
        self.st_r.pack(side="right")
        pf = ttk.Frame(self, padding=(6, 2))
        pf.pack(side="bottom", fill="x")
        self.pl = ttk.Label(pf, text="Idle", width=52, anchor="w")
        self.pl.pack(side="left")
        self.pvar = tk.DoubleVar(value=0)
        self.pbar = ttk.Progressbar(pf, variable=self.pvar, maximum=100, mode="determinate")
        self.pbar.pack(side="left", fill="x", expand=True, padx=6)
        self.ptime = ttk.Label(pf, text="", width=8, anchor="e")
        self.ptime.pack(side="left")

        pw = ttk.PanedWindow(self, orient="horizontal")
        pw.pack(fill="both", expand=True)
        self.left = ttk.Notebook(pw)
        pw.add(self.left, weight=1)
        rp = ttk.PanedWindow(pw, orient="vertical")
        pw.add(rp, weight=4)
        self.nb = ttk.Notebook(rp)
        rp.add(self.nb, weight=4)
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.on_tab_changed())
        self.nb.bind("<Button-2>", self.tab_click_close)
        self.nb.bind("<Button-3>", self.tab_menu)
        self.bot = ttk.Notebook(rp)
        rp.add(self.bot, weight=2)
        cf = ttk.Frame(self.bot)
        self.bot.add(cf, text="Console")
        self.build_problems_panel()
        self.console = tk.Text(cf, height=10, font=self.font, state="disabled", bd=0, highlightthickness=0, wrap="char")
        csb = ttk.Scrollbar(cf, command=self.console.yview)
        self.console.configure(yscrollcommand=csb.set)
        inp = ttk.Frame(cf)
        inp.pack(side="bottom", fill="x")
        csb.pack(side="right", fill="y")
        self.console.pack(fill="both", expand=True)
        self.cmd = ttk.Entry(inp)
        self.cmd.pack(side="left", fill="x", expand=True)
        self.cmd.bind("<Return>", lambda e: self.send_line())
        self.cmd.bind("<Up>", lambda e: self.hist_nav(-1))
        self.cmd.bind("<Down>", lambda e: self.hist_nav(1))
        self.eol = tk.StringVar(value="\\r\\n")
        ttk.Combobox(inp, textvariable=self.eol, width=5, values=["\\r\\n", "\\n", "\\r", "none"],
                     state="readonly").pack(side="left")
        ttk.Button(inp, text="Send", command=self.send_line).pack(side="left")
        ttk.Button(inp, text="Clear", command=self.clear_console).pack(side="left")
        self.console.bind("<Button-3>", self.console_menu)
        self.console.tag_bind("loc", "<Button-1>", self.on_loc_click)
        self.console.tag_bind("loc", "<Enter>", lambda e: self.console.configure(cursor="hand2"))
        self.console.tag_bind("loc", "<Leave>", lambda e: self.console.configure(cursor=""))
        self.build_project_panel()
        self.build_board_panel()
        self.build_fw_panel()

    def build_project_panel(self):
        f = ttk.Frame(self.left)
        self.left.add(f, text="Project")
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        for t, c in [("Open…", self.open_project_dialog), ("New file", self.p_new_file),
                     ("New folder", self.p_new_folder), ("⟳", self.p_refresh)]:
            ttk.Button(bar, text=t, command=c, width=0 if len(t) > 2 else 3).pack(side="left", padx=1, pady=2)
        self.plabel = ttk.Label(f, text="No project open", padding=(4, 0))
        self.plabel.pack(fill="x")
        self.ptree = ttk.Treeview(f, show="tree", selectmode="browse")
        self.ptree.pack(fill="both", expand=True)
        self.ptree.bind("<Double-1>", lambda e: self.p_open())
        self.ptree.bind("<<TreeviewOpen>>", self.p_expand)
        self.ptree.bind("<Button-3>", self.p_menu)
        self.pmenu = tk.Menu(self, tearoff=0)
        for t, c in [("Open", self.p_open), ("New file…", self.p_new_file), ("New folder…", self.p_new_folder),
                     ("Rename…", self.p_rename), ("Delete", self.p_delete),
                     ("Upload to board", self.p_upload), ("Refresh", self.p_refresh)]:
            self.pmenu.add_command(label=t, command=c)

    def build_board_panel(self):
        f = ttk.Frame(self.left)
        self.left.add(f, text="Board")
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        for t, c in [("⟳", lambda: self.bg(self._refresh_board)), ("Upload…", self.upload),
                     ("Download", self.download), ("New dir", self.mkdir), ("Delete", self.delete)]:
            ttk.Button(bar, text=t, command=c, width=0 if len(t) > 2 else 3).pack(side="left", padx=1, pady=2)
        ttk.Button(f, text="Sync project folder → board", command=self.sync_project).pack(fill="x", padx=2)
        self.btree = ttk.Treeview(f, columns=("size",), show="tree", selectmode="browse")
        self.btree.column("#0", width=170)
        self.btree.column("size", width=60, anchor="e")
        self.btree.pack(fill="both", expand=True)
        self.btree.bind("<Double-1>", lambda e: self.open_board_file())

    def build_fw_panel(self):
        f = ttk.Frame(self.left, padding=8)
        self.left.add(f, text="Firmware")
        ttk.Button(f, text="⚡ One-click install MicroPython", command=self.install_builtin).pack(fill="x", pady=2)
        ttk.Button(f, text="Erase flash", command=self.erase).pack(fill="x", pady=2)
        ttk.Button(f, text="Chip info", command=self.chip_info).pack(fill="x", pady=2)
        ttk.Separator(f).pack(fill="x", pady=6)
        ttk.Label(f, text="Flash any .bin").pack(anchor="w")
        self.fw_var, self.off_var, self.fwbaud = tk.StringVar(), tk.StringVar(value="0x0"), tk.StringVar(value="921600")
        ttk.Entry(f, textvariable=self.fw_var).pack(fill="x")
        ttk.Button(f, text="Browse…", command=lambda: self.fw_var.set(
            filedialog.askopenfilename(filetypes=[("Binary", "*.bin"), ("All", "*.*")]) or self.fw_var.get())).pack(fill="x")
        r = ttk.Frame(f)
        r.pack(fill="x", pady=4)
        ttk.Label(r, text="Offset").pack(side="left")
        ttk.Entry(r, textvariable=self.off_var, width=8).pack(side="left", padx=4)
        ttk.Label(r, text="Baud").pack(side="left")
        ttk.Combobox(r, textvariable=self.fwbaud, width=8, values=["115200", "460800", "921600", "1500000"]).pack(side="left")
        ttk.Button(f, text="Flash .bin", command=self.flash).pack(fill="x", pady=2)
        ttk.Label(f, wraplength=260, justify="left", text=(
            "If the port is not found: hold BOOT, tap RESET, release BOOT.\n"
            "Flashing disconnects the console; it reconnects after the one-click install.")).pack(anchor="w", pady=8)

    # ---------------------------------------------------------- theming ----
    def apply_theme(self):
        th = self.th = THEMES[self.theme]
        c = self.console
        c.configure(bg=th["cbg"], fg=th["cfg"], insertbackground=th["cfg"], selectbackground=th["sel"])
        for tag, key in (("err", "err"), ("warn", "warn"), ("ok", "ok"), ("loc", "loc")):
            c.tag_configure(tag, foreground=th[key])
        c.tag_configure("loc", underline=True)
        c.tag_raise("sel")
        for t in self.tabs():
            t.apply_theme(th)

    def toggle_theme(self):
        self.theme = "light" if self.theme == "dark" else "dark"
        self.apply_theme()

    def apply_wrap(self):
        for t in self.tabs():
            t.text.configure(wrap="word" if self.wrap.get() else "none")

    def zoom(self, d):
        self.font.configure(size=max(7, min(32, self.font.cget("size") + d)))
        for t in self.tabs():
            t.text.configure(tabs=(self.font.measure(" " * 4),))
            t.ln.schedule()

    # ------------------------------------------------------------- tabs ----
    def tabs(self):
        return [self.nb.nametowidget(t) for t in self.nb.tabs()]

    def cur_tab(self):
        s = self.nb.select()
        return self.nb.nametowidget(s) if s else None

    def tab_name(self, tab):
        n = os.path.basename(tab.path) if tab.path else (tab.remote.rsplit("/", 1)[-1] + " ⇄" if tab.remote else "untitled")
        return n + (" ●" if tab.modified else "")

    def update_tab_title(self, tab):
        try:
            self.nb.tab(tab, text=self.tab_name(tab))
        except tk.TclError:
            return
        self.on_tab_changed()

    def add_tab(self, tab):
        self.nb.add(tab, text=self.tab_name(tab))
        self.nb.select(tab)
        tab.text.focus_set()
        tab.on_move()
        return tab

    def new_tab(self, content=""):
        return self.add_tab(EditorTab(self, None, None, content))

    def on_tab_changed(self):
        t = self.cur_tab()
        what = (t.path or t.remote or "untitled") if t else ""
        self.title(APP_NAME + " — %s%s" % (os.path.basename(self.project) + " · " if self.project else "", what))
        if t:
            t.on_move()

    def clip_event(self, ev):
        w = self.focus_get() or (self.cur_tab().text if self.cur_tab() else None)
        if w is not None:
            w.event_generate(ev)

    def select_all(self):
        """Ctrl+A: select everything in whatever has focus (Tk on Linux would jump to line start instead)."""
        w = self.focus_get()
        if w is None:
            t = self.cur_tab()
            w = t.text if t else None
        if isinstance(w, tk.Text):
            w.tag_add("sel", "1.0", "end-1c")
        elif isinstance(w, (tk.Entry, ttk.Entry, ttk.Combobox)):
            w.selection_range(0, "end")
            w.icursor("end")
        elif isinstance(w, tk.Listbox):
            w.selection_set(0, "end")

    def copy_all(self):
        """Copy the whole file in the current editor tab to the clipboard."""
        t = self.cur_tab()
        if not t:
            return self.log("⚠ No file open")
        txt = t.get_text()
        self.clipboard_clear()
        self.clipboard_append(txt)
        self.update()  # lets a clipboard manager keep it after the app closes
        self.log("✔ Copied the whole file (%d lines, %d characters) to the clipboard" % (txt.count("\n") + 1, len(txt)))

    def copy_console(self):
        txt = self.console.get("1.0", "end-1c")
        self.clipboard_clear()
        self.clipboard_append(txt)
        self.update()
        self.log("✔ Copied the console output to the clipboard")

    def editor_menu(self, e):
        m = tk.Menu(self, tearoff=0)
        for label, ev in (("Cut", "<<Cut>>"), ("Copy", "<<Copy>>"), ("Paste", "<<Paste>>")):
            m.add_command(label=label, command=lambda ev=ev, w=e.widget: w.event_generate(ev))
        m.add_separator()
        m.add_command(label="Select all", command=self.select_all, accelerator="Ctrl+A")
        m.add_command(label="Copy all code", command=self.copy_all, accelerator="Ctrl+Shift+C")
        m.tk_popup(e.x_root, e.y_root)
        return "break"

    def console_menu(self, e):
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Copy", command=lambda: self.console.event_generate("<<Copy>>"))
        m.add_command(label="Select all", command=lambda: self.console.tag_add("sel", "1.0", "end-1c"))
        m.add_command(label="Copy all output", command=self.copy_console)
        m.add_separator()
        m.add_command(label="Clear", command=self.clear_console)
        m.tk_popup(e.x_root, e.y_root)
        return "break"

    def tcmd(self, name):
        t = self.cur_tab()
        if t:
            try:
                getattr(t.text, name)()
            except tk.TclError:
                pass

    def tedit(self, name, *a):
        t = self.cur_tab()
        if t:
            getattr(t, name)(*a)

    def tab_click_close(self, e):
        try:
            self.close_tab(self.nb.nametowidget(self.nb.tabs()[self.nb.index("@%d,%d" % (e.x, e.y))]))
        except Exception:
            pass

    def tab_menu(self, e):
        try:
            i = self.nb.index("@%d,%d" % (e.x, e.y))
        except tk.TclError:
            return
        tab = self.nb.nametowidget(self.nb.tabs()[i])
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Close", command=lambda: self.close_tab(tab))
        m.add_command(label="Close others", command=lambda: [self.close_tab(x) for x in self.tabs() if x is not tab])
        m.add_command(label="Save", command=lambda: self.save_tab(tab))
        m.tk_popup(e.x_root, e.y_root)

    def close_tab(self, tab):
        if tab is None:
            return False
        if tab.modified:
            r = messagebox.askyesnocancel("Unsaved changes", "Save changes to %s?" % self.tab_name(tab).replace(" ●", ""))
            if r is None:
                return False
            if r and not self.save_tab(tab):
                return False
        self.nb.forget(tab)
        tab.destroy()
        return True

    def open_dialog(self):
        for p in filedialog.askopenfilenames(title="Open file"):
            self.open_file(p)

    def open_file(self, path, line=None):
        path = os.path.abspath(path)
        for t in self.tabs():
            if t.path and os.path.normcase(t.path) == os.path.normcase(path):
                self.nb.select(t)
                if line:
                    t.goto(line)
                return t
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as e:
            return self.log("❌ %s" % e)
        if b"\0" in data[:4096]:
            return self.log("⚠ %s looks like a binary file" % os.path.basename(path))
        if len(data) > 3_000_000:
            return self.log("⚠ File too large for the editor")
        try:
            txt = data.decode("utf-8")
        except UnicodeDecodeError:
            txt = data.decode("latin-1")
        tab = self.add_tab(EditorTab(self, path, None, txt.replace("\r\n", "\n")))
        if line:
            tab.goto(line)
        return tab

    def open_remote_tab(self, remote, text):
        for t in self.tabs():
            if t.remote == remote and not t.path:
                self.nb.select(t)
                return
        self.add_tab(EditorTab(self, None, remote, text))

    def save_tab(self, tab, ask=False, upload=None):
        if tab is None:
            return False
        if (tab.path is None and tab.remote is None) or ask:
            p = filedialog.asksaveasfilename(initialfile=os.path.basename(tab.path or "main.py"),
                                             initialdir=self.project or None)
            if not p:
                return False
            tab.path = p
            tab.set_lang(p)
        if tab.path:
            try:
                with open(tab.path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(tab.get_text())
            except OSError as e:
                self.log("❌ %s" % e)
                return False
            self.log("✔ Saved %s" % tab.path)
        tab.modified = False
        self.update_tab_title(tab)
        if tab.remote and self.b.connected and (upload or (upload is None and (self.autoup.get() or not tab.path))):
            self.upload_tab(tab, tab.remote)
        return True

    def save_current(self):
        self.save_tab(self.cur_tab())

    def save_all(self):
        for t in self.tabs():
            if t.modified and (t.path or t.remote):
                self.save_tab(t)

    # ------------------------------------------------------ edit dialogs ----
    def show_find(self):
        if self.fdlg is None or not self.fdlg.winfo_exists():
            self.fdlg = FindDialog(self)
        self.fdlg.show()

    def goto_line(self):
        t = self.cur_tab()
        if t:
            n = simpledialog.askinteger("Go to line", "Line number:", parent=self)
            if n:
                t.goto(n)

    def find_in_files(self):
        if not self.project:
            return self.log("⚠ Open a project folder first")
        d = tk.Toplevel(self)
        d.title("Find in files")
        d.geometry("760x420")
        v = tk.StringVar()
        top = ttk.Frame(d, padding=6)
        top.pack(fill="x")
        e = ttk.Entry(top, textvariable=v)
        e.pack(side="left", fill="x", expand=True)
        lb = tk.Listbox(d, font=self.font)
        results = []

        found = queue.Queue()
        state = {"id": 0}

        def scan(q, token):
            n = 0
            for root, dirs, files in os.walk(self.project):
                dirs[:] = [x for x in dirs if x not in IGNORE]
                for fn in files:
                    if state["id"] != token:
                        return
                    fp = os.path.join(root, fn)
                    try:
                        if os.path.getsize(fp) > 1_000_000 or os.path.splitext(fn)[1].lower() in (".bin", ".elf", ".o", ".a", ".png", ".jpg", ".zip"):
                            continue
                        with open(fp, encoding="utf-8", errors="ignore") as f:
                            for ln_no, line in enumerate(f, 1):
                                if q in line.lower():
                                    found.put((fp, ln_no, "%s:%d:  %s" % (os.path.relpath(fp, self.project), ln_no, line.strip()[:120])))
                                    n += 1
                                    if n >= 500:
                                        return
                    except OSError:
                        pass

        def poll(token):
            if state["id"] != token or not d.winfo_exists():
                return
            for _ in range(200):
                try:
                    fp, ln_no, label = found.get_nowait()
                except queue.Empty:
                    break
                results.append((fp, ln_no))
                lb.insert("end", label)
            d.after(80, poll, token)

        def search(*_):
            lb.delete(0, "end")
            results.clear()
            state["id"] += 1
            q = v.get().lower()
            if q:
                threading.Thread(target=scan, args=(q, state["id"]), daemon=True).start()
                poll(state["id"])
        ttk.Button(top, text="Search", command=search).pack(side="left", padx=4)
        lb.pack(fill="both", expand=True)
        e.bind("<Return>", search)
        lb.bind("<Double-1>", lambda ev: lb.curselection() and self.open_file(*results[lb.curselection()[0]]))
        e.focus_set()

    # ------------------------------------------------------- plumbing ------
    def log(self, s):
        self.q.put(("log", s if s.endswith("\n") else s + "\n"))

    def ui(self, fn, *a):
        self.q.put(("call", fn, a))

    def bg(self, fn, *a):
        if not self.b.connected:
            return self.log("⚠ Not connected. Pick a port and click Connect.")

        def run():
            try:
                fn(*a)
            except Exception as e:
                if self.b.abort:
                    return  # connection was closed on purpose (Disconnect / Upload)
                self.log("❌ %s" % e)
                self.prog_done(False, "Error")
        threading.Thread(target=run, daemon=True).start()

    def prog_indet(self, text):
        self.q.put(("prog", "indet", text))

    def prog_det(self, pct, text):
        self.q.put(("prog", "det", pct, text))

    def prog_done(self, ok, text):
        self.q.put(("prog", "done", ok, text))

    def on_prog(self, a):
        kind = a[0]
        if kind in ("indet", "det") and not self.busy:
            self.busy, self.t0 = True, time.time()
        if kind == "indet":
            self.pbar.configure(mode="indeterminate")
            self.pbar.start(15)
            self.pl.config(text=a[1])
        elif kind == "det":
            self.pbar.stop()
            self.pbar.configure(mode="determinate")
            self.pvar.set(a[1])
            self.pl.config(text=a[2])
        else:
            self.busy = False
            self.pbar.stop()
            self.pbar.configure(mode="determinate")
            self.pvar.set(100 if a[1] else 0)
            self.pl.config(text=("✔ " if a[1] else "❌ ") + a[2] + "  (%.1fs)" % (time.time() - self.t0))
            self.ptime.config(text="")

    def pump(self):
        """Drain the message queue in small slices so the window stays responsive during heavy output."""
        end = time.perf_counter() + 0.010
        logs, size = [], 0

        def flush():
            nonlocal size
            if logs:
                text = "".join(logs)
                logs.clear()
                size = 0
                if len(text) > 60000:  # a flood: show only the tail, nobody can read the rest anyway
                    self.collect(text)
                    text = "... (%d characters skipped)\n" % (len(text) - 30000) + text[-30000:]
                    self.console_write(text)
                else:
                    self.console_write(text)
                    self.collect(text)
        try:
            while time.perf_counter() < end and size < 20000:
                m = self.q.get_nowait()
                k = m[0]
                if k == "log":
                    logs.append(m[1])
                    size += len(m[1])
                    continue
                flush()
                try:
                    if k == "call":
                        m[1](*m[2])
                    elif k == "tree":
                        self.fill_board_tree(m[1])
                    elif k == "editor":
                        self.open_remote_tab(m[1], m[2])
                    elif k == "conn":
                        self.conn_btn.config(text="Disconnect" if m[1] else "Connect")
                        self.st_r.config(text=m[2])
                    elif k == "prog":
                        self.on_prog(m[1:])
                except Exception as e:
                    print("UI error:", e, file=sys.stderr)
        except queue.Empty:
            pass
        try:
            flush()
        except Exception as e:
            print("UI error:", e, file=sys.stderr)
        if self.busy:
            sec = int(time.time() - self.t0)
            self.ptime.config(text="%d:%02d" % (sec // 60, sec % 60))
        self.after(5 if not self.q.empty() else 30, self.pump)

    def console_write(self, s):
        s = ANSI.sub("", s).replace("\r", "").replace("\x04", "")
        if not s:
            return
        c = self.console
        c.configure(state="normal")
        start = c.index("end-1c")
        c.insert("end", s)
        off = 0
        for ln in s.split("\n"):
            tag = "err" if ERR_RX.search(ln) else "warn" if WARN_RX.search(ln) else \
                "ok" if ("SUCCESS" in ln or ln.startswith("✔")) else None
            if tag:
                c.tag_add(tag, "%s+%dc" % (start, off), "%s+%dc" % (start, off + len(ln)))
            if LOC_RX.match(ln):
                c.tag_add("loc", "%s+%dc" % (start, off), "%s+%dc" % (start, off + len(ln)))
            off += len(ln) + 1
        if int(c.index("end-1c").split(".")[0]) > 6000:
            c.delete("1.0", "1500.0")
        c.see("end")
        c.configure(state="disabled")

    def on_loc_click(self, e):
        c = self.console
        i = c.index("@%d,%d" % (e.x, e.y))
        m = LOC_RX.match(c.get(i + " linestart", i + " lineend"))
        if not m:
            return
        f = m.group("f")
        if not os.path.isabs(f) and self.project:
            f = os.path.join(self.project, f)
        if os.path.isfile(f):
            self.open_file(f, int(m.group("l")))

    def clear_console(self):
        self.console.configure(state="normal")
        self.console.delete("1.0", "end")
        self.console.configure(state="disabled")

    def status_cursor(self, line, col, lang):
        self.st_l.config(text="Ln %d, Col %d   |   %s   |   %s" % (
            line, col, lang, ("PlatformIO · " + self.env_var.get()) if self.is_pio else
            ("Folder: " + os.path.basename(self.project)) if self.project else "no project"))

    def monitor(self):
        while True:
            time.sleep(0.02)
            b = self.b
            if not b.connected or not b.lock.acquire(False):
                continue
            try:
                n = b.ser.in_waiting
                if n:
                    self.q.put(("log", b.ser.read(n).decode(errors="replace")))
            except Exception:
                b.close()
                self.q.put(("conn", False, "Disconnected"))
            finally:
                b.lock.release()

    # ----------------------------------------------------- connection -------
    def refresh_ports(self):
        self.ports, ports = {}, []
        try:
            ports = list(ser_mod().tools.list_ports.comports())
        except RuntimeError as e:
            self.log("❌ %s" % e)
        ports.sort(key=lambda p: -classify_port(p)[0])
        for p in ports:
            label = "%s – %s" % (p.device, classify_port(p)[1] if classify_port(p)[0] > 1 else (p.description or "serial"))
            self.ports[label] = p.device
        self.port_cb["values"] = list(self.ports)
        best = best_port(ports, self.cfg.get("last_port"))
        if best and self.port_var.get() not in self.ports:
            self.port_var.set(next(k for k, v in self.ports.items() if v == best.device))

    def chip(self):
        """Selected chip key ('esp32s3' ...) or 'auto'."""
        return self.chip_names.get(self.chip_var.get(), "auto")

    def cur_port(self):
        return self.ports.get(self.port_var.get())

    def port_watch(self):
        """Background: notice boards being plugged in/out (or re-appearing after a reset) without blocking the window."""
        while True:
            time.sleep(1.5)
            try:
                cur = frozenset(p.device for p in ser_mod().tools.list_ports.comports())
            except Exception:
                continue
            if cur != self._ports_seen:
                first, self._ports_seen = self._ports_seen is None, cur
                if not first:
                    self.ui(self.on_ports_changed, cur)

    def on_ports_changed(self, cur):
        self.refresh_ports()
        if self.want_conn and not self.b.connected and self.cur_port() in cur and not self.proc and not self.busy:
            self.log("↻ Board is back - reconnecting…")
            self.toggle_connect()

    def toggle_connect(self):
        if self.b.connected:
            self.want_conn = False  # the user disconnected on purpose: do not reconnect by itself
            return self.disconnect()
        dev = self.cur_port()
        if not dev:
            return self.log("⚠ No port selected")
        try:
            self.b.open(dev, int(self.baud_var.get() or 115200))
        except Exception as e:
            self.log("❌ Cannot open %s: %s" % (dev, e))
            self.refresh_ports()
            hint = diagnose_best(str(e))
            return self.problem_text(str(e), "port") if hint else None
        self.cfg["last_port"] = dev
        self.want_conn = True
        self.q.put(("conn", True, "Connected %s @ %s" % (dev, self.baud_var.get())))
        self.log("✔ Connected to %s" % dev)

        def first():
            time.sleep(0.6)
            try:
                self._refresh_board(True)
            except Exception:
                pass  # not MicroPython (e.g. Arduino firmware): console still works
        self.bg(first)

    def disconnect(self):
        self.b.close()
        self.q.put(("conn", False, "Disconnected"))

    def stop(self):
        self.stopped = True
        if self.proc:
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)], creationflags=NOWIN,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    import signal
                    os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
            except Exception:
                pass
        elif self.b.connected:
            self.b.ser.write(b"\x03")

    def soft_reboot(self):
        def f():
            with self.b.lock:
                self.b.ser.write(b"\r\x03\x03\x04")
        self.bg(f)

    def send_line(self):
        t = self.cmd.get()
        self.cmd.delete(0, "end")
        if t:
            self.hist.append(t)
        self.hidx = len(self.hist)
        eol = {"\\r\\n": b"\r\n", "\\n": b"\n", "\\r": b"\r", "none": b""}[self.eol.get()]

        def f():
            with self.b.lock:
                self.b.ser.write(t.encode() + eol)
        self.bg(f)

    def hist_nav(self, d):
        if not self.hist:
            return
        self.hidx = max(0, min(len(self.hist), self.hidx + d))
        self.cmd.delete(0, "end")
        if self.hidx < len(self.hist):
            self.cmd.insert(0, self.hist[self.hidx])

    # ------------------------------------------------- process runner -------
    def run_proc(self, cmd, cwd=None, title="", parser=None, on_done=None):
        if self.proc:
            return self.log("⚠ Another task is running. Press Stop first.")
        self.stopped = False
        self.prog_indet(title)

        def work():
            ok, rc = False, -1
            try:
                self.last_out = collections.deque(maxlen=400)
                self.log("$ " + " ".join(str(c) for c in cmd))
                env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
                p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", bufsize=1, creationflags=NOWIN, env=env,
                                     start_new_session=(os.name != "nt"))
                self.proc = p
                for line in p.stdout:
                    self.last_out.append(line)
                    res = parser(line) if parser else None
                    if not (res and res.get("hide")):
                        self.q.put(("log", line))
                    if res:
                        if res.get("pct") is not None:
                            self.prog_det(res["pct"], res.get("text", ""))
                        elif res.get("indet"):
                            self.prog_indet(res.get("text", ""))
                rc = p.wait()
                ok = rc == 0 and not self.stopped
            except FileNotFoundError as e:
                self.log("❌ %s" % e)
            except Exception as e:
                self.log("❌ %s" % e)
            finally:
                self.proc = None
            self.prog_done(ok, (title.rstrip("…") + (" finished" if ok else " stopped" if self.stopped else " failed")))
            if on_done:
                self.ui(on_done, ok)
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------ PlatformIO ------
    def pio_venv(self):
        return os.path.join(os.path.expanduser("~"), ".espgateway", "pio-venv")

    def pio_venv_bin(self, name):
        d = self.pio_venv()
        p = os.path.join(d, "Scripts" if os.name == "nt" else "bin", name + (".exe" if os.name == "nt" else ""))
        return p if os.path.isfile(p) else None

    def pio_base(self):
        if importlib.util.find_spec("platformio"):
            return [sys.executable, "-m", "platformio"]
        p = self.pio_venv_bin("pio")
        if p:
            return [p]
        for n in ("pio", "platformio"):
            p = shutil.which(n)
            if p:
                return [p]
        return None

    def install_pio(self):
        if os.name == "nt":
            return self.run_proc([sys.executable, "-m", "pip", "install", "-U", "platformio"], title="Installing PlatformIO…")
        # Linux/macOS: system pip is usually locked ("externally managed"), so use a private environment
        d = self.pio_venv()

        def pip_step(ok):
            vp = self.pio_venv_bin("python")
            if ok and vp:
                self.run_proc([vp, "-m", "pip", "install", "-U", "platformio"], title="Installing PlatformIO…",
                              on_done=lambda ok2: ok2 and self.log("✔ PlatformIO installed - press Upload again."))
        if self.pio_venv_bin("python"):
            return pip_step(True)
        os.makedirs(os.path.dirname(d), exist_ok=True)
        self.run_proc([sys.executable, "-m", "venv", d], title="Preparing PlatformIO environment…", on_done=pip_step)

    def is_cpp_text(self, tab):
        return bool(tab) and (tab.lang == "cpp" or (tab.lang == "text" and not tab.path and re.search(r"\bvoid\s+(setup|loop)\s*\(", tab.get_text())))

    def sketch_from_tab(self):
        """Arduino-style: turn the current C++ tab into a hidden project so Build/Upload just work."""
        tab = self.cur_tab()
        if not self.is_cpp_text(tab):
            return False
        if tab.path and os.path.isfile(tab.path) and self.project:
            return False
        ck = self.chip() if self.chip() != "auto" else DEFAULT_CHIP
        base_dir = os.path.join(os.path.expanduser("~"), "espgateway_sketches", "sketch_" + time.strftime("%Y%m%d_%H%M%S"))
        root, n = base_dir, 1
        while os.path.exists(root):
            n += 1
            root = "%s_%d" % (base_dir, n)
        try:
            os.makedirs(os.path.join(root, "src"))
            ini_txt = new_ini(ck)
            if ck != "esp8266":  # same generation of the Arduino core as today's Arduino IDE
                ini_txt = ini_txt.replace("platform = espressif32", "platform = " + PIOARDUINO_URL, 1)
            with open(os.path.join(root, "platformio.ini"), "w", encoding="utf-8", newline="\n") as f:
                f.write(ini_txt)
            # .ino = Arduino-style: PlatformIO adds #include <Arduino.h> and function prototypes itself,
            # so functions can be used before they are defined, exactly like in the Arduino IDE
            main = os.path.join(root, "src", "main.ino")
            code = tab.get_text()
            cleaned = code.replace(SAMPLE_PY, "").rstrip("\n") + "\n" if SAMPLE_PY in code else code
            with open(main, "w", encoding="utf-8", newline="\n") as f:
                f.write(cleaned)
            if cleaned != code:
                tab.text.delete("1.0", "end")
                tab.text.insert("1.0", cleaned)
                tab.text.edit_modified(False)
                self.log("ℹ Removed the leftover Python sample text from your sketch.")
        except OSError as e:
            self.log("❌ Could not create the sketch folder: %s" % e)
            return False
        tab.path, tab.remote, tab.modified = main, None, False
        tab.set_lang(main)
        self.open_project(root)
        self.update_tab_title(tab)
        self.log("✔ Sketch saved in %s  (chip: %s)" % (root, CHIPS[ck]["name"]))
        return True

    def open_circuit(self):
        """2D editor for the board and everything connected to it."""
        win = getattr(self, "circ", None)
        if win is not None and win.winfo_exists():
            win.deiconify()
            win.lift()
            return
        self.circ = CircuitView(self)

    def open_example(self, code, group):
        tab = self.new_tab(code)
        tab.set_lang("example.cpp" if group.startswith("Arduino") else "example.py")
        self.log("ℹ Example opened. %s" % ("Press Upload to build and upload it." if group.startswith("Arduino")
                                             else "Press Run (F5) to run it on the board."))

    def new_sketch(self):
        ck = self.chip() if self.chip() != "auto" else DEFAULT_CHIP
        tab = self.new_tab(new_main(ck))
        tab.set_lang("sketch.cpp")

    def auto_libs(self):
        """Sketch mode only: like the Arduino IDE, add libraries for the #includes the sketch uses."""
        root = self.project
        if not root or os.path.basename(os.path.dirname(root)) != "espgateway_sketches":
            return
        ini = os.path.join(root, "platformio.ini")
        src = ""
        for name in ("main.ino", "main.cpp"):
            try:
                with open(os.path.join(root, "src", name), encoding="utf-8", errors="replace") as f:
                    src = f.read()
                break
            except OSError:
                continue
        specs = libs_for_source(src)
        if not specs:
            return
        try:
            with open(ini, encoding="utf-8", errors="replace") as f:
                txt = f.read()
            envs = ini_envs(txt)
            env = self.env_var.get() if self.env_var.get() in envs else (envs[0] if envs else "")
            new, added = apply_libs(txt, env, specs)
            if added:
                with open(ini, "w", encoding="utf-8", newline="\n") as f:
                    f.write(new)
                self.log("✔ Added libraries for this sketch: " + ", ".join(added))
        except OSError as e:
            self.log("❌ %s" % e)

    def pio_run(self, action, monitor=False):
        tab0 = self.cur_tab()
        if tab0 is not None and not tab0.path and not tab0.remote and self.is_cpp_text(tab0):
            # an unsaved C++ tab is a NEW sketch, even if another project is open
            if not self.sketch_from_tab():
                return
        elif not (self.project and self.is_pio):
            return self.log("⚠ Paste or open C++ code (setup/loop) in the editor, or open a PlatformIO project folder.")
        base = self.pio_base()
        if not base:
            if messagebox.askyesno("PlatformIO", "PlatformIO is not installed. Install it now? (pip install platformio)"):
                self.install_pio()
            return
        self.save_all()
        self.auto_libs()
        env, args = self.env_var.get(), ["run"]
        if env:
            args += ["-e", env]
        if action == "upload":
            port = self.cur_port()
            if not port:
                return self.log("⚠ No port selected")
            self.disconnect()
            args += ["-t", "upload", "--upload-port", port]
        elif action == "clean":
            args += ["-t", "clean"]
        key = "%s|%s" % (self.project, env)
        parser = PioProgress(self.cfg.get("compiles", {}).get(key))
        titles = {"build": "Building…", "upload": "Build + upload…", "clean": "Cleaning…"}

        def done(ok):
            if ok and parser.n > 0:
                self.cfg.setdefault("compiles", {})[key] = parser.n
                save_cfg(self.cfg)
            if ok and action == "upload" and monitor:
                self.after(1800, lambda: None if self.b.connected else self.toggle_connect())
        self.run_proc(base + args, self.project, titles[action], parser.feed, done)

    def load_envs(self):
        envs, default, speed = [], None, None
        if self.is_pio:
            try:
                with open(os.path.join(self.project, "platformio.ini"), encoding="utf-8", errors="replace") as f:
                    txt = f.read()
                envs = re.findall(r"^\[env:([^\]]+)\]", txt, re.M)
                m = re.search(r"^default_envs\s*=\s*([^\n]+)", txt, re.M)
                default = m.group(1).split(",")[0].strip() if m else None
                m = re.search(r"^monitor_speed\s*=\s*(\d+)", txt, re.M)
                speed = m.group(1) if m else None
                cur = default if default in envs else (envs[0] if envs else "")
                ck = chip_for_board(ini_get(txt, cur, "board")) if cur else None
                if ck:
                    self.chip_var.set(CHIPS[ck]["name"])
            except OSError:
                pass
        self.env_cb["values"] = envs
        self.env_var.set(default if default in envs else (envs[0] if envs else ""))
        if speed:
            self.baud_var.set(speed)

    def sync_baud(self):
        try:
            with open(os.path.join(self.project, "platformio.ini"), encoding="utf-8", errors="replace") as f:
                m = re.search(r"^monitor_speed\s*=\s*(\d+)", f.read(), re.M)
            if m:
                self.baud_var.set(m.group(1))
        except Exception:
            pass

    def adapt_chip(self):
        if not (self.project and self.is_pio):
            return self.log("⚠ Open a PlatformIO project first")
        chip = self.chip()
        if chip == "auto":
            return self.log("⚠ Pick a specific chip in the Chip box first")
        self.save_all()
        ini = os.path.join(self.project, "platformio.ini")
        with open(ini, encoding="utf-8", errors="replace") as f:
            txt = f.read()
        name = chip + ("_n16r8" if chip == "esp32s3" else "")
        if "[env:%s]" % name in txt:
            self.env_var.set(name)
            return self.log("ℹ Environment %s already exists – selected it." % name)
        if not messagebox.askyesno("Adapt project", "Add a new environment '%s' to platformio.ini for %s, copying "
                                   "libraries/flags from the first env?" % (name, CHIPS[chip]["name"])):
            return
        with open(ini, "a", encoding="utf-8", newline="\n") as f:
            f.write(("" if txt.endswith("\n") else "\n") + build_chip_env(txt, chip, name))
        for t in self.tabs():
            if t.path and os.path.normcase(t.path) == os.path.normcase(ini) and not t.modified:
                self.nb.forget(t)
                t.destroy()
        self.load_envs()
        self.env_var.set(name)
        self.open_file(ini)
        self.log("✔ Added env %s – selected. Press F5 to build + upload." % name)

    def new_pio_project(self):
        parent = filedialog.askdirectory(title="Where to create the project?")
        if not parent:
            return
        name = simpledialog.askstring("New project", "Project name:", initialvalue="esp32s3_project", parent=self)
        if not name:
            return
        root = os.path.join(parent, name)
        os.makedirs(os.path.join(root, "src"), exist_ok=True)
        ck = self.chip() if self.chip() != "auto" else DEFAULT_CHIP
        for rel, txt in (("platformio.ini", new_ini(ck)), ("src/main.cpp", new_main(ck)), (".gitignore", ".pio\n.vscode\n")):
            with open(os.path.join(root, rel), "w", encoding="utf-8", newline="\n") as f:
                f.write(txt)
        self.open_project(root)
        self.open_file(os.path.join(root, "src", "main.cpp"))

    def clone_repo(self):
        if not shutil.which("git"):
            return messagebox.showinfo("Git needed", "Install Git (git-scm.com) or download the repo as ZIP and use "
                                       "File → Open project folder.")
        url = simpledialog.askstring("Clone", "GitHub URL:", parent=self)
        dest = url and filedialog.askdirectory(title="Clone into which folder?")
        if not url or not dest:
            return
        name = url.rstrip("/").split("/")[-1]
        name = name[:-4] if name.endswith(".git") else name
        target = os.path.join(dest, name)
        self.run_proc(["git", "clone", "--depth", "1", url, target], title="Cloning %s…" % name,
                      on_done=lambda ok: ok and self.open_project(target))

    # ----------------------------------------------------------- project ----
    def open_project_dialog(self):
        p = filedialog.askdirectory(title="Open project folder")
        if p:
            self.open_project(p)

    def open_project(self, path):
        path = os.path.abspath(path)
        self.project = path
        self.is_pio = os.path.isfile(os.path.join(path, "platformio.ini"))
        rec = [p for p in self.cfg.get("recent", []) if p != path]
        self.cfg["recent"] = ([path] + rec)[:8]
        self.cfg["last_project"] = path
        save_cfg(self.cfg)
        self.load_envs()
        self.plabel.config(text="%s  (%s)" % (os.path.basename(path), "PlatformIO" if self.is_pio else "folder"))
        self.p_refresh()
        self.left.select(0)
        self.on_tab_changed()
        self.log("✔ Opened %s%s" % (path, "  [PlatformIO: env %s]" % self.env_var.get() if self.is_pio else ""))
        if self.is_pio:
            main = os.path.join(path, "src", "main.cpp")
            if os.path.isfile(main) and not self.tabs():
                self.open_file(main)

    def p_refresh(self):
        self.ptree.delete(*self.ptree.get_children())
        if self.project:
            r = self.ptree.insert("", "end", iid=self.project, text="📁 " + os.path.basename(self.project), open=True)
            self.p_fill(r, self.project)

    def p_fill(self, node, path):
        for c in self.ptree.get_children(node):
            self.ptree.delete(c)
        try:
            names = sorted(os.listdir(path), key=lambda n: (not os.path.isdir(os.path.join(path, n)), n.lower()))
        except OSError:
            return
        for n in names:
            if n in IGNORE:
                continue
            fp = os.path.join(path, n)
            isd = os.path.isdir(fp)
            self.ptree.insert(node, "end", iid=fp, text=("📁 " if isd else "📄 ") + n)
            if isd:
                self.ptree.insert(fp, "end", iid="dummy:" + fp, text="")

    def p_expand(self, e):
        node = self.ptree.focus()
        kids = self.ptree.get_children(node)
        if kids and kids[0].startswith("dummy:"):
            self.p_fill(node, node)

    def p_sel(self):
        s = self.ptree.selection()
        return s[0] if s else self.project

    def p_dir(self):
        s = self.p_sel()
        return s if s and os.path.isdir(s) else os.path.dirname(s or "") or self.project

    def p_menu(self, e):
        i = self.ptree.identify_row(e.y)
        if i:
            self.ptree.selection_set(i)
        self.pmenu.tk_popup(e.x_root, e.y_root)

    def p_open(self):
        s = self.p_sel()
        if s and os.path.isfile(s):
            self.open_file(s)

    def p_new_file(self):
        if not self.project:
            return self.log("⚠ Open a project folder first")
        n = simpledialog.askstring("New file", "File name:", parent=self)
        if n:
            p = os.path.join(self.p_dir(), n)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "a").close()
            self.p_refresh()
            self.open_file(p)

    def p_new_folder(self):
        if not self.project:
            return self.log("⚠ Open a project folder first")
        n = simpledialog.askstring("New folder", "Folder name:", parent=self)
        if n:
            os.makedirs(os.path.join(self.p_dir(), n), exist_ok=True)
            self.p_refresh()

    def p_rename(self):
        s = self.p_sel()
        if s and s != self.project:
            n = simpledialog.askstring("Rename", "New name:", initialvalue=os.path.basename(s), parent=self)
            if n:
                os.rename(s, os.path.join(os.path.dirname(s), n))
                self.p_refresh()

    def p_delete(self):
        s = self.p_sel()
        if s and s != self.project and messagebox.askyesno("Delete", "Delete %s ?" % s):
            shutil.rmtree(s) if os.path.isdir(s) else os.remove(s)
            self.p_refresh()

    def p_upload(self):
        s = self.p_sel()
        if s and os.path.isfile(s):
            self.upload_paths([(s, self.remote_path(s))])

    # ------------------------------------------------------ board files -----
    def remote_path(self, local):
        if self.project:
            try:
                rel = os.path.relpath(local, self.project)
                if not rel.startswith(".."):
                    return "/" + rel.replace("\\", "/")
            except ValueError:
                pass
        return "/" + os.path.basename(local)

    def remote_for(self, tab):
        return tab.remote or (self.remote_path(tab.path) if tab.path else "/main.py")

    def _refresh_board(self, quick=False):
        with self.b.session(quick):
            out = self.b.exec(LS_CODE, 15)
        import ast
        self.q.put(("tree", ast.literal_eval(out.decode().strip())))

    def fill_board_tree(self, items):
        self.btree.delete(*self.btree.get_children())
        self.board_kinds = {}
        for path, isdir, size in items:
            par = path.rsplit("/", 1)[0]
            par = par if par in self.board_kinds else ""
            self.btree.insert(par, "end", iid=path, text=("📁 " if isdir else "📄 ") + path.rsplit("/", 1)[1],
                              values=("" if isdir else "{:,}".format(size)), open=True)
            self.board_kinds[path] = bool(isdir)

    def bsel(self):
        s = self.btree.selection()
        return s[0] if s else None

    def board_dir(self):
        s = self.bsel()
        return "/" if not s else s if self.board_kinds.get(s) else (s.rsplit("/", 1)[0] or "/")

    def upload(self):
        files = filedialog.askopenfilenames(title="Upload to board")
        if files:
            d = self.board_dir().rstrip("/")
            self.upload_paths([(f, d + "/" + os.path.basename(f)) for f in files])

    def upload_paths(self, pairs):
        def f():
            blobs = []
            for lp, rp in pairs:
                with open(lp, "rb") as fh:
                    blobs.append((rp, fh.read()))
            total = max(1, sum(len(d) for _, d in blobs))
            with self.b.session():
                self.b.put_many(blobs, lambda n: self.prog_det(100.0 * n / total, "Uploading %d file(s)…" % len(blobs)))
                for rp, data in blobs:
                    self.log("✔ %s  (%s B)" % (rp, "{:,}".format(len(data))))
                out = self.b.exec(LS_CODE, 15)
            import ast
            self.q.put(("tree", ast.literal_eval(out.decode().strip())))
            self.prog_done(True, "Uploaded %d file(s), %s B" % (len(blobs), "{:,}".format(total)))
        self.bg(f)

    def upload_tab(self, tab, remote):
        data = tab.get_text().encode()

        def f():
            with self.b.session():
                self.b.put(remote, data, lambda n: self.prog_det(100.0 * n / max(1, len(data)), "Uploading " + remote))
            self.log("✔ Uploaded %s (%d B)" % (remote, len(data)))
            self.prog_done(True, "Uploaded " + remote)
        self.bg(f)

    def save_to_board(self):
        tab = self.cur_tab()
        if not tab:
            return
        if tab.remote is None:
            r = simpledialog.askstring("Save to board", "Remote path:", initialvalue=self.remote_for(tab), parent=self)
            if not r:
                return
            tab.remote = r
            self.update_tab_title(tab)
        self.save_tab(tab, upload=True)

    def deploy(self):
        tab = self.cur_tab()
        if not tab:
            return
        data = tab.get_text().encode()

        def f():
            with self.b.lock:
                with self.b.session():
                    self.b.put("/main.py", data, lambda n: self.prog_det(100.0 * n / max(1, len(data)), "Uploading /main.py"))
                self.log("✔ Uploaded /main.py – rebooting")
                self.prog_done(True, "Deployed main.py")
                self.b.ser.write(b"\x04")
        self.bg(f)

    def sync_project(self):
        if not self.project:
            return self.log("⚠ Open a project folder first")
        pairs = []
        for root, dirs, files in os.walk(self.project):
            dirs[:] = [d for d in dirs if d not in IGNORE and d != ".vscode"]
            for fn in files:
                if os.path.splitext(fn)[1].lower() in TEXT_EXT and fn != "platformio.ini":
                    lp = os.path.join(root, fn)
                    pairs.append((lp, self.remote_path(lp)))
        if not pairs:
            return self.log("⚠ No uploadable files (.py, .json, .html …) found in project")
        self.save_all()
        self.log("Syncing %d files…" % len(pairs))
        self.upload_paths(pairs)

    def download(self):
        s = self.bsel()
        if not s or self.board_kinds.get(s):
            return self.log("⚠ Select a file on the board first")
        dest = filedialog.asksaveasfilename(initialfile=s.rsplit("/", 1)[-1])
        if not dest:
            return

        def f():
            with self.b.session():
                data = self.b.get(s)
            with open(dest, "wb") as fh:
                fh.write(data)
            self.log("✔ Saved %s (%d B)" % (dest, len(data)))
        self.bg(f)

    def mkdir(self):
        n = simpledialog.askstring("New folder on board", "Folder name:", parent=self)
        if n:
            p = self.board_dir().rstrip("/") + "/" + n

            def f():
                with self.b.session():
                    self.b.exec(MKDIRS_CODE % p)
                self._refresh_board()
            self.bg(f)

    def delete(self):
        s = self.bsel()
        if not s or not messagebox.askyesno("Delete", "Delete %s from the board?" % s):
            return

        def f():
            with self.b.session():
                self.b.exec(RM_CODE % s)
            self.log("🗑 Deleted " + s)
            self._refresh_board()
        self.bg(f)

    def open_board_file(self):
        s = self.bsel()
        if not s or self.board_kinds.get(s):
            return

        def f():
            with self.b.session():
                data = self.b.get(s)
            try:
                self.q.put(("editor", s, data.decode().replace("\r\n", "\n")))
            except UnicodeDecodeError:
                self.log("⚠ Binary file – use Download instead")
        self.bg(f)

    # ------------------------------------------------------------- run ------
    def run_current(self):
        tab = self.cur_tab()
        if tab is None:
            return
        if tab.lang == "python" and not (self.is_pio and tab.path and tab.path.endswith("extra_script.py")):
            return self.run_on_board(tab)
        if self.is_cpp_text(tab) and (not tab.path or not (self.is_pio and self.project)):
            return self.pio_run("upload", True)
        if self.is_pio:
            return self.pio_run("upload", True)
        self.log("⚠ To build C++ open the project folder (with platformio.ini). For Python, open a .py file.")

    def run_on_board(self, tab):
        code = tab.get_text()
        try:
            compile(code, "<editor>", "exec")
        except SyntaxError as e:
            self.log("❌ SyntaxError: %s (line %s)" % (e.msg, e.lineno))
            if e.lineno:
                tab.goto(e.lineno)
            return
        if not self.b.connected:
            return self.log("⚠ Not connected. Pick a port and click Connect.")

        def f():
            self.stopped = False
            self.prog_indet("Running on board… (Stop to interrupt)")
            self.log("▶ Running…")
            ok = True
            with self.b.session():
                try:
                    self.b.exec(code, timeout=1e9, cb=lambda d: self.q.put(("log", d.decode(errors="replace"))))
                except RuntimeError as e:
                    ok = False
                    self.log("\n" + str(e))
            self.prog_done(ok, "Run finished" if ok else "Run stopped / error")
        self.bg(f)

    # --------------------------------------------------------- firmware -----
    def esp_jobs(self, jobs, title, cleanup=None, auto_connect=False):
        dev = self.cur_port()
        if not dev:
            return self.log("⚠ No port selected")
        self.disconnect()
        ladder = baud_ladder(int(self.fwbaud.get() or 921600))
        major = esptool_major()

        def step(i, bi=0):
            if i >= len(jobs):
                if cleanup:
                    cleanup()
                if auto_connect:
                    self.after(2500, lambda: None if self.b.connected else self.toggle_connect())
                return
            # only the command (first word) and --options are renamed; file paths and offsets must stay untouched
            args = esp_args(jobs[i], major)
            cmd = esp_base(self.chip(), dev, ladder[bi], major) + args
            parser = EspProgress()

            def done(ok):
                text = "".join(self.last_out)
                ck = chip_from_text(text)
                if ck and self.chip() == "auto":
                    self.chip_var.set(CHIPS[ck]["name"])
                if ok:
                    return step(i + 1, bi)
                if is_baud_error(text) and bi + 1 < len(ladder):
                    self.log("↻ Retrying at %d baud…" % ladder[bi + 1])
                    return step(i, bi + 1)
                self.problem_text(text, "flash")
                if cleanup:
                    cleanup()
            self.run_proc(cmd, title=title, parser=parser.feed, on_done=done)
        step(0)

    def install_builtin(self):
        chip = self.chip()
        if chip not in ("esp32s3", "auto") or not FW_B64.strip():
            c = CHIPS.get(chip)
            if not c or not c.get("mp"):
                return messagebox.showinfo("MicroPython", "No ready MicroPython build for this chip here. Flash a .bin below "
                                           "or use PlatformIO (C++/Arduino) instead.")
            import webbrowser
            webbrowser.open("https://micropython.org/download/%s/" % c["mp"])
            self.fw_var.set("")
            self.off_var.set(hex(c["boot"]))
            return messagebox.showinfo("MicroPython for %s" % c["name"], "The download page opened. Download the .bin, "
                                       "pick it under 'Flash any .bin' (offset %s is already filled in) and press "
                                       "'Flash .bin'." % hex(c["boot"]))
        if chip == "auto":
            self.chip_var.set(CHIPS["esp32s3"]["name"])
        if not messagebox.askyesno("Install MicroPython", "Erase the whole flash and install the built-in MicroPython "
                                   "(ESP32-S3 SPIRAM_OCT build)?\n(All files on the board are lost.)"):
            return
        import base64, zlib, tempfile, hashlib
        path = os.path.join(tempfile.gettempdir(), "esp32s3_micropython.bin")
        raw = zlib.decompress(base64.b64decode(FW_B64))
        if hashlib.sha256(raw).hexdigest() != FW_SHA256:
            return self.log("❌ The built-in firmware failed its integrity check, so nothing was flashed. Download espgateway.py again.")
        with open(path, "wb") as f:
            f.write(raw)

        def cleanup():
            try:
                os.remove(path)
            except OSError:
                pass
        self.esp_jobs([["erase_flash"], ["write_flash", "-z", "0x0", path]], "Installing MicroPython…", cleanup, True)

    def flash(self):
        fw = self.fw_var.get()
        if not os.path.isfile(fw):
            return self.log("⚠ Choose a firmware .bin first")
        self.esp_jobs([["write_flash", "-z", self.off_var.get(), fw]], "Flashing…")

    def erase(self):
        if messagebox.askyesno("Erase", "Erase the entire flash (all files lost)?"):
            self.esp_jobs([["erase_flash"]], "Erasing flash…")

    def chip_info(self):
        self.esp_jobs([["flash_id"]], "Reading chip info…")

    # -------------------------------------------------------------- misc ----
    # ------------------------------------------------------- problems ------
    def build_problems_panel(self):
        f = ttk.Frame(self.bot)
        self.bot.add(f, text="Problems")
        bar = ttk.Frame(f)
        bar.pack(side="top", fill="x")
        for t, c in [("Explain / Fix", self.prob_explain), ("Go to line", self.prob_goto), ("Decode backtrace", self.prob_decode),
                     ("Clear", self.prob_clear)]:
            ttk.Button(bar, text=t, command=c).pack(side="left", padx=2, pady=2)
        self.ptable = ttk.Treeview(f, columns=("sev", "where", "msg"), show="headings", selectmode="browse", height=6)
        for c_, w_, t_ in (("sev", 70, "Type"), ("where", 190, "Where"), ("msg", 700, "Message")):
            self.ptable.heading(c_, text=t_)
            self.ptable.column(c_, width=w_, stretch=(c_ == "msg"))
        self.ptable.pack(fill="both", expand=True)
        self.ptable.bind("<Double-1>", lambda e: self.prob_goto())
        self.problems, self.collectors = {}, {}

    def collect(self, text):
        self.linebuf += text.replace("\r", "").replace("\ufffd", "\n")
        *lines, self.linebuf = self.linebuf.split("\n")
        self.linebuf = self.linebuf[-2000:]
        col = self.collectors.setdefault("main", ProblemCollector("run"))
        for ln in lines:
            if ln.lstrip().startswith(("❌", "⚠", "✔", "▶", "$", "↻", "ℹ")):
                continue
            for kind, p in col.feed(ln):
                self.show_problem(kind, p)

    def problem_text(self, text, origin="run"):
        col = ProblemCollector(origin)
        for ln in text.splitlines():
            for kind, p in col.feed(ln):
                self.show_problem(kind, p)
        return None

    def show_problem(self, kind, p):
        where = ("%s:%s" % (os.path.basename(p.file), p.line)) if p.file else p.origin
        vals = (p.sev, where, (p.msg + ("  (×%d)" % p.count if p.count > 1 else ""))[:240])
        if kind == "new" or id(p) not in self.problems:
            iid = self.ptable.insert("", "end", values=vals)
            self.problems[iid] = p
            self.problems[id(p)] = iid
            if p.sev == "error":
                self.bot.select(1)
        else:
            self.ptable.item(self.problems[id(p)], values=vals)

    def prob_sel(self):
        s = self.ptable.selection()
        return self.problems.get(s[0]) if s else None

    def prob_clear(self):
        self.ptable.delete(*self.ptable.get_children())
        self.problems, self.collectors = {}, {}

    def prob_goto(self):
        p = self.prob_sel()
        if p and p.file:
            f = p.file if os.path.isabs(p.file) else os.path.join(self.project or "", p.file)
            if os.path.isfile(f):
                self.open_file(f, p.line)

    def prob_explain(self):
        p = self.prob_sel()
        if not p:
            return
        d = p.diag
        if not d:
            return messagebox.showinfo("Error Doctor", "No known fix for this one yet.\nCheck the Console tab for the full message.")
        extra = ""
        for label, kind, arg in d.fixes:
            if kind == "ini_platform" and self.project and self.is_pio:
                ini = os.path.join(self.project, "platformio.ini")
                try:
                    with open(ini, encoding="utf-8", errors="replace") as fh:
                        txt = fh.read()
                    env = self.env_var.get() or (ini_envs(txt) or [""])[0]
                    new = ini_set_key(txt, env, "platform", PIOARDUINO_URL)
                    if new is None:
                        return self.log("❌ Environment %s not found in platformio.ini" % env)
                    if messagebox.askyesno("Switch platform", "Set platform = pioarduino (Arduino core 3.x) for env '%s'?\n"
                                           "The old file is saved as platformio.ini.bak. The next build downloads the new toolchain "
                                           "(a few minutes, once)." % env):
                        import shutil as _sh
                        _sh.copyfile(ini, ini + ".bak")
                        with open(ini, "w", encoding="utf-8", newline="\n") as fh:
                            fh.write(new)
                        for t in self.tabs():
                            if t.path and os.path.normcase(t.path) == os.path.normcase(ini) and not t.modified:
                                self.nb.forget(t)
                                t.destroy()
                        self.load_envs()
                        self.log("✔ Platform switched to pioarduino. Press Build / Upload.")
                except OSError as e:
                    self.log("❌ %s" % e)
                return
            if kind == "ini" and self.project:
                ini = os.path.join(self.project, "platformio.ini")
                ck = self.chip() if self.chip() != "auto" else DEFAULT_CHIP
                if messagebox.askyesno("Repair platformio.ini", "Save the current platformio.ini as platformio.ini.bak and write a valid one for %s?" % CHIPS[ck]["name"]):
                    try:
                        import shutil as _sh
                        if os.path.isfile(ini):
                            _sh.copyfile(ini, ini + ".bak")
                        with open(ini, "w", encoding="utf-8", newline="\n") as fh:
                            fh.write(new_ini(ck))
                        for t in self.tabs():
                            if t.path and os.path.normcase(t.path) == os.path.normcase(ini) and not t.modified:
                                self.nb.forget(t)
                                t.destroy()
                        self.load_envs()
                        self.open_file(ini)
                        self.log("✔ platformio.ini repaired (old one saved as platformio.ini.bak). Press Build.")
                    except OSError as e:
                        self.log("❌ %s" % e)
                return
            if kind == "lib" and self.project and self.is_pio and LIB_MAP.get(arg["header"]):
                v = LIB_MAP[arg["header"]]
                specs = [v] if isinstance(v, str) else list(v)
                ini = os.path.join(self.project, "platformio.ini")
                try:
                    with open(ini, encoding="utf-8", errors="replace") as fh:
                        txt = fh.read()
                    envs = ini_envs(txt)
                    env = self.env_var.get() if self.env_var.get() in envs else (envs[0] if envs else "")
                    new, added = apply_libs(txt, env, specs)
                    if not added:
                        extra = "\n\n(%s is already in lib_deps.)" % ", ".join(specs)
                    elif messagebox.askyesno("Add library", "Add %s to lib_deps of '%s' in platformio.ini?" % (", ".join(added), env)):
                        with open(ini, "w", encoding="utf-8", newline="\n") as fh:
                            fh.write(new)
                        self.log("✔ Added library: " + ", ".join(added) + " - build again.")
                        return
                except OSError as e:
                    self.log("❌ %s" % e)
                continue
            if kind == "lib":
                import webbrowser
                webbrowser.open("https://registry.platformio.org/search?q=header%%3A%s" % arg["header"])
                extra = "\n\n(Opened the PlatformIO library search for %s.)" % arg["header"]
        messagebox.showinfo(d.title, "Why: %s\n\nFix: %s%s" % (d.why, d.fix, extra))

    def prob_decode(self):
        p = self.prob_sel()
        bt = p.extra.get("bt") if p else None
        if not bt:
            return messagebox.showinfo("Backtrace", "Select a crash (Guru Meditation) that printed a Backtrace line.")
        ck = self.chip() if self.chip() != "auto" else DEFAULT_CHIP
        tool = find_addr2line(ck)
        elf = os.path.join(self.project or "", ".pio", "build", self.env_var.get() or "", "firmware.elf")
        if not (tool and os.path.isfile(elf)):
            return messagebox.showinfo("Backtrace", "Need a PlatformIO build (firmware.elf) and its toolchain. Build the project first.")
        out = subprocess.run([tool, "-pfiaC", "-e", elf] + bt, capture_output=True, text=True, creationflags=NOWIN).stdout
        self.log("Backtrace decoded:\n" + out)

    def banner(self):
        self.log("%s v%s" % (APP_NAME, __version__))
        if not credit_ok():
            self.log("⚠ This copy has altered credit/licence text and is not the original by Advik Kenjale.")

    def show_about(self):
        ok = credit_ok()
        messagebox.showinfo("About " + APP_NAME, "%s\n%s\n%s\n\nVersion %s\nIntegrity: %s\n\n"
                            "Free for non-commercial use, sharing and modification, with credit to the author kept. "
                            "Commercial use needs the author's written permission. See LICENSE.\n"
                            "Built-in MicroPython firmware is MIT-licensed (see THIRD_PARTY_NOTICES.md)." % (
                                APP_NAME, CREDIT, NOTICE, __version__,
                                "original" if ok else "MODIFIED COPY - credit/notice altered"))

    def show_help(self):
        messagebox.showinfo("Shortcuts & tips", (
            "F5  Run: .py → runs instantly on the board (RAM) | C++ project → build + upload + monitor\n"
            "F6  Deploy current file as main.py + reboot      F10  Sync project folder to board\n"
            "F7  Build   F8  Upload   F9  Build+Upload+Monitor   Shift+F5  Stop\n"
            "Ctrl+S save (also uploads if the tab is linked to the board)   Ctrl+B save to board\n"
            "Ctrl+F find, Ctrl+H replace, Ctrl+Shift+F find in files, Ctrl+G go to line\n"
            "Ctrl+/ comment, Ctrl+D duplicate line, Alt+Up/Down move line, Ctrl+wheel zoom\n\n"
            "Click an error line in the console to jump to the file.\n"
            "GitHub PlatformIO projects: File → Clone / Open project folder → Run → 'Adapt project for my ESP32-S3 N16R8'.\n"
            "Python / PlatformIO need internet on first build (toolchain download)."))

    def on_exit(self):
        for t in self.tabs():
            if t.modified and not self.close_tab(t):
                return
        self.cfg.update(chip=self.chip(), theme=self.theme, font=self.font.cget("size"), wrap=self.wrap.get(),
                        autoupload=self.autoup.get(), geometry=self.geometry())
        save_cfg(self.cfg)
        self.b.close()
        self.destroy()


