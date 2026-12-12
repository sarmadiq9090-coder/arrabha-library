"""Publisher signatures on catalog entries and on the library notice (Arrabha's «انشر» signs on the owner's PC), the
«غير موقّع» state, the signed-seen memory + rollback guard, the cut-off switch, selfupdate.can_run, unknown catalog
fields, extra Ed25519 edge cases, and two cross-repo checks against Arrabha's own code (skipped unless the environment
variable ARRABHA_SRC names an Arrabha checkout: its arrabha/signing.py canonical form and arrabha/patchzip.py patches,
loaded by file path, read-only).

Every key here is a throwaway test key; the Wycheproof suite is not vendored (no network on the build PC), so the
extra cases below are written by hand from RFC 8032 and the known malleability / small-order classes."""
import base64
import copy
import hashlib
import importlib.util
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from arrabha_library import catalog, ed25519, installer, linereports, selfupdate, server
from fixtures import APPID, LibCase

REPO = Path(__file__).resolve().parent.parent
SEED = bytes(range(32))                         # the design's interop seed (never a real key)
PUB = base64.b64encode(ed25519.public_key(SEED)).decode()
SEED2 = hashlib.sha256(b"second throwaway key").digest()
PUB2 = base64.b64encode(ed25519.public_key(SEED2)).decode()


def sign(obj: dict, seed: bytes = SEED, domain: bytes = catalog.DOMAIN_ENTRY, extra: list | None = None) -> dict:
    """``obj`` with ``signatures`` as Arrabha's signing.sign_with makes them (the test signs with the pure-Python code)."""
    body = {k: v for k, v in obj.items() if k != "signatures"}
    pub = ed25519.public_key(seed)
    sig = ed25519.sign(seed, domain + catalog._canonical(body))
    return dict(body, signatures=[{"key": catalog.key_id(pub), "ed25519": base64.b64encode(sig).decode()}] + (extra or []))


def keys(*pubs):
    return mock.patch.object(catalog, "PUBLISHER_PUBKEYS", tuple(pubs))


def arrabha_module(name: str):
    """arrabha/<name>.py of the Arrabha checkout in $ARRABHA_SRC, loaded by path (never installed, never written)."""
    src = os.environ.get("ARRABHA_SRC")
    if not src or not (Path(src) / "arrabha" / f"{name}.py").is_file():
        raise unittest.SkipTest("set ARRABHA_SRC to an Arrabha checkout for the cross-repo check")
    spec = importlib.util.spec_from_file_location(f"_arrabha_{name}", Path(src) / "arrabha" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(mod)
    return mod


DEMO = {"id": "demo", "version": "1", "sha256": "ab" * 32, "size": 5, "note_ar": "تجربة",
        "removal": {"delete": ["a.txt"], "dirs": [], "restore": []}}


class Format(unittest.TestCase):
    def test_interop_fixture(self):
        """The design's fixture: Arrabha (pyca), the site (node:crypto) and this app give exactly these bytes."""
        self.assertEqual(PUB, "A6EHv/POEL4dcN0Y50vAmWfk1jCbpQ1fHdyGZBJVMbg=")
        self.assertEqual(sign(DEMO)["signatures"], [{"key": "56475aa75463474c", "ed25519":
                         "QMJ+U0DNtwOy4GOK+7Y4ctg/IJqExiBkOR/hQan9fdJWuVYVlvJmeS3S7gBnoKzwrn8oSIx6HpRkzxgoQ5HeCQ=="}])
        self.assertEqual(catalog.sig_state(sign(DEMO), catalog.DOMAIN_ENTRY, [base64.b64decode(PUB)]), "ok")

    def test_canonical(self):
        self.assertEqual(catalog._canonical({"b": [1, True, 'ج"\n'], "a": {"d": "x", "c": -3}}),
                         '{"a":{"c":-3,"d":"x"},"b":[1,true,"ج\\"\\n"]}'.encode())
        for bad in ({"a": 1.5}, {"a": None}, {"a": 2 ** 53}, {"ج": 1}, {1: 2}):
            with self.assertRaises(ValueError):
                catalog._canonical(bad)

    def test_canonical_matches_arrabha(self):
        signing = arrabha_module("signing")
        samples = [DEMO, {"x": ["ا", "\u0000\u001f ", "\\"], "n": -(2 ** 53 - 1), "t": False, "o": {"z": [], "a": {}}}]
        for s in samples:
            self.assertEqual(catalog._canonical(s), signing.canonical(s))
            self.assertEqual(catalog.DOMAIN_ENTRY + catalog._canonical(s), signing.message(signing.DOMAIN_ENTRY, s))
        self.assertEqual((catalog.DOMAIN_ENTRY, catalog.DOMAIN_LIBRARY, catalog.DOMAIN_NEXT_KEY),
                         (signing.DOMAIN_ENTRY, signing.DOMAIN_LIBRARY, signing.DOMAIN_NEXT_KEY))
        self.assertEqual(catalog.key_id(b"\1" * 32), signing.key_id(b"\1" * 32))
        try:                                                        # signed by pyca there, verified by the pure Python here
            signed = signing.sign_with(dict(DEMO), signing.DOMAIN_ENTRY, [SEED2])
        except ImportError:
            self.skipTest("cryptography is not installed here")
        self.assertEqual(catalog.sig_state(signed, catalog.DOMAIN_ENTRY, [base64.b64decode(PUB2)]), "ok")


class Ed25519Edges(unittest.TestCase):
    """Hand-written cases in the spirit of Wycheproof's eddsa_test (not vendored): malleability, small order, mixed
    order, encodings."""
    msg = b"arrabha"

    def setUp(self):
        self.pub = ed25519.public_key(SEED)
        self.sig = ed25519.sign(SEED, self.msg)
        self.assertTrue(ed25519.verify(self.pub, self.msg, self.sig))

    def small_order_points(self) -> set[bytes]:
        """All 8 torsion points, found with the verifier's own arithmetic ([L]P of a decodable point)."""
        pts, y = set(), 2
        while len(pts) < 8 and y < 400:
            p = ed25519._decode(y.to_bytes(32, "little"))
            y += 1
            if p is None:
                continue
            t = ed25519._mul(ed25519.L, p)
            q = ed25519._ZERO
            for _ in range(8):
                q = ed25519._add(q, t)
                pts.add(ed25519._encode(q))
        return pts

    def test_scalar_malleability(self):
        r, s = self.sig[:32], int.from_bytes(self.sig[32:], "little")
        for s2 in (s + ed25519.L, ed25519.L, 2 ** 256 - 1, s + 2 * ed25519.L):
            if s2 < 2 ** 256:
                self.assertFalse(ed25519.verify(self.pub, self.msg, r + s2.to_bytes(32, "little")), s2)

    def test_small_order_keys_and_r(self):
        pts = self.small_order_points()
        self.assertEqual(len(pts), 8)
        for p in pts:
            self.assertTrue(ed25519._is_zero(ed25519._mul(8, ed25519._decode(p))))
            self.assertFalse(ed25519.verify(p, self.msg, self.sig))                   # a small-order key: refused
            self.assertFalse(ed25519.verify(p, self.msg, p + bytes(32)))              # the classic forgery R = A, S = 0
            self.assertFalse(ed25519.verify(self.pub, self.msg, p + bytes(32)))       # small-order R, S = 0

    def test_mixed_order_key(self):
        t = next(p for p in self.small_order_points() if p != (1).to_bytes(32, "little"))
        mixed = ed25519._encode(ed25519._add(ed25519._decode(self.pub), ed25519._decode(t)))
        self.assertNotEqual(mixed, self.pub)
        self.assertFalse(ed25519.verify(mixed, self.msg, self.sig))

    def test_bit_flips_and_swaps(self):
        for i in (0, 31, 32, 63):
            for bit in (0, 7):
                b = bytearray(self.sig)
                b[i] ^= 1 << bit
                self.assertFalse(ed25519.verify(self.pub, self.msg, bytes(b)), (i, bit))
        self.assertFalse(ed25519.verify(self.pub, self.msg, self.sig[32:] + self.sig[:32]))
        k = bytearray(self.pub)
        k[0] ^= 1
        self.assertFalse(ed25519.verify(bytes(k), self.msg, self.sig))

    def test_message_lengths(self):
        for m in (b"", b"\0", os.urandom(1000), b"x" * 70_000):
            s = ed25519.sign(SEED2, m)
            self.assertTrue(ed25519.verify(ed25519.public_key(SEED2), m, s))
            self.assertFalse(ed25519.verify(ed25519.public_key(SEED2), m + b"\0", s))


class EntryState(LibCase):
    """parse() on the RAW entries: ok / unsigned / bad, the memory, the cut-off; no key = nothing changes."""

    def setUp(self):
        super().setUp()
        self.g = dict(self.games[0], zip_url="https://github.com/o/r/releases/download/v1/a.zip")
        self.page = {"id": "page-game", "name_ar": "لعبة صفحة", "name_en": "Page Game", "store": "steam", "appid": "1",
                     "version": "1", "install": "page", "page": "https://fastkiwi.app/x/", "note_ar": "", "detect": [],
                     "removal": {"delete": [], "dirs": [], "restore": []}}

    def parse(self, *games, origin="url", **top):
        return catalog.parse(dict({"version": 1, "games": list(games)}, **top), origin)

    def test_no_key_nothing_changes(self):
        """PUBLISHER_PUBKEYS empty (1.2.1 as shipped): signed, tampered or garbage signatures parse exactly as today."""
        self.assertEqual(catalog.PUBLISHER_PUBKEYS, ())
        self.assertFalse(catalog.REQUIRE_SIGNED)
        plain, _ = self.parse(self.g, self.page)
        for variant in (sign(self.g), dict(sign(self.g), size=1), dict(self.g, signatures="garbage"),
                        dict(self.g, signatures=[{"key": 1}] * 9)):
            games, skipped = self.parse(variant, self.page)
            self.assertEqual(skipped, [])
            want = copy.deepcopy(plain)
            if variant.get("size") == 1:
                want[0]["size"] = 1
            self.assertEqual(games, want)
            self.assertNotIn("signed", games[0])
        self.assertFalse(catalog.seen_path().exists())
        self.assertEqual(catalog.library_notice({"library": sign({"version": "99.0.0", "url": "https://fastkiwi.app/"},
                                                                  domain=catalog.DOMAIN_LIBRARY)}, "1.0.0")["signed"], False)

    def test_unknown_fields_are_ignored(self):
        """What 1.2.x sees from a newer publisher: signatures, changes_ar, patches, older, keys, anything else."""
        g = dict(self.g, signatures=[{"key": "0" * 16, "ed25519": "A" * 86 + "=="}], changes_ar=["سطر"],
                 older=[{"version": "0", "tested_builds": ["1"], "zip_url": self.g["zip_url"], "sha256": "0" * 64,
                         "size": 1, "removal": {}}], something_new={"x": [1, 2]})
        games, skipped = catalog.parse({"version": 1, "games": [g], "keys": [{"type": "next-key"}], "future": 1}, "url")
        self.assertEqual(skipped, [])
        self.assertEqual(games[0]["changes_ar"], ["سطر"])
        for k in ("signatures", "older", "something_new", "signed"):
            self.assertNotIn(k, games[0])

    def test_states_with_a_key(self):
        bad_variants = [dict(sign(self.g), size=self.g["size"] + 1), dict(sign(self.g), note_ar="تغيّر"),
                        dict(sign(self.g), extra="field"), dict(sign(self.g), signatures=[]),
                        dict(sign(self.g), signatures=sign(self.g)["signatures"] * 5), dict(self.g, signatures="x"),
                        sign(self.g, SEED2), sign(self.g, domain=catalog.DOMAIN_LIBRARY)]
        with keys(PUB):
            games, skipped = self.parse(sign(self.g), self.page, origin="file")
            self.assertEqual((games[0]["signed"], "signed" in games[1], skipped), (True, False, []))
            games, _ = self.parse(self.g, origin="file")
            self.assertIs(games[0]["signed"], False)                       # «غير موقّع», still installable
            for b in bad_variants:
                games, skipped = self.parse(b, self.page, origin="file")
                self.assertEqual(([g["id"] for g in games], skipped[0]["reason"]), (["page-game"], catalog.REASON_BAD_SIG), b)
            other = sign(self.g, SEED2)
            games, _ = self.parse(dict(other, signatures=other["signatures"] + sign(self.g)["signatures"]), origin="file")
            self.assertTrue(games[0]["signed"], "one valid signature of up to four is enough")
            # the catalog-wide report_url is added to the entry AFTER the check: it does not break the signature
            games, skipped = catalog.parse({"version": 1, "games": [sign(self.g)],
                                            "report_url": "https://github.com/o/r/issues/new"}, "file")
            self.assertEqual((skipped, games[0]["report_url"]), ([], "https://github.com/o/r/issues/new"))
        self.assertFalse(catalog.seen_path().exists(), "a local file never writes the memory")

    def test_seen_signed_and_rollback(self):
        v = lambda n, s=True: sign(dict(self.g, version=n)) if s else dict(self.g, version=n)  # noqa: E731
        with keys(PUB):
            self.assertTrue(self.parse(v("2"))[0][0]["signed"])
            self.assertEqual(json.loads(catalog.seen_path().read_text(encoding="utf-8")), {"fake-game": "2"})
            self.assertEqual(self.parse(v("2", False))[1][0]["reason"], catalog.REASON_SEEN_SIGNED)
            self.assertEqual(self.parse(v("1.9"))[1][0]["reason"], catalog.REASON_ROLLBACK)
            self.assertEqual(self.parse(v("2"))[1], [])
            self.assertEqual(self.parse(v("2.1"))[1], [])
            self.assertEqual(json.loads(catalog.seen_path().read_text(encoding="utf-8")), {"fake-game": "2.1"})
            self.assertEqual(self.parse(v("2.0.9"), origin="cache")[1][0]["reason"], catalog.REASON_ROLLBACK)
            self.assertEqual(self.parse(v("beta-3"))[1], [], "a version that is not numbers: no comparison, no crash")
            # tools/check_catalog.py and local files never read or write it
            self.assertEqual(catalog.parse({"version": 1, "games": [v("1")]}, "url", remember=False)[1], [])
            self.assertEqual(catalog.parse({"version": 1, "games": [v("2", False)]}, "file")[0][0]["signed"], False)
            # a damaged memory is read as empty, never a crash
            catalog.seen_path().write_text("{not json", encoding="utf-8")
            self.assertEqual(self.parse(v("1"))[1], [])
            catalog.seen_path().write_text(json.dumps({"fake-game": 5, "x": "1"}), encoding="utf-8")
            self.assertEqual(self.parse(v("1"))[1], [])
        with keys():
            self.assertEqual(self.parse(v("0", False))[1], [], "no key embedded: the memory is not used")

    def test_a_malformed_embedded_key_never_fails_open(self):
        with keys("not a key"):
            games, skipped = self.parse(sign(self.g), self.page, origin="file")
            self.assertEqual(([g["id"] for g in games], skipped[0]["reason"]), (["page-game"], catalog.REASON_BAD_SIG))
            self.assertIs(self.parse(self.g, origin="file")[0][0]["signed"], False)
            with mock.patch.object(catalog, "REQUIRE_SIGNED", True):
                self.assertEqual(self.parse(self.g, origin="file")[1][0]["reason"], catalog.REASON_UNSIGNED)
            self.assertIsNone(catalog.library_notice({"library": sign({"version": "99.0.0", "url": "https://fastkiwi.app/"},
                                                                      domain=catalog.DOMAIN_LIBRARY)}, "1.0.0"))

    def test_cut_off(self):
        with keys(PUB), mock.patch.object(catalog, "REQUIRE_SIGNED", True):
            games, skipped = self.parse(self.g, self.page, sign(dict(self.g, id="other-game")), origin="file")
            self.assertEqual([g["id"] for g in games], ["page-game", "other-game"], "page entries are exempt")
            self.assertEqual(skipped[0]["reason"], catalog.REASON_UNSIGNED)
            self.assertEqual(catalog.skipped_note_ar(skipped), catalog.UNSIGNED_HIDDEN_AR)

    def test_rotation(self):
        stmt = sign({"type": "next-key", "next": PUB2, "next_id": catalog.key_id(base64.b64decode(PUB2)),
                     "date": "2026-12-11"}, domain=catalog.DOMAIN_NEXT_KEY)
        with keys(PUB):
            games, skipped = self.parse(sign(self.g, SEED2), origin="file", keys=[stmt])
            self.assertEqual((skipped, games[0]["signed"]), ([], True))
            for bad in (dict(stmt, next_id="0" * 16), sign(dict(stmt), SEED2, catalog.DOMAIN_NEXT_KEY),
                        sign(dict(stmt), domain=catalog.DOMAIN_ENTRY), dict(stmt, type="other")):
                self.assertEqual(self.parse(sign(self.g, SEED2), origin="file", keys=[bad])[1][0]["reason"],
                                 catalog.REASON_BAD_SIG, bad)

    def test_load_says_why_in_arabic(self):
        self.games = [dict(sign(self.games[0]), size=1)]
        self.write_catalog()
        with keys(PUB):
            cat = catalog.load()
        self.assertEqual((cat["games"], cat["warning_ar"]), ([], catalog.SIG_BAD_AR))
        self.games = [self.entry("fake-game", APPID, "100", "pkg.zip", {"a.txt": b"x"})]
        self.write_catalog()
        with keys(PUB):
            g = catalog.load()["games"][0]
            self.assertIs(server._card(g, {})["signed"], False)
        self.assertIsNone(server._card(catalog.load()["games"][0], {})["signed"], "no key: no mark")

    def test_check_catalog_tool(self):
        sys.path.insert(0, str(REPO / "tools"))
        import check_catalog
        p = self.root / "c.json"
        for games, code, needle in (([sign(self.g)], 0, "All entries OK"), ([self.g], 0, "not signed by the publisher"),
                                    ([dict(sign(self.g), size=1)], 1, "signature does not verify")):
            p.write_text(json.dumps({"version": 1, "games": games}, ensure_ascii=False), encoding="utf-8")
            out = io.StringIO()
            with keys(PUB):
                self.assertEqual(check_catalog.run(p, out=out), code, out.getvalue())
            self.assertIn(needle, out.getvalue())
        self.assertFalse(catalog.seen_path().exists())


SETUP = b"MZ fake installer, never run"
DL = "https://github.com/sarmadiq9090-coder/arrabha-library/releases/download/v9.0.0/ArrabhaLibrary-Setup-9.0.0.exe"


class SignedNotice(LibCase):
    def notice(self, **kw):
        return dict({"version": "9.0.0", "url": "https://fastkiwi.app/", "sha256": hashlib.sha256(SETUP).hexdigest(),
                     "download": DL, "size": len(SETUP), "changes_ar": ["شيء جديد"]}, **kw)

    def parsed(self, raw):
        return catalog.library_notice({"library": raw}, "1.0.0")

    def test_can_run_only_with_a_valid_publisher_signature(self):
        signed = sign(self.notice(), domain=catalog.DOMAIN_LIBRARY)
        with keys(PUB):
            self.assertTrue(selfupdate.can_run(self.parsed(signed)))
            self.assertFalse(selfupdate.can_run(self.parsed(self.notice())))                       # unsigned: shown, not run
            self.assertIsNone(self.parsed(dict(signed, size=len(SETUP) + 1)))                       # bad: ignored entirely
            self.assertIsNone(self.parsed(sign(self.notice())))                                     # an ENTRY signature
        # 1.3.2: with no key embedded, the app starts its OWN official release (size + sha256 checked); nothing else
        self.assertTrue(selfupdate.can_run(self.parsed(signed)), "no key embedded: the official release runs")
        other = DL.replace("/sarmadiq9090-coder/", "/someone-else/")
        self.assertFalse(selfupdate.can_run(self.parsed(dict(self.notice(), download=other))))
        for x in (None, {}, {"signed": "yes"}, {"signed": 1}):
            self.assertFalse(selfupdate.can_run(x))

    def test_signed_notice_starts_the_checked_installer(self):
        with keys(PUB):
            lib = self.parsed(sign(self.notice(), domain=catalog.DOMAIN_LIBRARY))

        def fetch(url, dest, cap, sha256):
            Path(dest).write_bytes(SETUP)
            return Path(dest)
        with mock.patch.object(selfupdate.net, "fetch_file", side_effect=fetch):
            self.assertTrue(selfupdate.download(lib)["can_run"])
        started = []
        with mock.patch.object(selfupdate, "start_installer", side_effect=started.append):
            self.assertTrue(selfupdate.run(lib, lambda p: None)["started"])
        self.assertEqual(started, [selfupdate.target(lib)])


class ArrabhaPatches(LibCase):
    """A patch made by Arrabha's own patchzip.make (format 1) is applied by this app's update."""

    def test_arrabha_patch_applies(self):
        patchzip = arrabha_module("patchzip")
        idx = lambda rows: json.dumps({"kind": "arrabha-lines", "format": 1, "fields": ["id", "ar"],  # noqa: E731
                                       "lines": rows}, ensure_ascii=False).encode("utf-8")
        blob = os.urandom(200_000)
        v1 = {"Data/strings.txt": b"v1", "Data/ar/خط.txt": "عربي ١".encode(), "Data/old-only.txt": b"removed in v2",
              "Data/big.bin": blob, "arrabha-lines.json": idx([["0123456789ab", "سطر قديم"]])}
        v2 = {"Data/strings.txt": b"v2", "Data/ar/خط.txt": "عربي ٢".encode(), "Data/big.bin": blob,
              "Data/ar/new.txt": b"new in v2", "arrabha-lines.json": idx([["0123456789ab", "سطر جديد"]])}
        e1 = self.entry("fake-game", APPID, "100", "pkg.zip", v1, version="1")
        self.games[0] = e1
        self.write_catalog()
        self.assertTrue(installer.install(self.game())["ok"])
        cat = self.root / "cat"
        e2 = self.entry("fake-game", APPID, "100", "pkg2.zip", v2, version="2",
                        changes_ar=["تحديث لنسخة اللعبة الجديدة: 1 سطر جديد/معدّل"])
        info = patchzip.make(cat / "pkg.zip", cat / "pkg2.zip", cat / "p.patch.zip")
        self.assertEqual(info["removed"], ["Data/old-only.txt"])
        self.assertTrue(patchzip.prove(cat / "pkg.zip", cat / "p.patch.zip", cat / "pkg2.zip"))
        self.assertLess(info["size"], e2["size"] // 5)
        e2["patches"] = [{"from_sha256": e1["sha256"], "sha256": patchzip.sha256(cat / "p.patch.zip"),
                          "size": info["size"], "url": "p.patch.zip"}]           # the shape publish.update_extras sends
        (cat / "pkg2.zip").unlink()                                              # proof: the whole zip is never read
        self.games[0] = e2
        self.write_catalog()
        g = self.game()
        self.assertEqual((g["changes_ar"], len(g["patches"])), (e2["changes_ar"], 1))
        r = installer.update(g)
        self.assertTrue(r["ok"], r)
        for rel, data in v2.items():
            self.assertEqual((self.game_dir / rel).read_bytes(), data, rel)
        self.assertFalse((self.game_dir / "Data" / "old-only.txt").exists())
        self.assertEqual(installer.load_journal("fake-game")["zip_sha256"], e2["sha256"])
        self.assertTrue(linereports.available("fake-game"))                      # the wrong-line index came with it
        self.assertEqual([x["ar"] for x in linereports.lines("fake-game", "سطر")["lines"]], ["سطر جديد"])


if __name__ == "__main__":
    unittest.main()
