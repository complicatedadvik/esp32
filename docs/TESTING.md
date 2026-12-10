# Testing

```bash
python tools/check.py                         # everything
xvfb-run -a python -m unittest discover -s tests -v   # Linux, tests only
UPDATE_GOLDEN=1 xvfb-run -a python -m unittest discover -s tests   # re-record screenshots after an intended UI change
EG_PERF_SCALE=2 python tools/check.py         # relax the 16 ms budget on a slow machine
```
Standard library `unittest`; Pillow is optional (screenshot tests skip without it). No network. The app's config goes to a temporary HOME.

| File | What it proves |
|---|---|
| `test_build_integrity.py` | fresh build equals committed file; firmware hash; blob present; credit markers; `--selftest` exits 0 |
| `test_editor_keys.py` | real key events: Ctrl+A selects all, paste replaces selection, one undo after paste/move/replace-all, Ctrl+Y and Ctrl+Shift+Z redo, auto-indent, typing |
| `test_serial_sim.py` | simulated ports: raw-REPL handshake, silent board, **boot-looping board** (absolute deadline), `close()` never blocks, garbage bytes |
| `test_perf_and_shots.py` | start-up budget, circuit redraw < 16 ms (50 parts / 150 wires), console flood keeps ticks short, screenshots saved to `tests/_shots`, golden comparison |

Goldens live in `tests/golden/tk<version>/` because Tk 8.6 and Tk 9.0 draw fonts differently. They are tied to the Linux/Xvfb font set; on other machines re-record or set `EG_SKIP_GOLDEN=1`.

## Limitations (honest)
Headless Tk on Linux only; the serial simulator covers the handshake and failure modes, not full raw-paste uploads; Windows and macOS are configured in CI but have not been run by me; perf numbers are from a software-rendered Xvfb on a cloud VM, not a laptop.
