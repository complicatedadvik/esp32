"""Performance budgets and screenshot capture / golden comparison."""
import os, random, statistics, time, unittest
from helpers import ROOT, eg, needs_display, pump, grab, image_diff

SHOTS = os.path.join(ROOT, "tests", "_shots")
BUDGET_STARTUP_MS = 1500          # regression budget (Xvfb, software rendering)
TARGET_REDRAW_MS = 16 * float(os.environ.get("EG_PERF_SCALE", "1"))   # spec: full redraw < 16 ms for 50 parts / 150 wires


def golden_dir():
    """Goldens are per Tk major.minor: Tk 9 (Python 3.14 builds) renders fonts differently from Tk 8.6."""
    import tkinter
    return os.path.join(ROOT, "tests", "golden", "tk%s" % tkinter.TkVersion)


def circuit_with(app, parts=50):
    m = eg()
    cv = m.CircuitView(app)
    cv.geometry("1200x760+0+0")
    pump(cv, 200)
    gp = m.board_gpios(cv.board_key)
    rnd = random.Random(7)
    cv.parts = []
    for i in range(parts):
        t = rnd.choice(["pot", "servo", "dht"])   # 3 terminals each: 50 parts = 150 wires
        role = m.PART_TYPES[t]["roles"][0][0]
        cv.parts.append(dict(type=t, name="P%d" % i, pins={role: gp[i % len(gp)]}))
    m.layout_parts(cv.board_key, cv.parts, force=True)
    return cv


@needs_display
class Perf(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = time.perf_counter()
        cls.app = eg().App()
        cls.app.update()
        cls.startup_ms = (time.perf_counter() - t) * 1000
        cls.app.geometry("1100x700+0+0")
        pump(cls.app, 200)

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()

    def redraw_ms(self):
        cv = circuit_with(self.app, 50)
        n_wires = len(eg().compute_wires(cv.board_key, cv.parts))
        self.assertGreaterEqual(n_wires, 150)
        ts = []
        for _ in range(15):
            t = time.perf_counter()
            cv.draw()
            cv.update_idletasks()
            ts.append((time.perf_counter() - t) * 1000)
        cv.destroy()
        return statistics.median(ts), n_wires

    def test_startup_budget(self):
        self.assertLess(self.startup_ms, BUDGET_STARTUP_MS, "startup %.0f ms" % self.startup_ms)

    def test_circuit_redraw_under_16ms(self):
        med, n = self.redraw_ms()
        print("\n  circuit redraw: median %.1f ms, 50 parts, %d wires (budget %.0f)" % (med, n, TARGET_REDRAW_MS))
        self.assertLess(med, TARGET_REDRAW_MS)

    def test_console_flood_does_not_freeze_ui(self):
        """10k log lines queued at once: the pump must stay responsive (time-budgeted drain)."""
        app = self.app
        for i in range(10000):
            app.q.put(("log", "line %d of boot loop output\n" % i))
        t = time.perf_counter()
        worst = 0.0
        while not app.q.empty() and time.perf_counter() - t < 20:
            s = time.perf_counter()
            app.update()
            worst = max(worst, (time.perf_counter() - s) * 1000)
        print("\n  worst single UI tick during flood: %.0f ms" % worst)
        self.assertLess(worst, 250)


@needs_display
class Shots(unittest.TestCase):
    """Capture screenshots (kept in tests/_shots) and compare to goldens. UPDATE_GOLDEN=1 rewrites goldens."""
    @classmethod
    def setUpClass(cls):
        os.makedirs(SHOTS, exist_ok=True)
        cls.gold = golden_dir()
        os.makedirs(cls.gold, exist_ok=True)
        cls.app = eg().App()
        cls.app.geometry("1100x700+0+0")
        pump(cls.app, 300)

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()

    def check(self, name, widget, tol=0.01):
        if os.environ.get("EG_SKIP_GOLDEN"):
            self.skipTest("EG_SKIP_GOLDEN set")
        pump(self.app, 150)
        widget.lift()
        pump(widget, 150)
        img = grab(widget, os.path.join(SHOTS, name + ".png"))
        if img is None:
            self.skipTest("Pillow not installed")
        gold = os.path.join(self.gold, name + ".png")
        if os.environ.get("UPDATE_GOLDEN") or not os.path.exists(gold):
            img.save(gold)
            return
        from PIL import Image
        d = image_diff(img, Image.open(gold))
        self.assertLess(d, tol, "%s differs from golden in %.2f%% of pixels" % (name, d * 100))

    def test_main_window(self):
        for t in self.app.tabs():
            t.text.configure(insertofftime=0, insertontime=1000)
        pump(self.app, 100)
        self.check("main_window", self.app)

    def test_circuit_window_empty(self):
        cv = eg().CircuitView(self.app)
        cv.geometry("1200x760+0+0")
        pump(cv, 300)
        self.check("circuit_empty", cv)
        cv.destroy()
        pump(self.app, 100)


if __name__ == "__main__":
    unittest.main()
