"""The app icon (2026-12-11): every size Windows asks for, drawn per size, and the app never needs Pillow for it."""
import re
import struct
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ICO = ROOT / "arrabha_library" / "web" / "app.ico"
SIZES = {16, 20, 24, 32, 40, 48, 64, 128, 256}


def entries(data: bytes):
    reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    assert (reserved, kind) == (0, 1), "not an .ico"
    out = []
    for i in range(count):
        w, h, _, _, _, _, size, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        out.append((w or 256, h or 256, data[offset:offset + size]))
    return out


class Icon(unittest.TestCase):
    def test_all_sizes_square_with_image_data(self):
        es = entries(ICO.read_bytes())
        self.assertEqual({w for w, _, _ in es}, SIZES)
        for w, h, blob in es:
            self.assertEqual(w, h)
            self.assertTrue(blob.startswith(b"\x89PNG") or len(blob) > 40, w)

    def test_small_sizes_are_their_own_drawings(self):
        blobs = {w: blob for w, _, blob in entries(ICO.read_bytes())}
        self.assertEqual(len({blobs[s] for s in (16, 20, 24)}), 3)

    def test_generator_is_a_dev_tool_the_app_does_not_import_pillow(self):
        self.assertTrue((ROOT / "tools" / "make_icon.py").exists())
        for py in (ROOT / "arrabha_library").rglob("*.py"):
            src = py.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"^\s*(from|import)\s+PIL\b", src, re.M), py.name)


if __name__ == "__main__":
    unittest.main()
