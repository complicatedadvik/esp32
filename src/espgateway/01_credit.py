# ---------------------------------------------------------------- credit / watermark ----
__author__ = "Advik Kenjale"                                   # [AK-WM]
__copyright__ = "Copyright (c) 2026 Advik Kenjale. All rights reserved."   # [AK-WM]
__version__ = "3.3.1"
APP_NAME = "espgateway"
CREDIT = "By Advik Kenjale"                                     # [AK-WM]
NOTICE = "(c) 2026 Advik Kenjale. Free for non-commercial use, sharing and modification with credit. Commercial use needs written permission."  # [AK-WM]
# SHA-256 of "<author>|<CREDIT>|<NOTICE>" - verified at start-up (see credit_ok). [AK-WM]
_WM_SHA = "bb760c9a6c69ba442558e1f194aad2d5cd49e713c63886e2f5fc7b4f4a94da93"


def credit_ok():
    """True when the author/credit/notice strings are intact (soft tamper check, never blocks the app)."""
    blob = "|".join((__author__, CREDIT, NOTICE)).encode("utf-8")
    return hashlib.sha256(blob).hexdigest() == _WM_SHA


NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
IS_WIN, IS_MAC = os.name == "nt", sys.platform == "darwin"
HOME = os.path.expanduser("~")
CFG_PATH = os.path.join(HOME, ".esp32_fast.json")
APP_DIR = os.path.join(HOME, ".esp32_fast")
BACKUP_DIR = os.path.join(APP_DIR, "backup")


