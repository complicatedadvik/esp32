def _wm_guard():
    """Soft integrity check: warns (never blocks) when the credit/notice text was altered."""
    if not credit_ok():
        IDE_LOG.warn("Credit/notice altered - this is not the original copy by Advik Kenjale.")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    _wm_guard()
    enable_dpi_awareness()
    App().mainloop()
