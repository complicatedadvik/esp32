"""The build is reproducible and the firmware can never silently disappear again."""
import base64, hashlib, os, subprocess, sys, unittest, zlib
from helpers import ROOT, eg


class BuildIntegrity(unittest.TestCase):
    def test_committed_file_matches_a_fresh_build(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_single_file_is_big_enough_to_hold_the_firmware(self):
        self.assertGreater(os.path.getsize(os.path.join(ROOT, "espgateway.py")), 1_500_000)

    def test_firmware_checksum(self):
        m = eg()
        raw = zlib.decompress(base64.b64decode(m.FW_B64))
        self.assertEqual(hashlib.sha256(raw).hexdigest(), m.FW_SHA256)
        self.assertTrue(raw[:1] == b"\xe9", "ESP image magic byte 0xE9 expected")  # an ESP flash image starts with 0xE9

    def test_firmware_file_in_source_tree_matches(self):
        with open(os.path.join(ROOT, "src", "firmware", "esp32s3_micropython.sha256")) as fh:
            want = fh.read().strip()
        self.assertEqual(want, eg().FW_SHA256)

    def test_credit_and_notice(self):
        m = eg()
        self.assertTrue(m.credit_ok())
        with open(os.path.join(ROOT, "espgateway.py"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("By Advik Kenjale", text)
        self.assertGreaterEqual(text.count("[AK-WM]"), 5)

    def test_selftest_passes(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "espgateway.py"), "--selftest"], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
