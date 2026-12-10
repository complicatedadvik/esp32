#!/usr/bin/env python3
"""One command for everything: build check, pyflakes, tests (under xvfb-run when no display). [AK-WM] espgateway - Advik Kenjale"""
import os, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(cmd, **kw):
    print("$", " ".join(cmd))
    return subprocess.call(cmd, cwd=ROOT, **kw)


def main():
    bad = 0
    bad |= run([sys.executable, "tools/build.py", "--check"]) != 0
    try:
        import importlib.util
        if importlib.util.find_spec("pyflakes") is None:
            raise ImportError
        bad |= run([sys.executable, "-m", "pyflakes", "espgateway.py", "tools", "tests"]) != 0
    except ImportError:
        print("pyflakes not installed - skipped (pip install pyflakes)")
    test = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
    if not os.environ.get("DISPLAY") and sys.platform.startswith("linux") and shutil.which("xvfb-run"):
        test = ["xvfb-run", "-a", "-s", "-screen 0 1400x900x24"] + test
    bad |= run(test) != 0
    print("\nALL GREEN" if not bad else "\nFAILURES")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
