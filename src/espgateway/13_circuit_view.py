# ============================================================================ 2D circuit editor ==
# [AK-WM] espgateway - Advik Kenjale
def part_footprint(p):
    """Top-down size in mm. Small parts get a minimum size so their name and terminal labels stay readable."""
    t = PART_TYPES[p["type"]]
    return max(t["size"][0], 22), max(t["size"][2], 12)


def part_terminals(p):
    """[(name, kind)]: the part's signal pins first, then its power rails."""
    t = PART_TYPES[p["type"]]
    return [(r, "role") for r, _ in t["roles"]] + [(r, "rail") for r in t["power"]]


def layout_parts(board_key, parts, force=False):
    """Give every part without a position a free spot above/below the board, nearest the pins it uses (pure)."""
    b = BOARDS[board_key]
    half = b["size"][1] / 2
    gp = {g: pos for _, _, _, _, g, pos in pin_positions(board_key) if g is not None}
    placed = [] if force else [(p["pos"][0] - part_footprint(p)[0] / 2, p["pos"][1] - part_footprint(p)[1] / 2,
                                p["pos"][0] + part_footprint(p)[0] / 2, p["pos"][1] + part_footprint(p)[1] / 2) for p in parts if p.get("pos")]
    todo = []
    for idx, p in enumerate(parts):
        if p.get("pos") and not force:
            continue
        pts = [gp[v] for v in p["pins"].values() if v in gp]
        side = 1 if (not pts or sum(q[2] for q in pts) >= 0) else -1
        todo.append((side, sum(q[0] for q in pts) / len(pts) if pts else 0.0, idx))
    for side, _ax, idx in sorted(todo):
        p = parts[idx]
        w, d = part_footprint(p)
        done = False
        for row in range(8):
            zc = side * (half + 32 + row * 30 + d / 2)
            x = -75.0
            while x + w <= 75:
                r = (x, zc - d / 2, x + w, zc + d / 2)
                if all(r[2] + 4 <= a or r[0] - 4 >= c or r[3] + 4 <= b2 or r[1] - 4 >= d2 for a, b2, c, d2 in placed):
                    p["pos"] = [round(x + w / 2, 1), round(zc, 1)]
                    placed.append(r)
                    done = True
                    break
                x += 3.0
            if done:
                break
        if not done:
            p["pos"] = [0.0, side * (half + 32)]


def pin_states(board_key, parts):
    bad = {g for s, _, g in check_circuit(board_key, parts) if g is not None and s == "bad"}
    st = {}
    for p in parts:
        for r, _ in PART_TYPES[p["type"]]["roles"]:
            g = p["pins"].get(r)
            if g is not None:
                st[g] = "bad" if g in bad else "used"
    return st


def compute_wires(board_key, parts):
    """[(start_xz, end_xz, color, part_index, terminal)]: start on the board pin, end on the part's terminal (pure)."""
    pins = pin_positions(board_key)
    gp = {g: (pos[0], pos[2]) for _, _, _, _, g, pos in pins if g is not None}
    rails = {k: [(pos[0], pos[2]) for _, _, _, kk, _, pos in pins if kk == k] for k in ("3v3", "5v", "gnd")}
    used, out = {}, []
    for idx, p in enumerate(parts):
        if not p.get("pos"):
            continue
        px, pz = p["pos"]
        w, d = part_footprint(p)
        above = pz > 0
        ez = pz - d / 2 if above else pz + d / 2          # the edge that faces the board
        terms = part_terminals(p)
        n, sig = len(terms), 0
        for ti, (name, kind) in enumerate(terms):
            tx = px + (ti - (n - 1) / 2) * min(5.0, w / (n + 1))
            if kind == "role":
                g = p["pins"].get(name)
                if g not in gp:
                    continue
                start, color = gp[g], ROLE_COLOR.get(name) or SIG_COLORS[(idx + sig) % len(SIG_COLORS)]
                sig += 1
            else:
                cands = rails[name]
                if not cands:
                    continue
                same = [c for c in cands if (c[1] >= 0) == above] or cands
                start = min(same, key=lambda c: abs(c[0] - tx) + 6 * used.get((name, c), 0))
                used[(name, start)] = used.get((name, start), 0) + 1
                color = RAIL_COLOR[name]
            out.append((start, (tx, ez), color, idx, name))
    return out


def _text_on(hexcol):
    r, g, b = int(hexcol[1:3], 16), int(hexcol[3:5], 16), int(hexcol[5:7], 16)
    return "#212121" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "#ffffff"


class CircuitView(tk.Toplevel):
    """Flat 2D wiring editor: drag parts, drag from a board pin onto a part to wire it, wheel = zoom, empty-drag = move."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Circuit editor - " + APP_NAME)
        self.geometry("1200x760")
        self.state_key = app.project or "scratch"
        saved = (app.cfg.get("circuits") or {}).get(self.state_key, {})
        chip = app.chip() if app.chip() != "auto" else "esp32s3"
        self.board_key = saved.get("board") if saved.get("board") in BOARDS else default_board_for_chip(chip)
        self.parts = saved.get("parts", [])
        self.sc, self.ox, self.oy, self.fit_pending = 8.0, 0.0, 0.0, True
        self.sel, self.mode, self.grab, self.rubber = None, None, (0, 0), None
        self.pin_hits, self.part_rects, self._last = [], [], (0, 0)
        left = ttk.Frame(self, padding=8)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="Board").pack(anchor="w")
        self.board_var = tk.StringVar(value=BOARDS[self.board_key]["name"])
        cb = ttk.Combobox(left, textvariable=self.board_var, state="readonly", width=36, values=[b["name"] for b in BOARDS.values()])
        cb.pack(fill="x")
        cb.bind("<<ComboboxSelected>>", self.on_board)
        row = ttk.Frame(left)
        row.pack(fill="x", pady=6)
        for t, c in (("Detect from code", self.detect), ("Add part…", lambda: self.part_dialog()), ("Edit", self.edit_sel), ("Remove", self.remove_sel)):
            ttk.Button(row, text=t, command=c).pack(side="left", padx=1)
        self.tree = ttk.Treeview(left, columns=("t", "p"), show="headings", height=9, selectmode="browse")
        self.tree.heading("t", text="Part")
        self.tree.heading("p", text="Pins")
        self.tree.column("t", width=130)
        self.tree.column("p", width=170)
        self.tree.pack(fill="x")
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_sel)
        self.tree.bind("<Double-1>", lambda e: self.edit_sel())
        ttk.Label(left, text="Checks").pack(anchor="w", pady=(8, 0))
        self.checks = tk.Text(left, height=10, width=44, wrap="word", bd=0, highlightthickness=1, font=("TkDefaultFont", 9))
        self.checks.pack(fill="x")
        for tag, col in (("bad", "#e53935"), ("warn", "#fb8c00"), ("ok", "#43a047")):
            self.checks.tag_configure(tag, foreground=col)
        row = ttk.Frame(left)
        row.pack(fill="x", pady=6)
        ttk.Button(row, text="Copy wiring list", command=self.copy_wiring).pack(side="left", padx=1)
        ttk.Button(row, text="Tidy parts", command=self.tidy).pack(side="left", padx=1)
        ttk.Button(row, text="Fit view", command=self.fit_view).pack(side="left", padx=1)
        self.info = ttk.Label(left, wraplength=300, justify="left",
                              text="Drag a part to move it.\nDrag from a board pin onto a part to wire it.\nWheel = zoom · drag empty space = move view\nRight-click a part for more.")
        self.info.pack(fill="x", pady=4)
        self.cv = tk.Canvas(self, highlightthickness=0, takefocus=1)
        self.cv.pack(side="right", fill="both", expand=True)
        cv = self.cv
        cv.bind("<ButtonPress-1>", self.on_press)
        cv.bind("<B1-Motion>", self.on_drag)
        cv.bind("<ButtonRelease-1>", self.on_release)
        cv.bind("<ButtonPress-3>", self.on_right)
        cv.bind("<MouseWheel>", lambda e: self.on_zoom(e, 1 if e.delta > 0 else -1))
        cv.bind("<Button-4>", lambda e: self.on_zoom(e, 1))
        cv.bind("<Button-5>", lambda e: self.on_zoom(e, -1))
        cv.bind("<Motion>", self.on_hover)
        cv.bind("<Double-Button-1>", self.on_double)
        cv.bind("<Delete>", lambda e: self.remove_sel())
        cv.bind("<Configure>", lambda e: self.draw())
        self.rebuild()
        if not self.parts:
            self.detect(silent=True)

    # ------------------------------------------------------------------ model ----
    def rebuild(self, save=True, relayout=False):
        layout_parts(self.board_key, self.parts, force=relayout)
        self.tree.delete(*self.tree.get_children())
        for i, p in enumerate(self.parts):
            self.tree.insert("", "end", iid=str(i), values=(p["name"], " ".join("%s=%s" % kv for kv in p["pins"].items())))
        if self.sel is not None and self.sel < len(self.parts):
            self.tree.selection_set(str(self.sel))
        else:
            self.sel = None
        self.checks.configure(state="normal")
        self.checks.delete("1.0", "end")
        res = check_circuit(self.board_key, self.parts)
        if not self.parts:
            self.checks.insert("end", "No parts yet. Press 'Detect from code' or 'Add part…'.")
        elif not res:
            self.checks.insert("end", "✔ No pin problems found.", "ok")
        for sev, text, _ in res:
            self.checks.insert("end", ("✖ " if sev == "bad" else "⚠ ") + text + "\n", sev)
        if not BOARDS[self.board_key]["exact"]:
            self.checks.insert("end", "\nℹ This board layout is approximate: compare with the labels printed on your board.", "warn")
        self.checks.configure(state="disabled")
        if save:
            self.app.cfg.setdefault("circuits", {})[self.state_key] = dict(board=self.board_key, parts=self.parts)
            save_cfg(self.app.cfg)
        self.draw()

    def on_board(self, _e=None):
        self.board_key = next(k for k, b in BOARDS.items() if b["name"] == self.board_var.get())
        self.fit_pending = True
        self.rebuild(relayout=True)

    def detect(self, silent=False):
        tab = self.app.cur_tab()
        if not tab:
            return self.info.config(text="Open a file first, then press Detect.")
        found = detect_circuit(tab.get_text(), "python" if tab.lang == "python" else "cpp", self.board_key)
        if not found:
            if not silent:
                self.info.config(text="Nothing recognised in the current file (looks for pinMode, Wire.begin, NeoPixel, DHT, Servo, Pin(...) ...).")
            return
        if self.parts and not silent and not messagebox.askyesno("Detect", "Replace the current parts with the %d detected from your code?" % len(found), parent=self):
            return
        self.parts, self.sel, self.fit_pending = found, None, True
        self.info.config(text="Detected %d part(s) from your code. Check the pins match your real wiring." % len(found))
        self.rebuild()

    def tidy(self):
        self.fit_pending = True
        self.rebuild(relayout=True)

    def part_dialog(self, part=None):
        d = tk.Toplevel(self)
        d.title("Edit part" if part else "Add part")
        d.transient(self)
        types = list(PART_TYPES)
        labels = [PART_TYPES[t]["label"] for t in types]
        tvar = tk.StringVar(value=PART_TYPES[part["type"] if part else "led"]["label"])
        nvar = tk.StringVar(value=part["name"] if part else "")
        f = ttk.Frame(d, padding=12)
        f.pack()
        ttk.Label(f, text="Type").grid(row=0, column=0, sticky="w", pady=2)
        tcb = ttk.Combobox(f, textvariable=tvar, values=labels, state="readonly", width=28)
        tcb.grid(row=0, column=1, pady=2)
        ttk.Label(f, text="Name").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Entry(f, textvariable=nvar, width=30).grid(row=1, column=1, pady=2)
        rf = ttk.Frame(f)
        rf.grid(row=2, column=0, columnspan=2, pady=6, sticky="w")
        rvars = {}
        gpios = [str(g) for g in board_gpios(self.board_key)]
        b = BOARDS[self.board_key]
        taken = {g for q in self.parts if q is not part for g in q["pins"].values()}

        def free_pin(kind):
            for g in board_gpios(self.board_key):
                n = b["notes"].get(g)
                if g in taken or (n and n[0] in ("bad", "warn")) or (kind in ("out", "pwm") and g in b["input_only"]):
                    continue
                taken.add(g)
                return str(g)
            return ""

        def build(*_):
            for w in rf.winfo_children():
                w.destroy()
            rvars.clear()
            t = types[labels.index(tvar.get())]
            for i, (r, kind) in enumerate(PART_TYPES[t]["roles"]):
                ttk.Label(rf, text="%s  →  GPIO" % r).grid(row=i, column=0, sticky="w", pady=2)
                keep = part and part["type"] == t and part["pins"].get(r) is not None
                v = tk.StringVar(value=str(part["pins"][r]) if keep else (str(b["i2c"][0 if r == "SDA" else 1]) if kind == "bus" else free_pin(kind)))
                ttk.Combobox(rf, textvariable=v, values=gpios, width=6, state="readonly").grid(row=i, column=1, padx=8)
                rvars[r] = v
        tcb.bind("<<ComboboxSelected>>", build)
        build()

        def ok():
            t = types[labels.index(tvar.get())]
            pins = {r: int(v.get()) for r, v in rvars.items() if v.get()}
            name = nvar.get().strip() or PART_TYPES[t]["label"].split(" (")[0]
            if part:
                if t != part["type"]:
                    part.pop("pos", None)
                part.update(type=t, name=name, pins=pins)
            else:
                self.parts.append(dict(type=t, name=name, pins=pins))
            d.destroy()
            self.rebuild()
        bar = ttk.Frame(f)
        bar.grid(row=3, column=0, columnspan=2, pady=(8, 0))
        ttk.Button(bar, text="OK", command=ok).pack(side="left", padx=4)
        ttk.Button(bar, text="Cancel", command=d.destroy).pack(side="left", padx=4)
        d.grab_set()

    def edit_sel(self):
        if self.sel is not None:
            self.part_dialog(self.parts[self.sel])

    def remove_sel(self):
        if self.sel is not None and self.sel < len(self.parts):
            del self.parts[self.sel]
            self.sel = None
            self.rebuild()

    def on_tree_sel(self, _e=None):
        s = self.tree.selection()
        self.sel = int(s[0]) if s else None
        self.draw()

    def copy_wiring(self):
        self.clipboard_clear()
        self.clipboard_append(wiring_text(self.board_key, self.parts))
        self.info.config(text="✔ Wiring list copied to the clipboard.")

    # ------------------------------------------------------------------ view ----
    def world(self, x, y):
        return (x - self.ox) / self.sc, (self.oy - y) / self.sc

    def fit_view(self):
        self.fit_pending = True
        self.draw()

    def fit(self, w, h):
        L, W = BOARDS[self.board_key]["size"]
        xs, zs = [-L / 2 - 4, L / 2 + 4], [-W / 2 - 12, W / 2 + 12]
        for p in self.parts:
            if p.get("pos"):
                pw, pd = part_footprint(p)
                xs += [p["pos"][0] - pw / 2, p["pos"][0] + pw / 2]
                zs += [p["pos"][1] - pd / 2, p["pos"][1] + pd / 2]
        self.sc = max(1.5, min(w * 0.94 / (max(xs) - min(xs)), h * 0.92 / (max(zs) - min(zs))))
        self.ox = w / 2 - (max(xs) + min(xs)) / 2 * self.sc
        self.oy = h / 2 + (max(zs) + min(zs)) / 2 * self.sc

    def on_zoom(self, e, d):
        wx, wz = self.world(e.x, e.y)
        self.sc = max(1.5, min(70.0, self.sc * (1.15 if d > 0 else 1 / 1.15)))
        self.ox, self.oy = e.x - wx * self.sc, e.y + wz * self.sc
        self.draw()

    def pin_at(self, x, y):
        best, bd = None, 10 * 10
        for sx, sy, ref in self.pin_hits:
            d = (sx - x) ** 2 + (sy - y) ** 2
            if d < bd:
                best, bd = ref, d
        return best

    def part_at(self, x, y):
        for x0, y0, x1, y1, idx in reversed(self.part_rects):
            if x0 <= x <= x1 and y0 <= y <= y1:
                return idx
        return None

    def on_press(self, e):
        self.cv.focus_set()
        self._last = (e.x, e.y)
        pin = self.pin_at(e.x, e.y)
        idx = self.part_at(e.x, e.y)
        if pin is not None and pin[4] is not None and idx is None:
            self.mode, self.rubber = "wire", (pin, e.x, e.y)
        elif idx is not None:
            self.mode, self.sel = "move", idx
            wx, wz = self.world(e.x, e.y)
            px, pz = self.parts[idx]["pos"]
            self.grab = (px - wx, pz - wz)
            self.tree.selection_set(str(idx))
        else:
            self.mode = "pan"
            if self.sel is not None:
                self.sel = None
                self.tree.selection_remove(*self.tree.selection())
        self.draw()

    def on_drag(self, e):
        if self.mode == "move" and self.sel is not None:
            wx, wz = self.world(e.x, e.y)
            self.parts[self.sel]["pos"] = [round(wx + self.grab[0], 1), round(wz + self.grab[1], 1)]
        elif self.mode == "wire":
            self.rubber = (self.rubber[0], e.x, e.y)
        elif self.mode == "pan":
            self.ox += e.x - self._last[0]
            self.oy += e.y - self._last[1]
        self._last = (e.x, e.y)
        self.draw()

    def on_release(self, e):
        mode, self.mode = self.mode, None
        if mode == "wire" and self.rubber:
            pin, idx = self.rubber[0], self.part_at(e.x, e.y)
            self.rubber = None
            if idx is not None:
                self.connect(pin[4], idx, e)
            else:
                self.draw()
        elif mode == "move":
            self.rebuild()

    def connect(self, gpio, idx, e=None):
        p = self.parts[idx]
        roles = PART_TYPES[p["type"]]["roles"]

        def put(r):
            p["pins"][r] = gpio
            self.sel = idx
            self.info.config(text="Connected GPIO%d → %s / %s" % (gpio, p["name"], r))
            self.rebuild()
        if len(roles) == 1:
            return put(roles[0][0])
        m = tk.Menu(self, tearoff=0)
        for r, _ in roles:
            m.add_command(label="GPIO%d → %s" % (gpio, r), command=lambda r=r: put(r))
        m.tk_popup(e.x_root, e.y_root) if e is not None else None

    def on_right(self, e):
        idx = self.part_at(e.x, e.y)
        if idx is None:
            return
        self.sel = idx
        self.tree.selection_set(str(idx))
        p = self.parts[idx]
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Edit…", command=self.edit_sel)
        m.add_command(label="Remove", command=self.remove_sel)
        m.add_separator()
        for r, _ in PART_TYPES[p["type"]]["roles"]:
            if p["pins"].get(r) is not None:
                m.add_command(label="Disconnect %s (GPIO%d)" % (r, p["pins"][r]), command=lambda r=r: (p["pins"].pop(r, None), self.rebuild()))
        m.tk_popup(e.x_root, e.y_root)

    def on_double(self, e):
        idx = self.part_at(e.x, e.y)
        if idx is not None:
            self.sel = idx
            self.edit_sel()
        else:
            self.fit_view()

    def on_hover(self, e):
        pin = self.pin_at(e.x, e.y)
        if pin is not None:
            rname, i, nm, kind, g = pin
            txt = "%s pin %d: %s" % (rname, i + 1, nm if g is None else "GPIO%d" % g)
            if g is not None:
                note = BOARDS[self.board_key]["notes"].get(g)
                if note:
                    txt += "\n" + note[1]
                users = ["%s (%s)" % (p["name"], r) for p in self.parts for r, v in p["pins"].items() if v == g]
                if users:
                    txt += "\nUsed by: " + ", ".join(users)
            self.info.config(text=txt)
            return
        idx = self.part_at(e.x, e.y)
        if idx is not None:
            p = self.parts[idx]
            self.info.config(text="%s  (%s)\n%s" % (p["name"], PART_TYPES[p["type"]]["label"], " ".join("%s=GPIO%s" % kv for kv in p["pins"].items())))

    # ------------------------------------------------------------------ drawing ----
    def draw(self):
        c = self.cv
        w, h = c.winfo_width(), c.winfo_height()
        if w < 60 or h < 60:
            return
        if self.fit_pending:
            self.fit(w, h)
            self.fit_pending = False
        dark = self.app.theme == "dark"
        c.configure(bg="#14171c" if dark else "#e9edf2")
        c.delete("all")
        sc = self.sc
        X = lambda x: self.ox + x * sc
        Z = lambda z: self.oy - z * sc
        b = BOARDS[self.board_key]
        L, W = b["size"]
        txt = "#cfd8dc" if dark else "#37474f"
        c.create_rectangle(X(-L / 2), Z(W / 2), X(L / 2), Z(-W / 2), fill="#0b6b3a", outline="#064d29", width=2)
        ml, mw = b["module"]
        cx = L / 2 - ml / 2 - 6.5
        c.create_rectangle(X(cx - (ml - 6) / 2), Z(mw / 2), X(cx + (ml - 6) / 2), Z(-mw / 2), fill="#9aa0a6", outline="#6b7075")
        c.create_rectangle(X(L / 2 - 6.5), Z(mw / 2), X(L / 2 - 0.5), Z(-mw / 2), fill="#1b5e20", outline="#14471a")
        for k in range(b["usb"]):
            z = 0 if b["usb"] == 1 else (-6.5 if k == 0 else 6.5)
            c.create_rectangle(X(-L / 2 - 0.5), Z(z + 4.25), X(-L / 2 + 8), Z(z - 4.25), fill="#b0bec5", outline="#78909c")
        for zz in (W / 2 - 5, W / 2 - 13) if b["usb"] == 2 else (W / 2 - 9, W / 2 - 17):
            c.create_rectangle(X(-L / 2 + 12), Z(zz + 2), X(-L / 2 + 16), Z(zz - 2), fill="#212121", outline="")
        for r, (rname, row) in enumerate(b["rows"]):
            n, z = len(row), (b["gap"] / 2) * (1 if r == 0 else -1)
            hx = 4 if b["exact"] else 0
            c.create_rectangle(X(hx - n * 1.27), Z(z + 1.27), X(hx + n * 1.27), Z(z - 1.27), fill="#212121", outline="")
        states = pin_states(self.board_key, self.parts)
        self.pin_hits = []
        fs = max(6, min(11, int(sc * 1.5)))
        half = max(2, 0.85 * sc)
        for rname, i, nm, kind, g, pos in pin_positions(self.board_key):
            x, z = pos[0], pos[2]
            col = {"3v3": "#ff7043", "5v": "#ffa726", "gnd": "#9e9e9e", "rst": "#b0bec5"}.get(kind, "#d4af37")
            st = states.get(g) if g is not None else None
            note = b["notes"].get(g, ("",))[0] if g is not None else ""
            if st == "used":
                col = "#00e676"
            elif st == "bad":
                col = "#ff1744"
            elif note == "bad":
                col = "#8d3b3b"
            elif note == "warn":
                col = "#ff9100"
            c.create_rectangle(X(x) - half, Z(z) - half, X(x) + half, Z(z) + half, fill=col, outline="#111")
            sgn = 1 if z > 0 else -1
            ly = Z(z + sgn * (4.2 + (i % 2) * 3.4))
            c.create_text(X(x), ly, text=nm, fill=txt if st is None else "#00e676", font=("TkDefaultFont", fs))
            self.pin_hits.append((X(x), Z(z), (rname, i, nm, kind, g)))
        # wires (under the parts)
        wires = compute_wires(self.board_key, self.parts)
        outline = "#0b0d10" if dark else "#ffffff"
        for (s, e, color, idx, name) in wires:
            sx, sy, ex, ey = X(s[0]), Z(s[1]), X(e[0]), Z(e[1])
            dd = max(14.0, abs(ey - sy) * 0.45) * (1 if ey > sy else -1)
            pts = [sx, sy, sx, sy + dd, ex, ey - dd, ex, ey]
            c.create_line(pts, smooth=True, splinesteps=18, fill=outline, width=5, capstyle="round")
            c.create_line(pts, smooth=True, splinesteps=18, fill=color, width=3, capstyle="round")
        # parts
        self.part_rects = []
        for idx, p in enumerate(self.parts):
            if not p.get("pos"):
                continue
            t = PART_TYPES[p["type"]]
            pw, pd = part_footprint(p)
            px, pz = p["pos"]
            x0, y0, x1, y1 = X(px - pw / 2), Z(pz + pd / 2), X(px + pw / 2), Z(pz - pd / 2)
            self.part_rects.append((x0, y0, x1, y1, idx))
            c.create_rectangle(x0, y0, x1, y1, fill=t["color"], outline="#ffd54f" if idx == self.sel else "#111", width=3 if idx == self.sel else 1)
            if p["type"] == "led":
                c.create_oval(x0 + (x1 - x0) * 0.2, y0 + (y1 - y0) * 0.2, x1 - (x1 - x0) * 0.2, y1 - (y1 - y0) * 0.2, fill="#ff8a80", outline="")
            elif p["type"] == "oled":
                c.create_rectangle(x0 + sc * 2, y0 + sc * 2, x1 - sc * 2, y1 - sc * 2, fill="#000", outline="#455a64")
            tc = _text_on(t["color"]) if p["type"] != "oled" else "#ffffff"
            c.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=p["name"], fill=tc, font=("TkDefaultFont", max(8, min(13, int(sc * 1.7))), "bold"), width=max(40, x1 - x0))
            terms = part_terminals(p)
            n = len(terms)
            above = pz > 0
            for ti, (name, kind) in enumerate(terms):
                tx = X(px + (ti - (n - 1) / 2) * min(5.0, pw / (n + 1)))
                ty = y1 if above else y0
                c.create_oval(tx - 3, ty - 3, tx + 3, ty + 3, fill="#fafafa", outline="#000")
                if sc >= 4:
                    c.create_text(tx, ty + (-9 if above else 9), text=name.replace("ESP_", ""), fill=txt, font=("TkDefaultFont", 7))
        if self.mode == "wire" and self.rubber:
            pin, mx, my = self.rubber
            c.create_line(pin and [p[0] for p in self.pin_hits if p[2] == pin][0], [p[1] for p in self.pin_hits if p[2] == pin][0], mx, my,
                          fill="#ffea00", width=3, dash=(6, 4))
        c.create_text(10, h - 10, anchor="sw", fill=txt, font=("TkDefaultFont", 9),
                      text="◀ USB end        antenna end ▶      " + b["name"])


# [AK-WM] espgateway - Error Doctor by Advik Kenjale
