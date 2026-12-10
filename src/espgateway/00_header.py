#!/usr/bin/env python3
# ══════════════════════════════════════════════════════════════════════════════
#  espgateway  —  single-file desktop IDE for ESP32 / S2 / S3 / C3 / C6 / H2 / C2 / ESP8266
#  Copyright (c) 2026 Advik Kenjale.  Author & owner: Advik Kenjale.
#
#  YOU MAY, for NON-COMMERCIAL purposes and free of charge: use, copy, share and modify
#           this program, as long as the credit to Advik Kenjale stays intact and
#           modified copies are clearly marked as modified.
#  YOU MAY NOT, without written permission: use it commercially or sell it, remove the
#           credit, or present it or anything based on it as your own original work.
#  See LICENSE for the full terms.
# ══════════════════════════════════════════════════════════════════════════════
"""
espgateway  —  by Advik Kenjale   (c) 2026 Advik Kenjale. Non-commercial use only. [AK-WM]

  pip install pyserial esptool        (PlatformIO is installed from inside the app)
  python espgateway.py

* Editor tabs: syntax colors (incremental), line numbers, find/replace, find in files, auto-indent
* MicroPython: run code on the board in RAM (raw-paste REPL), file manager, delta-sync, deploy main.py
* PlatformIO C++ projects: build / upload / monitor, smart skip-build, fast multi-baud flashing
* Error Doctor + Problems panel, mini-game while you wait, Fix-my-board wizard, examples, libraries
* Works on Windows / Linux / macOS and on ESP32, S2, S3, C3, C6, H2, C2 and ESP8266 boards
"""
import time as _time
_T0 = _time.perf_counter()
import bisect, collections, contextlib, hashlib, importlib.util, json, math, os, queue, re, shutil
import struct, subprocess, sys, threading, time, traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, font as tkfont

