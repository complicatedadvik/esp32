"""Simulated serial ports, including a board that boot-loops forever."""
import threading, time, unittest
from helpers import eg, FakeSerial


class SerialSim(unittest.TestCase):
    def board(self, mode):
        m = eg()
        b = m.Board()
        fake = FakeSerial(mode)
        orig = m.ser_mod
        class _Mod:
            Serial = staticmethod(lambda: fake)
        m.ser_mod = lambda: _Mod
        self.addCleanup(setattr, m, "ser_mod", orig)
        b.open("FAKE0")
        return b, fake

    def test_raw_repl_handshake_works(self):
        b, _ = self.board("repl")
        b.enter_raw(1)

    def test_silent_board_gives_clear_error_with_deadline(self):
        b, _ = self.board("silent")
        t = time.time()
        with self.assertRaises(RuntimeError) as cm:
            b.enter_raw(1)
        self.assertIn("MicroPython", str(cm.exception))
        self.assertLess(time.time() - t, 4.0)

    def test_boot_looping_board_cannot_stall_us(self):
        """Output never stops, so idle timeouts never fire: only the absolute deadline saves us."""
        b, _ = self.board("bootloop")
        t = time.time()
        with self.assertRaises(RuntimeError):
            b.enter_raw(1)
        self.assertLess(time.time() - t, 4.0)

    def test_read_until_has_absolute_deadline_on_endless_output(self):
        b, _ = self.board("bootloop")
        t = time.time()
        with self.assertRaises(TimeoutError):
            b.read_until(b"never-appears", timeout=0.3, hard=1.0)
        self.assertLess(time.time() - t, 2.5)

    def test_close_never_blocks_when_a_worker_holds_the_lock(self):
        b, fake = self.board("bootloop")
        started = threading.Event()

        def worker():
            with b.lock:
                started.set()
                time.sleep(1.5)
        th = threading.Thread(target=worker, daemon=True)
        th.start()
        started.wait(2)
        t = time.time()
        b.close()
        self.assertLess(time.time() - t, 0.8)
        self.assertFalse(b.connected)

    def test_garbage_bytes_do_not_crash_decoding(self):
        m = eg()
        col = m.ProblemCollector("run")
        for line in ["\ufffd\ufffd\x00\x01 rst:0x3", "Guru Meditation Error: Core 1 panic'ed (LoadProhibited)"]:
            list(col.feed(line))


if __name__ == "__main__":
    unittest.main()
