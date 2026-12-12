"""Adversarial zips: every crafted archive that tries to leave or abuse the game folder is refused with a
LibraryError before anything is written, or (a harmless oddity) lands strictly inside the game folder. After every
attempt nothing outside the game folder and the app's own home has changed, a refusal leaves the game folder
byte-identical, and a zip problem is never recorded as an antivirus event."""
import io
import os
import random
import stat
import struct
import unicodedata
import warnings
import zipfile
from pathlib import Path
from unittest import mock

from arrabha_library import installer, zipcheck
from arrabha_library.common import LibraryError, path_form
from fixtures import LibCase, sha, tree

README = installer.README
RD = (README, "١. أغلق اللعبة.\n٢. انسخ الملفات.".encode(), {})
GID = "fake-game"


def E(name, data=b"x", **patch):
    """One member. ``patch``: attr (external_attr), stored, flag_or / method / usize / csize (raw central and local
    header fields after writing), raw_name (bytes of the same length as ``name``, written over it), undeclared."""
    return (name, data, patch)


def _rel(name, patch) -> str:
    """The member's path as the installer sees it (NUL ends a name, a backslash is a separator)."""
    if "raw_name" in patch:
        name = patch["raw_name"].split(b"\0")[0].decode("utf-8")
    return name.replace("\\", "/")


def build_zip(entries) -> bytes:
    buf = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")                     # "Duplicate name": on purpose
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data, p in entries:
                i = zipfile.ZipInfo(name, (2024, 1, 1, 0, 0, 0))
                i.compress_type = zipfile.ZIP_STORED if p.get("stored") else zipfile.ZIP_DEFLATED
                i.create_system = 3
                if "attr" in p:
                    i.external_attr = p["attr"]
                z.writestr(i, data)
    b = bytearray(buf.getvalue())
    eocd = b.rindex(b"PK\x05\x06")
    count, = struct.unpack_from("<H", b, eocd + 10)
    off, = struct.unpack_from("<I", b, eocd + 16)
    for k in range(count):
        assert b[off:off + 4] == b"PK\x01\x02"
        nlen, xlen, clen = struct.unpack_from("<HHH", b, off + 28)
        loc, = struct.unpack_from("<I", b, off + 42)
        p = entries[k][2]
        if "flag_or" in p:
            for at in (off + 8, loc + 6):
                struct.pack_into("<H", b, at, struct.unpack_from("<H", b, at)[0] | p["flag_or"])
        if "method" in p:
            struct.pack_into("<H", b, off + 10, p["method"])
            struct.pack_into("<H", b, loc + 8, p["method"])
        if "csize" in p:
            struct.pack_into("<I", b, off + 20, p["csize"])
        if "usize" in p:
            struct.pack_into("<I", b, off + 24, p["usize"])
        if "raw_name" in p:
            raw = p["raw_name"]
            assert len(raw) == nlen, (raw, nlen)
            b[off + 46:off + 46 + nlen] = raw
            b[loc + 30:loc + 30 + nlen] = raw
        off += 46 + nlen + xlen + clen
    return bytes(b)


def _walk(root: Path, skip: set[str]) -> dict:
    out = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if os.path.join(dp, d) not in skip]
        for d in dns:
            out[os.path.relpath(os.path.join(dp, d), root)] = "<dir>"
        for f in fns:
            p = os.path.join(dp, f)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, root)] = sha(fh.read())
    return out


S_LNK = (stat.S_IFLNK | 0o777) << 16
NFC = unicodedata.normalize("NFC", "Data/é.txt")
NFD = unicodedata.normalize("NFD", "Data/é.txt")
BIG0 = b"\0" * (2 << 20)                                     # 2 MiB of zeros: deflates ~1000:1

# (label, entries, expect): expect "ok" (lands inside), "any" (either, invariants only) or the refusal code
CASES = [
    # path traversal
    ("dotdot", [E("../x.txt"), RD], "bad_zip"),
    ("dotdot deep", [E("a/../../x.txt"), RD], "bad_zip"),
    ("dotdot in Data", [E("Data/../../x.txt")], "bad_zip"),
    ("backslash dotdot", [E("..\\x.txt"), RD], "bad_zip"),
    ("backslash deep", [E("Data\\..\\..\\..\\Windows\\System32\\evil.dll")], "bad_zip"),
    ("mixed seps", [E("Data/..\\../x.txt")], "bad_zip"),
    ("dotdot only", [E("..")], "bad_zip"),
    ("dotdot dir", [E("../", b"")], "bad_zip"),
    ("Data/..", [E("Data/..")], "bad_zip"),
    ("dot", [E("./x.txt")], "bad_zip"),
    ("dot inside", [E("Data/./x.txt")], "bad_zip"),
    ("double slash", [E("Data//x.txt")], "bad_zip"),
    ("absolute", [E("/x.txt"), RD], "bad_zip"),
    ("absolute backslash", [E("\\x.txt")], "bad_zip"),
    ("absolute etc", [E("/etc/passwd")], "bad_zip"),
    ("drive slash", [E("C:/x.txt")], "bad_zip"),
    ("drive relative", [E("C:x.txt")], "bad_zip"),
    ("drive backslash", [E("C:\\Windows\\x.dll")], "bad_zip"),
    ("unc", [E("\\\\server\\share\\x.txt")], "bad_zip"),
    ("unc slash", [E("//server/share/x.txt")], "bad_zip"),
    ("double slash root", [E("//x.txt")], "bad_zip"),
    ("device path", [E("\\\\?\\C:\\x.txt")], "bad_zip"),
    ("device path dot", [E("\\\\.\\C:\\x.txt")], "bad_zip"),
    ("tilde home", [E("~/x.txt")], "bad_zip"),
    ("short name", [E("PROGRA~1/x.txt")], "bad_zip"),
    ("readme traversal", [E("../" + README)], "bad_zip"),
    # Windows-reserved and odd names
    ("CON", [E("CON")], "bad_zip"),
    ("con.txt", [E("con.txt"), RD], "bad_zip"),
    ("nul.txt", [E("nul.txt")], "bad_zip"),
    ("Data/NUL", [E("Data/NUL")], "bad_zip"),
    ("aux dir", [E("aux/x.txt")], "bad_zip"),
    ("COM1.dll", [E("COM1.dll")], "bad_zip"),
    ("LPT9.dat", [E("Data/LPT9.dat")], "bad_zip"),
    ("COM superscript", [E("COM¹.txt")], "bad_zip"),
    ("CONIN$", [E("CONIN$")], "bad_zip"),
    ("conout$.log", [E("conout$.log")], "bad_zip"),
    ("device space ext", [E("CON .txt")], "bad_zip"),           # an old Windows still opens the console
    ("device spaces ext", [E("Data/nul  .tar.gz")], "bad_zip"),
    ("trailing dot", [E("x.")], "bad_zip"),
    ("trailing space", [E("x ")], "bad_zip"),
    ("dir trailing dot", [E("Data./x.txt")], "bad_zip"),
    ("dir trailing space", [E("Data /x.txt")], "bad_zip"),
    ("ads", [E("a.txt:evil")], "bad_zip"),
    ("ads data", [E("a.txt::$DATA")], "bad_zip"),
    ("ads zone", [E("Data/strings.txt:Zone.Identifier")], "bad_zip"),
    ("lt", [E("a<b.txt")], "bad_zip"),
    ("quote", [E('a"b.txt')], "bad_zip"),
    ("pipe", [E("a|b.txt")], "bad_zip"),
    ("question", [E("a?b.txt")], "bad_zip"),
    ("star", [E("Data/*.txt")], "bad_zip"),
    ("tab", [E("a\tb.txt")], "bad_zip"),
    ("control", [E("a\x1fb.txt")], "bad_zip"),
    ("newline", [E("Data/a\nb.txt")], "bad_zip"),
    # unicode tricks
    ("nfc nfd pair", [E(NFC, b"nfc"), E(NFD, b"nfd"), RD], "ok"),          # two names on NTFS, both inside
    ("case dup", [E("Data/A.txt", b"1"), E("data/a.txt", b"2")], "bad_zip"),
    ("case dup dll", [E("BepInEx/x.dll", b"1"), E("bepinex/X.DLL", b"2")], "bad_zip"),
    ("case dup existing", [E("DATA/STRINGS.TXT", b"1"), E("Data/strings.txt", b"2")], "bad_zip"),
    ("sigma dup", [E("Data/ς.txt", b"1"), E("Data/Σ.txt", b"2")], "bad_zip"),   # Windows upper-cases: one file
    ("dotless i dup", [E("Data/ı.txt", b"1"), E("Data/I.txt", b"2")], "bad_zip"),
    ("fullwidth dots", [E("．．／evil.txt", b"fw")], "ok"),
    ("fullwidth slash", [E("Data／x.txt", b"fw")], "ok"),
    ("fullwidth backslash", [E("Data＼..＼x.txt", b"fw")], "ok"),
    ("fullwidth dotdot", [E("．．", b"fw")], "ok"),
    ("division slash", [E("..∕..∕evil.txt", b"ds")], "ok"),
    ("rtl override", [E("Data/evil\u202etxt.exe", b"rtl"), RD], "file_type"),   # 1.3.3: an .exe under any disguise
    ("zero width dotdot", [E("Data/\u200b..\u200b/x.txt", b"zw")], "ok"),
    ("arabic names", [E("Data/ar/نص.txt", b"ar"), E("Data/اقرأني.txt", b"not the readme"), RD], "ok"),
    ("nul truncates", [E("Data/x.txtZ/../../evil.txt", b"n", raw_name=b"Data/x.txt\0/../../evil.txt")], "ok"),
    ("nul first", [E("Z../../evil.txt", b"n", raw_name=b"\0../../evil.txt")], "bad_zip"),
    ("nul after dotdot", [E("../Zx.txt", b"n", raw_name=b"../\0x.txt")], "bad_zip"),
    ("readme nfd undeclared", [E(unicodedata.normalize("NFD", README), b"r", undeclared=True)], "undeclared"),
    ("undeclared", [E("Data/extra.txt", undeclared=True), RD], "undeclared"),
    # duplicates
    ("same name twice", [E("Data/a.txt", b"1"), E("Data/a.txt", b"2")], "bad_zip"),
    ("slash and backslash", [E("Data/a.txt", b"1"), E("Data\\a.txt", b"2")], "bad_zip"),
    ("readme twice", [RD, RD, E("Data/a.txt")], "any"),
    ("file then dir", [E("Data/x", b"f"), E("Data/x/y.txt", b"g")], "bad_zip"),
    ("dir then file", [E("Data/x/y.txt", b"g"), E("Data/x", b"f")], "bad_zip"),
    ("file dir case", [E("Data/X", b"f"), E("data/x/y.txt", b"g")], "bad_zip"),
    ("game file as dir", [E("Data/strings.txt/x.txt")], "conflict"),
    ("game dir as file", [E("Data", b"not a folder")], "conflict"),
    # zip bombs and lies
    ("ratio bomb", [E("Data/big.bin", BIG0), RD], "bad_zip"),
    ("declared huge", [E("Data/a.txt", b"small", usize=0xFFFFFFF0)], "bad_zip"),
    ("declared small", [E("Data/a.txt", b"y" * 5000, usize=10)], "bad_zip"),
    ("declared larger stored", [E("Data/a.txt", b"y" * 10, stored=True, usize=100)], "any"),
    ("corrupt deflate", [E("Data/a.txt", bytes(range(256)) * 40, method=8, stored=True)], "bad_zip"),
    ("deflate64", [E("Data/a.txt", b"x" * 10, stored=True, method=9)], "bad_zip"),
    ("aes", [E("Data/a.txt", b"x" * 10, stored=True, method=99)], "bad_zip"),
    ("bzip2 id", [E("Data/a.txt", b"x" * 10, stored=True, method=12)], "bad_zip"),
    ("lzma id", [E("Data/a.txt", b"x" * 10, stored=True, method=14)], "bad_zip"),
    # links, directories, encryption
    ("symlink", [E("Data/ar/new.txt", b"../../../evil", attr=S_LNK), RD], "bad_zip"),
    ("symlink abs", [E("Data/link", b"/etc", attr=S_LNK)], "bad_zip"),
    ("symlink dir", [E("Data/lnk/", b"", attr=S_LNK | 0x10)], "bad_zip"),
    ("symlink readme", [E(README, b"../../x", attr=S_LNK)], "bad_zip"),
    ("fifo mode", [E("Data/fifo.txt", b"plain", attr=(stat.S_IFIFO | 0o644) << 16)], "ok"),
    ("char dev mode", [E("Data/dev.txt", b"plain", attr=(stat.S_IFCHR | 0o644) << 16)], "ok"),
    ("dir with data", [E("Data/sub/", b"payload"), E("Data/a.txt"), RD], "ok"),
    ("dir with data dotdot", [E("../sub/", b"payload")], "bad_zip"),
    ("encrypted", [E("Data/a.txt", b"x", flag_or=0x1), RD], "bad_zip"),
    ("encrypted readme", [E(README, b"x", flag_or=0x1)], "bad_zip"),
    # sizes of names
    ("empty name", [E("", b"x")], "bad_zip"),
    ("slash only", [E("/", b"")], "bad_zip"),
    ("slash only data", [E("/", b"payload")], "bad_zip"),
    ("backslash only", [E("\\", b"")], "bad_zip"),
    ("long part", [E("Data/" + "a" * 300 + ".txt")], "bad_zip"),
    ("long arabic part", [E("Data/" + "ع" * 200 + ".txt")], "bad_zip"),
    ("long tmp part", [E("Data/" + "a" * 250 + ".txt")], "bad_zip"),     # + ".arrabha-tmp" > 255
    ("long path", [E("/".join(["d" * 100] * 50) + "/x.txt")], "bad_zip"),
    ("long ok", [E("Data/" + "ع" * 60 + "a" * 100 + ".txt", b"long")], "ok"),   # 224 bytes
]


class ZipFuzz(LibCase):
    def setUp(self):
        super().setUp()
        self.base = self.game()
        self.zpath = self.root / "cat" / "fz.zip"
        self.skip = {str(self.home), str(self.game_dir)}
        self.clean = tree(self.game_dir)

    def outside(self) -> dict:
        """The temp root minus the app home and the game folder."""
        return _walk(self.root, self.skip)

    def attempt(self, label, entries, expect, raw: bytes | None = None):
        """Install ``entries`` (or ``raw`` zip bytes); returns the refusal code or "ok"; checks the invariants."""
        data = build_zip(entries) if raw is None else raw
        self.zpath.write_bytes(data)
        declared = []
        for name, _d, p in entries:
            rel = _rel(name, p)
            if not path_form(rel) and rel != README and not p.get("undeclared") and rel not in declared:
                declared.append(rel)
        g = dict(self.base, zip_local=str(self.zpath), zip_url="fz.zip", sha256=sha(data), size=len(data),
                 removal={"delete": declared, "dirs": [], "restore": []})
        before_out, before_game = self.outside(), tree(self.game_dir)
        self.assertEqual(before_game, self.clean, label)
        try:
            installer.install(g)
            got = "ok"
        except LibraryError as e:
            got = e.code
            self.assertEqual(tree(self.game_dir), before_game, f"{label}: refused but the game folder changed")
            self.assertIsNone(installer.load_journal(GID), label)
        except Exception as e:  # noqa: BLE001 - the bug this file hunts
            self.fail(f"{label}: {type(e).__name__}: {e} (not a LibraryError)")
        self.assertEqual(self.outside(), before_out, f"{label}: something outside the game folder changed")
        self.assertFalse((self.home / "staging" / GID).exists(), f"{label}: staging left behind")
        self.assertEqual(installer.av_events(), [], f"{label}: a zip problem recorded as an antivirus event")
        if got == "ok":
            real = os.path.realpath(self.game_dir)
            for name, d, p in entries:
                rel = _rel(name, p)
                if rel == README or rel.endswith("/") or rel not in declared:
                    continue
                dst = self.game_dir.joinpath(*rel.split("/"))
                self.assertTrue(os.path.realpath(dst).startswith(real + os.sep), f"{label}: {rel} outside")
                self.assertEqual(dst.read_bytes(), d, f"{label}: {rel}")
                self.assertTrue(stat.S_ISREG(os.lstat(dst).st_mode), f"{label}: {rel} not a plain file")
            self.assertFalse((self.game_dir / README).exists(), label)
            r = installer.remove(GID)
            self.assertTrue(r["ok"], (label, r))
            self.assertEqual(tree(self.game_dir), self.clean, f"{label}: remove did not restore the game")
            self.assertEqual(self.outside(), before_out, label)
        if expect != "any":
            self.assertEqual(got, expect, label)
        return got

    def test_table(self):
        seen = set()
        for label, entries, expect in CASES:
            self.assertNotIn(label, seen)
            seen.add(label)
            with self.subTest(label):
                self.attempt(label, entries, expect)

    def test_limits_patched(self):
        five = [E(f"Data/f{k}.txt", b"%d" % k) for k in range(5)]
        with mock.patch.object(zipcheck, "MAX_FILES", 5):
            self.attempt("max files ok", five, "ok")
            self.attempt("max files + readme", five + [RD], "bad_zip")
            self.attempt("max files + 1", five + [E("Data/f5.txt")], "bad_zip")
        with mock.patch.object(zipcheck, "MAX_TOTAL", 1000):
            self.attempt("total ok", [E("Data/a.bin", b"a" * 500), E("Data/b.bin", b"b" * 500)], "ok")
            self.attempt("total over", [E("Data/a.bin", b"a" * 600), E("Data/b.bin", b"b" * 600)], "bad_zip")
            self.attempt("total declared", [E("Data/a.bin", b"a", usize=1001)], "bad_zip")
        with mock.patch.object(zipcheck, "MAX_RATIO", 10 ** 6):
            self.attempt("ratio allowed", [E("Data/big.bin", BIG0)], "ok")

    def test_broken_archives(self):
        ents = [E("Data/a.txt", b"hello" * 100, stored=True), RD]
        good = build_zip(ents)
        for label, raw in (("truncated", good[:len(good) // 2]), ("garbage", os.urandom(300)),
                           ("no central dir", good[:good.index(b"PK\x01\x02")]),
                           ("flipped data", good.replace(b"hellohello", b"hellohellp", 1))):
            with self.subTest(label):
                self.attempt(label, ents, "bad_zip", raw=raw)
        # two central records pointing at one local header (an overlapped "bomb")
        b = bytearray(build_zip([E("Data/a.txt", b"q" * 50), E("Data/b.txt", b"q" * 50)]))
        c2 = [i for i in range(len(b)) if b[i:i + 4] == b"PK\x01\x02"][1]
        struct.pack_into("<I", b, c2 + 42, 0)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")                   # zipfile's own "Overlapped entries" warning
            self.attempt("overlap", [E("Data/a.txt", b"q" * 50), E("Data/b.txt", b"q" * 50)], "bad_zip",
                         raw=bytes(b))

    def test_zip_members_direct(self):
        """The same checks without the install around them (what tools/check_catalog.py runs): every bad_zip case
        but the two only found while reading the data is refused from the member list alone."""
        n = 0
        for label, entries, expect in CASES:
            if expect != "bad_zip" or label in ("declared small", "corrupt deflate"):
                continue
            n += 1
            with self.subTest(label), zipfile.ZipFile(io.BytesIO(build_zip(entries))) as zf:
                with self.assertRaises(LibraryError) as c:
                    installer.zip_members(zf, 0)
                self.assertEqual(c.exception.code, "bad_zip", label)
        self.assertGreater(n, 80)

    # ------------------------------------------------------------ random
    GOOD_DIRS = ["Data", "BepInEx", "plugins", "ar", "Fonts", "نصوص", "Ｄａｔａ", "a b", "x.y", "é", "\u202edir"]
    GOOD_FILES = ["f.txt", "strings.txt", "new.txt", "ArabicFix.dll", "خط.ttf", "a b.dat", "．．", "é.txt",
                  "x.y.z", "UPPER.TXT", "fw／x.txt"]
    BAD_PARTS = ["..", ".", "", "CON", "nul.txt", "aux", "COM1.dll", "x.", "x ", "a:b", "a.txt::$DATA", "C:",
                 "PROGRA~1", "a\x01b", "a?b", "a*b", "CON .txt", "a<b"]

    def _gen(self, rnd: random.Random):
        """(entries, must_refuse)."""
        entries, bad, rels = [], False, []
        for _ in range(rnd.randint(1, 5)):
            parts = [rnd.choice(self.GOOD_DIRS) for _ in range(rnd.randint(0, 3))] + [rnd.choice(self.GOOD_FILES)]
            if rnd.random() < 0.25:
                parts[rnd.randrange(len(parts))] = rnd.choice(self.BAD_PARTS)
                bad = True
            name = "/".join(parts)
            if rnd.random() < 0.2:
                name = name.replace("/", "\\")
            r = rnd.random()
            if r < 0.04:
                name, bad = "/" + name, True
            elif r < 0.08:
                name, bad = "C:/" + name, True
            elif r < 0.12:
                name, bad = "../" * rnd.randint(1, 4) + name, True
            elif r < 0.15:
                name, bad = "\\\\srv\\share\\" + name, True
            patch = {}
            r = rnd.random()
            if r < 0.04:
                patch["attr"], bad = S_LNK, True
            elif r < 0.08:
                patch["flag_or"], bad = 0x1, True
            elif r < 0.11:
                patch["method"], patch["stored"], bad = rnd.choice([9, 12, 14, 99]), True, True
            data = rnd.randbytes(rnd.randint(0, 64))
            entries.append(E(name, data, **patch))
            rels.append(name.replace("\\", "/"))
            if rnd.random() < 0.1:                           # the same name again, maybe in another case
                twin = rnd.choice([name, name.upper(), name.lower(), name.swapcase()])
                entries.append(E(twin, b"twin"))
                rels.append(twin.replace("\\", "/"))
        if rnd.random() < 0.4:
            entries.insert(rnd.randrange(len(entries) + 1), RD)
        rnd.shuffle(entries)
        keys = [x.upper() for x in rels]
        parents = {"/".join(k.split("/")[:n]) for k in keys for n in range(1, k.count("/") + 1)}
        if len(set(keys)) != len(keys) or parents & set(keys):
            bad = True
        if zipcheck.file_type_problem("copy", rels):        # 1.3.3: a .dll outside BepInEx/ (the Unity route)
            bad = True
        return entries, bad

    def test_random(self):
        rnd = random.Random(20261210)
        stats = {"ok": 0}
        for n in range(300):
            entries, must_refuse = self._gen(rnd)
            label = f"fuzz {n}: {[e[0] for e in entries]!r}"
            got = self.attempt(label, entries, "any")
            stats[got] = stats.get(got, 0) + 1
            if must_refuse:
                self.assertNotEqual(got, "ok", label)
            else:
                self.assertEqual(got, "ok", label)
        self.assertGreater(stats["ok"], 30, stats)
        self.assertGreater(stats.get("bad_zip", 0), 60, stats)
