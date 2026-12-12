"""1.3.2: one-click installs of page entries ("oneclick": a mod into the game's own mods folder, a game file built from
the player's own copy), the 1.3.1 compatibility of the catalog, the zstd decoder, and «تحديث البرنامج».
Every game here is a FAKE tree in a temp folder; nothing is downloaded and nothing is run."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

from zstd_inputs import inputs
from zstd_vectors import VECTORS

from arrabha_library import VERSION, catalog, installer, pckbuild, selfupdate, server, zstd
from arrabha_library.common import LibraryError
from fixtures import LibCase, sha, tree

REPO = Path(__file__).resolve().parent.parent
PA_APPID, CTB_APPID = "999000333", "999000444"
MODS_DIR = "%LOCALAPPDATA%/Introversion/Prison Architect/mods"
MOD_FILES = {"arrabha-arabic/manifest.txt": b"Name Arrabha Arabic\n",
             "arrabha-arabic/FONT-LICENSE.txt": b"SIL Open Font License 1.1 (test)",
             "arrabha-arabic/data/language/base-language.txt": "نص عربي".encode(),
             "arrabha-arabic/data/fonts/unicode.fnt": b"font table"}


def mod_zip(path: Path, files: dict[str, bytes]) -> dict:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for d in ("arrabha-arabic/", "arrabha-arabic/data/"):      # folder entries, as in the published zip
            z.writestr(d, b"")
        for n, b in files.items():
            z.writestr(n, b)
    data = path.read_bytes()
    return {"sha256": sha(data), "size": len(data)}


def vec(name: str) -> bytes:
    for n, _src, *chunks in VECTORS:
        if n == name:
            return base64.b64decode("".join(chunks))
    raise KeyError(name)


def fake_pck() -> tuple[bytes, list, bytes, bytes]:
    """(orig, sources for the patch, decoded RSCC, decoded GDSC): a fake game file holding a zstd RSCC resource and a
    compressed GDScript, both made from the synthetic test inputs."""
    text, rep = inputs()["text"], inputs()["repeat"]
    z1, z2 = vec("text-l3"), vec("repeat-l1")
    rscc = b"RSCC" + struct.pack("<iii", 2, len(text), len(text)) + struct.pack("<I", len(z1)) + z1
    gdsc = b"GDSC" + struct.pack("<ii", 100, len(rep)) + z2
    head = b"GDPC fake pack header " * 10
    orig = head + rscc + b"\x00" * 7 + gdsc + b"tail of the english pack"
    o1, o2 = len(head), len(head) + len(rscc) + 7
    return orig, [(o1, len(rscc), 1, text), (o2, len(gdsc), 2, rep)], text, rep


def make_patch(orig: bytes, sources: list, ops: list) -> tuple[bytes, bytes]:
    """(the raw-deflate CTBAR1 patch, the target it builds). ops: ("C", virtual offset, length) | ("L", bytes)."""
    virt = orig + b"".join(s[3] for s in sources)
    target = b"".join(virt[o[1]:o[1] + o[2]] if o[0] == "C" else o[1] for o in ops)
    b = bytearray(b"CTBAR1\x00\x00")
    b += hashlib.sha256(orig).digest() + struct.pack("<q", len(orig))
    b += hashlib.sha256(target).digest() + struct.pack("<q", len(target))
    b += struct.pack("<i", len(sources))
    for off, size, kind, dec in sources:
        b += struct.pack("<qIII", off, size, kind, len(dec)) + hashlib.sha256(dec).digest()
    b += struct.pack("<i", len(ops))
    for o in ops:
        b += b"C" + struct.pack("<qi", o[1], o[2]) if o[0] == "C" else b"L" + struct.pack("<i", len(o[1])) + o[1]
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    return c.compress(bytes(b)) + c.flush(), target


class ZstdDecoder(unittest.TestCase):
    def test_every_vector_decodes_exactly(self):
        d = inputs()
        for name, src, *_ in VECTORS:
            want = b"".join(d[x] for x in src.split("+"))
            self.assertEqual(zstd.decompress(vec(name), len(want)), want, name)

    def test_damage_fails_closed(self):
        want = inputs()["text"]
        good = vec("text-l19")
        with self.assertRaises(zstd.ZstdError):
            zstd.decompress(good, len(want) + 1)                    # the size must be exact
        with self.assertRaises(zstd.ZstdError):
            zstd.decompress(b"\x00" + good[1:], len(want))           # bad magic
        bad = bytearray(good)
        bad[len(bad) // 2] ^= 0x55
        try:
            out = zstd.decompress(bytes(bad), len(want))
        except (zstd.ZstdError, IndexError, ValueError):
            return
        self.assertNotEqual(out, want)                               # never silently right: the sha256 check catches it


class PatchFormat(unittest.TestCase):
    def test_build_matches_and_checks(self):
        orig, sources, text, rep = fake_pck()
        n = len(orig)
        raw, target = make_patch(orig, sources, [("C", 0, 30), ("L", "عربي".encode()), ("C", n + 100, 5000),
                                                 ("C", n + len(text) + 10, 20000), ("C", n - 24, 24)])
        p = pckbuild.load(raw)
        self.assertEqual(pckbuild.build(orig, p), target)
        with self.assertRaises(pckbuild.PatchError):
            pckbuild.build(orig[:-1] + b"X", p)                      # not the file the patch was made for
        bad = list(sources)
        bad[0] = (*bad[0][:3], text[:-1] + b"?")                     # a decoded source that does not check
        with self.assertRaises(pckbuild.PatchError):
            pckbuild.build(orig, pckbuild.load(make_patch(orig, bad, [("C", 0, 3)])[0]))
        with self.assertRaises(pckbuild.PatchError):
            pckbuild.load(b"not deflate at all")


class OneClickCase(LibCase):
    def setUp(self):
        super().setUp()
        self.local = self.root / "local"                         # stands for %LOCALAPPDATA% (the mods folders)
        self.menv = mock.patch.dict(os.environ, {"ARRABHA_LIBRARY_MODS_BASE": str(self.local)})
        self.menv.start()
        self.settings = self.local / "Introversion" / "Prison Architect"
        self.settings.mkdir(parents=True)
        (self.settings / "saves").mkdir()
        (self.settings / "saves" / "prison.prison").write_bytes(b"a save, never touched")
        self.pa_dir = self.make_game(PA_APPID, "FakePA", "10630057")
        self.ctb_dir = self.make_game(CTB_APPID, "FakeCTB", "24996315")
        self.orig, sources, text, _rep = fake_pck()
        (self.ctb_dir / "Fake.pck").write_bytes(self.orig)
        n = len(self.orig)
        self.patch, self.target = make_patch(self.orig, sources, [
            ("C", 0, 40), ("L", "ملف عربي".encode()), ("C", n + 50, 8000), ("C", n + len(text), 30000), ("C", 40, 100)])
        self.games.append(self.pa_entry())
        self.games.append(self.ctb_entry())
        self.write_catalog()

    def tearDown(self):
        self.menv.stop()
        super().tearDown()

    def pa_entry(self, files=None, version="1.02", **oc):
        files = files or MOD_FILES
        meta = mod_zip(self.root / "cat" / f"pa-{version}.zip", files)
        o = {"kind": "mod", "zip_url": f"pa-{version}.zip", "sha256": meta["sha256"], "size": meta["size"],
             "mods_dir": MODS_DIR, "folder": "arrabha-arabic", "files": sorted(files)}
        o.update(oc)
        return {"id": "prison-architect", "name_ar": "مهندس السجون", "name_en": "Prison Architect", "store": "steam",
                "appid": PA_APPID, "build_id": "10630057", "version": version, "install": "page",
                "sha256": "26de85d206fbf1961ae1d095fd15970d5963557b400d791f99da59d6be009407", "size": 293675,
                "page": "https://fastkiwi.app/ar/game-localizations/prison-architect/", "note_ar": "تعريب تجريبي.",
                "detect": ["FakePA.exe"], "enable_ar": "من القائمة الرئيسية: إضافات ← الإضافات ← Arrabha Arabic ← تطبيق.",
                "removal": {"delete": [], "dirs": ["arrabha-arabic"], "restore": []}, "oneclick": o}

    def ctb_entry(self, patch=None, target=None, **oc):
        patch, target = patch or self.patch, target or self.target
        zp = self.root / "cat" / "ctb.zip"
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("ctb-ar.patch", patch)
            z.writestr("FONT-LICENSE.txt", b"SIL Open Font License 1.1 (test)")
        data = zp.read_bytes()
        o = {"kind": "build", "format": "ctbar1", "zip_url": "ctb.zip", "sha256": sha(data), "size": len(data),
             "target": "Fake.pck", "patch": "ctb-ar.patch", "from_sha256": sha(self.orig), "from_size": len(self.orig),
             "to_sha256": sha(target), "to_size": len(target)}
        o.update(oc)
        return {"id": "click-the-button", "name_ar": "اضغط الزر", "name_en": "Click the Button", "store": "steam",
                "appid": CTB_APPID, "build_id": "24996315", "version": "1.2", "install": "page",
                "sha256": "5e75985e7166f1fb7ac0e4df4989e77a24520070efc92c8bae45358228c1163a", "size": 169984,
                "page": "https://fastkiwi.app/ar/game-localizations/click-the-button/", "note_ar": "تعريب تجريبي.",
                "detect": ["FakeCTB.exe"], "removal": {"delete": [], "dirs": [], "restore": []}, "oneclick": o}

    def replace(self, entry):
        self.games = [g for g in self.games if g["id"] != entry["id"]] + [entry]
        self.write_catalog()

    def running(self, *exe):
        self.tasks = "".join(f'"{e}","4321","Console","1","10,000 K"\n' for e in exe)


class Catalog(OneClickCase):
    def test_parsed_as_the_new_kinds(self):
        pa, ctb = self.game("prison-architect"), self.game("click-the-button")
        self.assertEqual((pa["install"], ctb["install"]), ("mod", "build"))
        self.assertEqual(pa["removal"]["delete"], sorted(MOD_FILES))
        self.assertIn("arrabha-arabic/data", pa["removal"]["dirs"])
        self.assertEqual(ctb["removal"]["restore"], ["Fake.pck"])
        self.assertNotEqual(ctb["sha256"], "5e75985e7166f1fb7ac0e4df4989e77a24520070efc92c8bae45358228c1163a",
                            "the exe's sum on the page entry is never what the app downloads")

    def test_a_bad_oneclick_leaves_a_page_entry(self):
        for bad in ({"kind": "exe"}, {"mods_dir": "%LOCALAPPDATA%/Microsoft/WindowsApps"}, {"folder": "../x"},
                    {"files": ["other/x.txt"]}, {"files": ["arrabha-arabic/../x"]}, {"files": []},
                    {"zip_url": "https://fastkiwi.app/x/setup.exe"}, {"zip_url": "https://evil.example/x.zip"},
                    {"sha256": "00"}):
            e = self.pa_entry()
            e["oneclick"].update(bad)
            self.replace(e)
            g = self.game("prison-architect")
            self.assertEqual((g["install"], g.get("oneclick")), ("page", None), bad)
        for bad in ({"format": "other"}, {"target": "../Fake.pck"}, {"target": "sub/Fake.pck"},
                    {"to_sha256": sha(self.orig)}, {"from_size": 0}):
            e = self.ctb_entry()
            e["oneclick"].update(bad)
            self.replace(e)
            self.assertEqual(self.game("click-the-button")["install"], "page", bad)

    def test_unsigned_after_the_cut_off_falls_back_to_its_page(self):
        raw = json.loads((self.root / "cat" / "catalog.json").read_text(encoding="utf-8"))
        with mock.patch.object(catalog, "PUBLISHER_PUBKEYS", (base64.b64encode(bytes(32)).decode(),)), \
                mock.patch.object(catalog, "REQUIRE_SIGNED", True):
            games, _skipped = catalog.parse(raw, "file", self.root / "cat")
        by = {g["id"]: g for g in games}
        self.assertEqual((by["prison-architect"]["install"], by["click-the-button"]["install"]), ("page", "page"))
        self.assertNotIn("fake-game", by)                           # an unsigned copy entry is hidden, as before

    def test_check_catalog_reads_the_zips_as_the_installer_does(self):
        sys.path.insert(0, str(REPO / "tools"))
        import check_catalog
        cat = self.root / "cat" / "catalog.json"
        out = io.StringIO()
        self.assertEqual(check_catalog.run(cat, download=True, base_dir=cat.parent, out=out), 0, out.getvalue())
        self.assertRegex(out.getvalue(), r"click-the-button +build +OK +\d+ bytes, patch of 5 steps over 2 source")
        e = self.pa_entry(files=dict(MOD_FILES, **{"arrabha-arabic/extra.lua": b"x"}))
        e["oneclick"]["files"] = sorted(MOD_FILES)
        self.replace(e)
        out = io.StringIO()
        self.assertEqual(check_catalog.run(cat, download=True, base_dir=cat.parent, out=out), 1)
        self.assertIn("extra.lua", out.getvalue())

    def test_a_signature_covers_oneclick(self):
        from arrabha_library import ed25519
        seed = hashlib.sha256(b"oneclick throwaway key").digest()
        pub = ed25519.public_key(seed)
        body = self.ctb_entry()
        sig = ed25519.sign(seed, catalog.DOMAIN_ENTRY + catalog._canonical(body))
        signed = dict(body, signatures=[{"key": catalog.key_id(pub), "ed25519": base64.b64encode(sig).decode()}])
        self.assertEqual(catalog.sig_state(signed, catalog.DOMAIN_ENTRY, [pub]), "ok")
        for k, v in (("sha256", "2" * 64), ("to_sha256", "3" * 64), ("zip_url", "other.zip")):
            changed = json.loads(json.dumps(signed))
            changed["oneclick"][k] = v
            self.assertEqual(catalog.sig_state(changed, catalog.DOMAIN_ENTRY, [pub]), "bad", k)

    def test_card_says_which_kind(self):
        server.STATE.__init__()
        cards = {g["id"]: g for g in server.api_state()["games"]}
        self.assertEqual((cards["prison-architect"]["oneclick"], cards["click-the-button"]["oneclick"]), ("mod", "build"))
        self.assertNotIn("oneclick", cards["fake-game"])


class ModInstall(OneClickCase):
    def test_install_status_remove_byte_identical(self):
        before, game_before = tree(self.local), tree(self.pa_dir)
        g = self.game("prison-architect")
        self.assertEqual(installer.status(g)["state"], "ready")
        r = installer.install(g)
        self.assertTrue(r["ok"])
        self.assertEqual(r["message_ar"], installer.MOD_DONE_AR)
        mod = self.settings / "mods" / "arrabha-arabic"
        for rel, b in MOD_FILES.items():
            self.assertEqual((self.settings / "mods" / rel).read_bytes(), b)
        self.assertEqual(tree(self.pa_dir), game_before, "nothing in the game folder")
        j = installer.load_journal("prison-architect")
        self.assertEqual((j["install"], j["game_dir"], j["play_dir"]), ("mod", str(self.settings), str(self.pa_dir)))
        self.assertIn("mods", j["dirs"])                            # we made the mods folder: ours to remove again
        st = installer.status(g)
        self.assertEqual((st["state"], st["oneclick"]), ("installed", "mod"))
        self.assertTrue(installer.verify("prison-architect")["ok"])
        self.assertTrue(mod.is_dir())
        self.assertTrue(installer.remove("prison-architect")["ok"])
        self.assertEqual(tree(self.local), before)
        self.assertIsNone(installer.load_journal("prison-architect"))

    def test_an_existing_mods_folder_and_other_mods_stay(self):
        other = self.settings / "mods" / "someone-elses-mod"
        other.mkdir(parents=True)
        (other / "manifest.txt").write_bytes(b"other")
        before = tree(self.local)
        installer.install(self.game("prison-architect"))
        self.assertNotIn("mods", installer.load_journal("prison-architect")["dirs"])
        installer.remove("prison-architect")
        self.assertEqual(tree(self.local), before)

    def test_a_file_changed_by_someone_else_is_left_and_told(self):
        installer.install(self.game("prison-architect"))
        changed = self.settings / "mods" / "arrabha-arabic" / "manifest.txt"
        changed.write_bytes(b"edited by the player")
        r = installer.remove("prison-architect")
        self.assertTrue(r["ok"])
        self.assertEqual(r["kept"], ["mods/arrabha-arabic/manifest.txt"])
        self.assertIn("manifest.txt", r["message_ar"])
        self.assertEqual(changed.read_bytes(), b"edited by the player")
        self.assertFalse((self.settings / "mods" / "arrabha-arabic" / "data").exists())

    def test_game_never_run_and_a_folder_already_there(self):
        g = self.game("prison-architect")
        shutil.rmtree(self.settings)
        st = installer.status(g)
        self.assertEqual(st["state"], "first_run")
        with self.assertRaises(LibraryError) as c:
            installer.install(g)
        self.assertEqual(c.exception.code, "first_run")
        self.assertFalse(self.local.joinpath("Introversion", "Prison Architect").exists(), "never made by us")
        (self.settings / "mods" / "arrabha-arabic").mkdir(parents=True)
        (self.settings / "mods" / "arrabha-arabic" / "manifest.txt").write_bytes(b"put there by hand")
        before = tree(self.local)
        self.assertEqual(installer.status(g)["state"], "elsewhere")
        with self.assertRaises(LibraryError) as c:
            installer.install(g)
        self.assertEqual(c.exception.code, "elsewhere")
        self.assertEqual(tree(self.local), before)

    def test_installed_then_the_entry_becomes_a_page_entry_can_still_be_removed(self):
        before = tree(self.local)
        installer.install(self.game("prison-architect"))
        e = self.pa_entry()
        del e["oneclick"]                                           # a later catalog drops it: a plain page entry
        self.replace(e)
        server.STATE.__init__()
        card = {g["id"]: g for g in server.api_state()["games"]}["prison-architect"]
        self.assertEqual((card["install"], card["oneclick"], card["status"]["state"]), ("mod", "mod", "installed"))
        self.assertEqual((card["name_ar"], card["page"]), (e["name_ar"], e["page"]))
        self.assertEqual(server.STATE.game("prison-architect")["install"], "mod")
        with mock.patch.object(server, "_job", side_effect=lambda kind, gid, fn: fn()):
            self.assertTrue(server.api_post("/api/remove", {"id": "prison-architect"})["ok"])
        self.assertEqual(tree(self.local), before)
        server.STATE.__init__()
        card = {g["id"]: g for g in server.api_state()["games"]}["prison-architect"]
        self.assertEqual(card["install"], "page")                   # nothing installed: its page again

    def test_game_or_steam_running_is_refused(self):
        g = self.game("prison-architect")
        before = tree(self.local)
        for exe, code in (("fakepa.exe", "game_running"), ("steam.exe", "steam_running")):
            self.running(exe)
            with self.assertRaises(LibraryError) as c:
                installer.install(g)
            self.assertEqual(c.exception.code, code)
            self.assertEqual(tree(self.local), before)
        self.tasks = "".join([])
        self.running("explorer.exe")
        installer.install(g)
        self.running("fakepa.exe")                                  # the GAME folder is checked, not the mods folder
        with self.assertRaises(LibraryError) as c:
            installer.remove("prison-architect")
        self.assertEqual(c.exception.code, "game_running")

    def test_bad_hash_is_refused(self):
        e = self.pa_entry()
        e["oneclick"]["sha256"] = "0" * 64
        self.replace(e)
        before = tree(self.local)
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game("prison-architect"))
        self.assertEqual(c.exception.code, "sha256")
        self.assertEqual(tree(self.local), before)

    def test_undeclared_file_in_the_zip_is_refused(self):
        e = self.pa_entry(files=dict(MOD_FILES, **{"arrabha-arabic/extra.lua": b"x"}))
        e["oneclick"]["files"] = sorted(MOD_FILES)
        self.replace(e)
        before = tree(self.local)
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game("prison-architect"))
        self.assertEqual(c.exception.code, "undeclared")
        self.assertEqual(tree(self.local), before)

    def test_update_then_crash_recovery(self):
        installer.install(self.game("prison-architect"))
        v2 = dict(MOD_FILES, **{"arrabha-arabic/data/language/base-language.txt": "نص عربي أحدث".encode()})
        self.replace(self.pa_entry(files=v2, version="1.03"))
        g = self.game("prison-architect")
        self.assertTrue(installer.status(g)["update_available"])
        self.assertTrue(installer.update(g)["ok"])
        self.assertEqual((self.settings / "mods" / "arrabha-arabic/data/language/base-language.txt").read_bytes(),
                         "نص عربي أحدث".encode())
        installer.remove("prison-architect")
        before = tree(self.local)

        class Crash(BaseException):
            pass

        def boom(n):
            if n == 2:
                raise Crash()
        installer._after_file = boom
        with self.assertRaises(Crash):
            installer.install(g)
        installer._after_file = None
        self.assertTrue(installer.recover_all()[0]["ok"])
        self.assertEqual(tree(self.local), before)

    def test_operations_of_copy_entries_are_refused(self):
        g = self.game("prison-architect")
        installer.install(g)
        for call in (lambda: installer.disable("prison-architect"), lambda: installer.repair(g),
                     lambda: installer.rollback_version(g), lambda: installer.play_english(g, lambda a: None),
                     lambda: installer.adopt(g)):
            with self.assertRaises(LibraryError) as c:
                call()
            self.assertEqual(c.exception.code, "not_for_kind")
        with self.assertRaises(LibraryError):
            installer.download_only(g, str(self.root))
        self.assertEqual(installer.status(g)["state"], "installed")

    def test_precheck(self):
        server.STATE.__init__()
        r = server.precheck(self.game("prison-architect"))
        self.assertTrue(r["ready"], r)
        self.assertIn("modsdir", [c["key"] for c in r["checks"]])
        shutil.rmtree(self.settings)
        r = server.precheck(self.game("prison-architect"))
        self.assertFalse(r["ready"])


class BuildInstall(OneClickCase):
    pck = property(lambda self: self.ctb_dir / "Fake.pck")

    def test_install_status_remove_byte_identical(self):
        before = tree(self.ctb_dir)
        g = self.game("click-the-button")
        self.assertEqual(installer.status(g)["state"], "ready")
        r = installer.install(g)
        self.assertEqual(r["message_ar"], installer.BUILT_AR)
        self.assertEqual(self.pck.read_bytes(), self.target)
        j = installer.load_journal("click-the-button")
        self.assertEqual((j["install"], list(j["replaced"]), j["added"]), ("build", ["Fake.pck"], {}))
        self.assertEqual(Path(j["replaced"]["Fake.pck"]["backup"]).read_bytes(), self.orig)   # the original, kept
        self.assertEqual(installer.status(g)["state"], "installed")
        self.assertTrue(installer.verify("click-the-button")["ok"])
        self.assertTrue(installer.remove("click-the-button")["ok"])
        self.assertEqual(tree(self.ctb_dir), before)
        self.assertFalse(installer.backup_root("click-the-button").exists())

    def test_any_other_build_is_refused_with_no_change(self):
        g = self.game("click-the-button")
        for content in (self.orig[:-1] + b"?", self.orig + b"more"):         # same size other bytes / other size
            self.pck.write_bytes(content)
            before = tree(self.ctb_dir)
            with self.assertRaises(LibraryError) as c:
                installer.install(g, confirm_build=True)                  # no «install anyway» for this kind
            self.assertEqual(c.exception.code, "wrong_build")
            self.assertIn("24996315", c.exception.ar)
            self.assertEqual(tree(self.ctb_dir), before)
            self.assertIsNone(installer.load_journal("click-the-button"))
        self.assertEqual(installer.status(g)["state"], "wrong_build")
        self.assertFalse(server.precheck(g)["ready"])

    def test_already_built_by_its_own_installer(self):
        self.pck.write_bytes(self.target)
        (self.ctb_dir / "Fake.pck.arabic-backup").write_bytes(self.orig)
        g = self.game("click-the-button")
        self.assertEqual(installer.status(g)["state"], "elsewhere")
        before = tree(self.ctb_dir)
        with self.assertRaises(LibraryError) as c:
            installer.install(g)
        self.assertEqual(c.exception.code, "elsewhere")
        self.assertEqual(tree(self.ctb_dir), before)

    def test_game_or_steam_running_is_refused(self):
        g = self.game("click-the-button")
        before = tree(self.ctb_dir)
        for exe, code in (("fakectb.exe", "game_running"), ("steam.exe", "steam_running")):
            self.running(exe)
            with self.assertRaises(LibraryError) as c:
                installer.install(g)
            self.assertEqual(c.exception.code, code)
            self.assertEqual(tree(self.ctb_dir), before)

    def test_bad_hash_and_a_patch_that_does_not_match_are_refused(self):
        e = self.ctb_entry()
        e["oneclick"]["sha256"] = "1" * 64
        self.replace(e)
        before = tree(self.ctb_dir)
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game("click-the-button"))
        self.assertEqual(c.exception.code, "sha256")
        other_patch, other_target = make_patch(self.orig, [], [("C", 0, 10)])
        self.replace(self.ctb_entry(patch=other_patch))           # the zip checks, its patch is not the catalog's
        with self.assertRaises(LibraryError) as c:
            installer.install(self.game("click-the-button"))
        self.assertEqual(c.exception.code, "bad_patch")
        self.assertEqual(tree(self.ctb_dir), before)

    def test_steam_put_the_original_back_and_a_new_build(self):
        g = self.game("click-the-button")
        installer.install(g)
        self.pck.write_bytes(self.orig)                            # Steam «verify integrity»
        self.assertEqual(installer.status(g)["state"], "reverted")
        self.assertTrue(installer.reinstall(g)["ok"])              # remove + build again
        self.assertEqual(self.pck.read_bytes(), self.target)
        self.pck.write_bytes(b"a new build of the game")           # a game update replaced it
        r = installer.remove("click-the-button")
        self.assertEqual((r["ok"], r["kept"]), (True, ["Fake.pck"]))
        self.assertEqual(self.pck.read_bytes(), b"a new build of the game", "never written over")

    def test_crash_after_the_journal_rolls_back(self):
        before = tree(self.ctb_dir)

        class Crash(BaseException):
            pass

        def boom(n):
            raise Crash()
        installer._after_file = boom
        with self.assertRaises(Crash):
            installer.install(self.game("click-the-button"))
        installer._after_file = None
        self.assertEqual(self.pck.read_bytes(), self.target)
        self.assertTrue(installer.recover_all()[0]["ok"])
        self.assertEqual(tree(self.ctb_dir), before)

    def test_precheck_hashes_the_game_file(self):
        server.STATE.__init__()
        r = server.precheck(self.game("click-the-button"))
        self.assertTrue(r["ready"], r)
        self.assertIn("24996315", next(c for c in r["checks"] if c["key"] == "build")["text_ar"])


class OldLibraryReadsTheNewCatalog(OneClickCase):
    """Proof for players on 1.3.1: its own catalog code (from the git tag) keeps the two entries as page entries.
    Skipped where the tag is not fetched (a shallow CI checkout)."""

    def old_package(self) -> Path:
        dst = Path(tempfile.mkdtemp(prefix="arrabha-131-"))
        self.addCleanup(shutil.rmtree, dst, True)
        try:
            names = subprocess.run(["git", "-C", str(REPO), "ls-tree", "--name-only", "v1.3.1", "arrabha_library/"],
                                   capture_output=True, text=True, check=True).stdout.split()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git tag v1.3.1 is not available here")
        for n in names:
            if n.endswith(".py"):
                b = subprocess.run(["git", "-C", str(REPO), "show", f"v1.3.1:{n}"], capture_output=True, check=True).stdout
                (dst / n).parent.mkdir(parents=True, exist_ok=True)
                (dst / n).write_bytes(b)
        return dst

    def run_old(self, catalog_path: Path) -> dict:
        code = ("import json,sys; sys.path.insert(0, sys.argv[1]); from arrabha_library import VERSION, catalog; "
                "d=json.load(open(sys.argv[2],encoding='utf-8')); g,s=catalog.parse(d,'url'); "
                "print(json.dumps({'v':VERSION,'games':{x['id']:x['install'] for x in g},'skipped':s}))")
        env = dict(os.environ, ARRABHA_LIBRARY_HOME=str(self.root / "home131"))
        r = subprocess.run([sys.executable, "-c", code, str(self.old_package()), str(catalog_path)],
                           capture_output=True, text=True, env=env, cwd=str(self.root), check=True)
        return json.loads(r.stdout)

    def test_old_parser_keeps_them_page_entries(self):
        raw = json.loads((self.root / "cat" / "catalog.json").read_text(encoding="utf-8"))
        for g in raw["games"]:                     # as on the site: https links only (the old app reads it as 'url')
            g.pop("zip_url", None)
            if "oneclick" in g:
                g["oneclick"]["zip_url"] = "https://fastkiwi.app/game-localizations/x/file.zip"
        raw["games"] = [g for g in raw["games"] if g["id"] != "fake-game"]
        p = self.root / "new-catalog.json"
        p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        out = self.run_old(p)
        self.assertEqual(out["v"], "1.3.1")
        self.assertEqual(out["games"], {"prison-architect": "page", "click-the-button": "page"})
        self.assertEqual(out["skipped"], [])
        site = os.environ.get("ARRABHA_SITE_CATALOG")        # the real site branch's file, when given (a local check)
        if site:
            out = self.run_old(Path(site))
            self.assertEqual(out["skipped"], [])
            self.assertEqual((out["games"]["prison-architect"], out["games"]["click-the-button"]), ("page", "page"))
            self.assertEqual(out["games"]["cat-mail-co"], "copy")


SETUP = b"MZ fake installer, never run"
DL = "https://github.com/sarmadiq9090-coder/arrabha-library/releases/download/v9.0.0/ArrabhaLibrary-Setup-9.0.0.exe"


class AppUpdateButton(LibCase):
    """«تحديث البرنامج» against a fake release feed (the catalog's "library" notice): newer, same, older, bad hash,
    offline. The installer is never really started (start_installer is patched)."""

    def feed(self, version, **kw):
        lib = {"version": version, "url": "https://fastkiwi.app/arrabha-library/ar/", "sha256": sha(SETUP),
               "download": DL.replace("9.0.0", version), "size": len(SETUP), "changes_ar": ["شيء جديد"]}
        lib.update(kw)
        self.write_catalog({"library": lib})
        server.STATE.__init__()

    def fetch(self, body):
        def f(url, dest, cap, sha256):
            self.assertTrue(url.startswith("https://github.com/sarmadiq9090-coder/arrabha-library/releases/download/"))
            Path(dest).write_bytes(body)
            return Path(dest)
        return f

    def test_newer_same_older(self):
        self.feed("9.0.0")
        r = server.api_post("/api/app-check", {})
        self.assertEqual((r["ok"], r["latest"], r["version"], r["can_run"]), (True, False, "9.0.0", True))
        self.assertEqual(r["message_ar"], "يوجد إصدار جديد 9.0.0.")
        for v in (VERSION, "1.0.0"):
            self.feed(v)
            r = server.api_post("/api/app-check", {})
            self.assertEqual((r["ok"], r["latest"]), (True, True), v)
            self.assertEqual(r["message_ar"], f"لديك أحدث إصدار ({VERSION}).")

    def test_offline_changes_nothing(self):
        self.feed("9.0.0")
        (self.root / "cat" / "catalog.json").unlink()
        server.STATE.__init__()
        r = server.api_post("/api/app-check", {})
        self.assertEqual((r["ok"], r["code"], r["message_ar"]), (False, "network", selfupdate.OFFLINE_AR))
        self.assertFalse(selfupdate.folder().exists())
        self.assertEqual(selfupdate.check({"origin": "cache", "error_ar": "", "library": None})["ok"], False)

    def test_one_press_downloads_checks_and_starts_the_official_installer(self):
        self.feed("9.0.0")
        lib = server.api_post("/api/app-check", {})["library"]
        started = []
        with mock.patch.object(selfupdate.net, "fetch_file", side_effect=self.fetch(SETUP)), \
                mock.patch.object(server, "_job", side_effect=lambda kind, gid, fn: fn()), \
                mock.patch.object(selfupdate, "start_installer", side_effect=started.append), \
                mock.patch.object(server.threading, "Timer") as quit_timer:
            self.assertTrue(server.api_post("/api/app-update", {})["can_run"])
            self.assertTrue(server.api_post("/api/app-update-run", {})["started"])
        self.assertEqual(started, [selfupdate.target(lib)])
        quit_timer.assert_called_once()                            # the app closes itself right after

    def test_bad_hash_is_deleted_and_never_started(self):
        self.feed("9.0.0")
        with mock.patch.object(selfupdate.net, "fetch_file", side_effect=self.fetch(b"MZ another file")), \
                mock.patch.object(server, "_job", side_effect=lambda kind, gid, fn: fn()), \
                mock.patch.object(selfupdate, "start_installer", side_effect=AssertionError("must not run")):
            with self.assertRaises(LibraryError) as c:
                server.api_post("/api/app-update", {})
            self.assertEqual(c.exception.code, "sha256")
            self.assertEqual(c.exception.ar, selfupdate.BAD_AR)
            with self.assertRaises(LibraryError):
                server.api_post("/api/app-update-run", {})
        self.assertEqual(list(selfupdate.folder().glob("*.exe")), [])

    def test_cut_downloads_of_older_versions_are_removed(self):
        self.feed("9.0.0")
        selfupdate.folder().mkdir(parents=True)
        old = ["ArrabhaLibrary-Setup-8.0.0.exe", "ArrabhaLibrary-Setup-8.0.0.exe.part",
               "ArrabhaLibrary-Setup-8.0.0.exe.part.json"]
        for n in old:
            (selfupdate.folder() / n).write_bytes(b"left by an older cut download")
        with mock.patch.object(selfupdate.net, "fetch_file", side_effect=self.fetch(SETUP)), \
                mock.patch.object(server, "_job", side_effect=lambda kind, gid, fn: fn()):
            server.api_post("/api/app-update", {})
        self.assertEqual(sorted(p.name for p in selfupdate.folder().iterdir()), ["ArrabhaLibrary-Setup-9.0.0.exe"])

    def test_only_the_official_release_is_started(self):
        for dl, runs in ((DL, True), (DL.replace("/v9.0.0/", "/v8.0.0/"), False),
                         (DL.replace("sarmadiq9090-coder/arrabha-library", "sarmadiq9090-coder/other"), False),
                         ("https://fastkiwi.app/ArrabhaLibrary-Setup-9.0.0.exe", False)):
            lib = catalog.library_notice({"library": {"version": "9.0.0", "url": "https://fastkiwi.app/",
                                                      "sha256": sha(SETUP), "download": dl, "size": len(SETUP)}}, "1.0.0")
            self.assertEqual(selfupdate.can_run(lib), runs, dl)
        with mock.patch.object(catalog, "PUBLISHER_PUBKEYS", (base64.b64encode(bytes(32)).decode(),)):
            self.assertFalse(selfupdate.can_run(dict(lib, download=DL, signed=False)), "with a key: signed only")

    def test_footer_button_and_settings(self):
        html = (REPO / "arrabha_library" / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="appcheck"', html)
        self.assertIn("تحديث البرنامج", html)
        js = (REPO / "arrabha_library" / "web" / "screens.js").read_text(encoding="utf-8")
        for t in ("/api/app-check", "/api/app-update-run", "appClosing()"):
            self.assertIn(t, js)
        # the check's dialog says what will happen: started for the player only when can_run, else its folder opened
        say = js[js.index("async function appCheck"):js.index("function appClosing")]
        self.assertIn("r.can_run ?", say)
        self.assertIn("ثم نفتح مجلده لتشغّل مثبّته بنفسك", say)


if __name__ == "__main__":
    unittest.main()
