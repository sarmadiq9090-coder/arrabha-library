"""1.2.1 fixes: «اختر مجلداً» refuses Game Pass / Microsoft Store folders, «الأكثر طلباً» names re-checked, star ratings
(«قيّم هذا التعريب», ratings.json from the site) and the release workflow's pins."""
import json
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

from arrabha_library import installer, linereports, popular, ratings, server, settings, stores
from arrabha_library.common import LibraryError
from fixtures import LibCase

ROOT = Path(__file__).resolve().parent.parent


class GamePassFolderRefused(LibCase):
    def gog_game(self):
        return dict(self.game(), store="gog", appid="")

    def fake_game_in(self, folder: Path) -> Path:
        (folder / "Data").mkdir(parents=True, exist_ok=True)
        (folder / "FakeGame.exe").write_bytes(b"MZ")
        (folder / "Data" / "strings.txt").write_bytes(b"strings")
        return folder

    def assert_refused(self, folder: Path):
        with self.assertRaises(LibraryError) as c:
            installer.set_folder(self.gog_game(), str(folder))
        self.assertEqual(c.exception.code, "gamepass")
        self.assertEqual(c.exception.ar, stores.GAMEPASS_AR)     # the same words as the automatic detection
        self.assertFalse(installer.paths_file().exists(), "nothing saved")

    def test_store_folders_any_case_any_depth(self):
        for i, name in enumerate(["XboxGames", "xboxgames", "XBOXGAMES", "ModifiableWindowsApps", "WindowsApps",
                                  "windowsapps"]):
            d = self.fake_game_in(self.root / f"d{i}" / name / "Fake Game" / "Content")
            self.assert_refused(d)
            self.assert_refused(d.parent)

    def test_dotted_and_relative_forms(self):
        d = self.fake_game_in(self.root / "e" / "XboxGames" / "Fake Game")
        (self.root / "e" / "x").mkdir()                     # so the .. form is a real folder on Linux too
        self.assert_refused(Path(str(self.root / "e" / "x" / ".." / "XboxGames" / "Fake Game")))
        self.assert_refused(d)

    def test_under_an_xbox_root_with_another_name(self):
        root = self.root / "MyStoreGames"
        with mock.patch.dict(os.environ, {"ARRABHA_XBOX_DIRS": str(root)}):
            self.assert_refused(self.fake_game_in(root / "Fake Game"))

    def test_ordinary_folder_still_accepted(self):
        d = self.fake_game_in(self.root / "Games" / "XboxGamesBackup" / "Fake Game")    # a look-alike name is fine
        self.assertTrue(installer.set_folder(self.gog_game(), str(d))["ok"])

    @unittest.skipUnless(sys.platform == "win32", "junctions are Windows only")
    def test_junction_into_store_folder(self):
        import _winapi
        target = self.fake_game_in(self.root / "f" / "XboxGames" / "Fake Game")
        link_parent = self.root / "Innocent"
        _winapi.CreateJunction(str(self.root / "f" / "XboxGames"), str(link_parent))
        leaf = self.root / "LeafLink"
        _winapi.CreateJunction(str(target), str(leaf))
        try:
            via = link_parent / "Fake Game"                 # the leaf is a plain folder; its parent is a junction
            self.assertTrue(via.is_dir() and target.is_dir())
            self.assert_refused(via)
            self.assert_refused(leaf)                       # the chosen folder itself is a junction into XboxGames
        finally:
            os.rmdir(link_parent)
            os.rmdir(leaf)

    def test_saved_folder_from_120_is_ignored(self):
        d = self.fake_game_in(self.root / "g" / "XboxGames" / "Fake Game")
        installer.paths_file().parent.mkdir(parents=True, exist_ok=True)
        installer.paths_file().write_text(json.dumps({"fake-game": str(d)}), encoding="utf-8")
        self.assertIsNone(installer.locate(self.gog_game()))
        self.assertEqual(installer.status(self.gog_game())["state"], "no_game")


class ReleaseWorkflowPins(unittest.TestCase):
    """The release workflow can only really be tried on GitHub (the PR run builds and tries the installer); these
    are the text-level guarantees."""
    def setUp(self):
        self.text = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

    def test_every_action_pinned_by_full_sha_with_tag_comment(self):
        uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)(.*)$", self.text, re.M)
        self.assertTrue(uses)
        for ref, rest in uses:
            self.assertRegex(ref, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$", ref)
            self.assertRegex(rest, r"#\s*v\d+\.\d+\.\d+", ref)

    def test_write_token_only_in_publish_and_never_on_pull_request(self):
        top = self.text.split("\njobs:", 1)[0]
        self.assertRegex(top, r"\npermissions:\n\s+contents: read")
        jobs = re.split(r"\n  (?=[a-z]+:\n)", self.text.split("\njobs:", 1)[1])
        writes = [j for j in jobs if "contents: write" in j]
        self.assertEqual(len(writes), 1)
        self.assertTrue(writes[0].startswith("publish:"))
        self.assertIn("github.event_name == 'workflow_dispatch'", writes[0])
        self.assertIn("needs: build", writes[0])
        self.assertNotIn("GH_TOKEN", jobs[1] if jobs[1].startswith("build:") else "")

    def test_inno_setup_pinned_by_version_and_sha256(self):
        self.assertNotIn("choco", self.text)
        self.assertIn("releases/download/is-6_7_4/innosetup-6.7.4.exe", self.text)
        self.assertRegex(self.text, r'\$want = "[0-9A-F]{64}"')
        self.assertIn("Get-FileHash $exe -Algorithm SHA256", self.text)

    def test_python_pin(self):
        src = (ROOT / "tools" / "build_installer.py").read_text(encoding="utf-8")
        m = re.search(r'python-(3\.12\.\d+)-embed-amd64\.zip",\s+"sha256": "([0-9a-f]{64})",\s+"url": "https://www\.python\.org/'
                      r'ftp/python/\1/python-\1-embed-amd64\.zip"', src)
        self.assertTrue(m, "embeddable Python pinned by version, sha256 and python.org URL")
        self.assertEqual(m.group(1), "3.12.10")


class PopularNamesRechecked(unittest.TestCase):
    def test_unsafe_names_never_shown(self):
        bad = ["@rate|cat-mail-co|1|5|great", "me@mail.com", "see www.x.com", "x.ru game", "https://t.me/x", "@handle",
               "game @someone", "call 07701234567", "+964 770 123 4567", "a\u202eb game", "zero\u200bwidth", "x", "12345",
               "!!!", "", None, 5, "y" * 81]
        good = ["Hades II", "GTA ٥", "Half-Life 2", "2064: Read Only Memories", "الأسطورة", "Mr. Sun", "Fallout 76"]
        data = {"updated": "2026-12-01", "requests": [{"name": n, "count": 3, "latest": "2026-12-01"} for n in bad + good]}
        self.assertEqual([r["name"] for r in popular.clean(data)["requests"]], sorted(good))
        for n in bad:
            self.assertEqual(popular.safe_name(n), "", repr(n))
        self.assertEqual(popular.safe_name("  Hades   II "), "Hades II")


SUMMARY = {"updated": "2026-12-09", "min_count": 3, "reasons": list(ratings.REASONS), "games": {
    "fake-game": {"count": 12, "average": 4.26, "reasons": {"great": 8, "errors": 0, "font": 3, "clipped": 0, "english": 1,
                                                             "update": 0}, "versions": {"1.0": {"count": 12, "average": 4.3}}},
    "two-only": {"count": 2, "average": 5, "reasons": {"great": 2}},
    "Bad Id": {"count": 9, "average": 3}, "high": {"count": 5, "average": 6}, "neg": {"count": 5, "average": 4,
                                                                                         "reasons": {"great": -1, "font": 99}},
    "boolish": {"count": True, "average": 4}}}


class Ratings(LibCase):
    def setUp(self):
        super().setUp()
        ratings._MEM.update(t=0.0, ok=False, data=None)
        server.STATE.__init__()

    def test_clean_strict(self):
        c = ratings.clean(SUMMARY)
        self.assertEqual(set(c), {"fake-game", "neg"})
        self.assertEqual(c["fake-game"], {"count": 12, "average": 4.3, "reasons": {"great": 8, "errors": 0, "font": 3,
                                                                                    "clipped": 0, "english": 1, "update": 0}})
        self.assertEqual(c["neg"]["reasons"], {})            # out-of-range counts dropped, the rating kept
        for junk in (None, [], {"games": []}, {"games": {"x": "y"}}):
            self.assertEqual(ratings.clean(junk), {})

    def test_load_cached_hourly_then_offline_copy(self):
        body = json.dumps(SUMMARY).encode()
        with mock.patch.object(ratings.net, "fetch_bytes", return_value=body) as fb:
            self.assertIn("fake-game", ratings.load(now=1000))
            ratings.load(now=1500)
            self.assertEqual(fb.call_count, 1)
            self.assertEqual(fb.call_args[0][0], "https://raw.githubusercontent.com/sarmadiq9090-coder/"
                                                 "sarmadiq9090-coder.github.io/game-data/data/ratings.json")
        ratings._MEM.update(t=0.0, ok=False, data=None)
        with mock.patch.object(ratings.net, "fetch_bytes", side_effect=LibraryError("x", "network")):
            self.assertIn("fake-game", ratings.load(now=9000))       # the disk copy
        (installer.home() / "ratings-cache.json").unlink()
        ratings._MEM.update(t=0.0, ok=False, data=None)
        with mock.patch.object(ratings.net, "fetch_bytes", return_value=b"<html>not json"):
            self.assertEqual(ratings.load(now=9000), {})              # hidden, never an error

    def test_card_shows_rating_and_rate_button_only_when_installed(self):
        server.STATE.ratings = ratings.clean(SUMMARY)
        card = server.api_state()["games"][0]
        self.assertEqual(card["rating"]["count"], 12)
        self.assertNotIn("can_rate", card)                             # not installed: no «قيّم هذا التعريب»
        installer.install(self.game())
        server.STATE.invalidate()
        card = server.api_state()["games"][0]
        self.assertTrue(card["can_rate"])
        self.assertFalse(card["rated"])
        opened = []
        with mock.patch.object(server, "open_external", side_effect=opened.append):
            r = server.api_post("/api/rate", {"id": "fake-game"})
        self.assertEqual(opened, ["https://fastkiwi.app/ar/games/rate/?id=fake-game&v=1.0"])
        self.assertEqual(r["url"], opened[0])
        self.assertEqual(settings.load()["rated"], {"fake-game": "1.0"})
        self.assertTrue(server.api_state()["games"][0]["rated"])          # «غيّر تقييمك»
        server.STATE.ratings = {}
        self.assertNotIn("rating", server.api_state()["games"][0])          # no ratings.json yet: hidden

    def test_rate_refused_when_not_installed_or_unsafe(self):
        with mock.patch.object(server, "open_external", side_effect=AssertionError("opened")):
            with self.assertRaises(LibraryError) as c:
                server.api_post("/api/rate", {"id": "fake-game"})
            self.assertEqual(c.exception.code, "not_installed")
        for gid, ver in (("fake-game", "1.0|5|great"), ("fake-game", "9" * 17), ("Bad", "1"), ("fake-game", "")):
            with self.assertRaises(LibraryError):
                ratings.rate_url(gid, ver)
        self.assertEqual(ratings.rate_url("a-b", "1.02"), "https://fastkiwi.app/ar/games/rate/?id=a-b&v=1.02")

    def test_rated_memory_is_capped(self):
        for i in range(ratings.MAX_RATED + 5):
            ratings.remember(f"g{i}", "1")
        r = ratings.rated()
        self.assertEqual(len(r), ratings.MAX_RATED)
        self.assertIn(f"g{ratings.MAX_RATED + 4}", r)


# ---------------------------------------------------------------- «بلّغ عن سطر خاطئ»
LINES = [["0123456789ab", "اضغط الزرّ الأحمر"], ["0123456789ac", "لا تضغط الزر"], ["0123456789ad", "انتهت اللعبة"],
         ["0123456789ae", "أُغلقت الأبواب"], ["BAD", "سطر بمعرّف خاطئ"], ["0123456789af"], "x", ["0123456789b0", ""]]
INDEX = {"kind": "arrabha-lines", "format": 1, "fields": ["id", "ar"], "lines": LINES}


class LineReports(LibCase):
    def setUp(self):
        super().setUp()
        from fixtures import APPID, V1
        files = dict(V1, **{linereports.INDEX_NAME: json.dumps(INDEX, ensure_ascii=False).encode("utf-8")})
        self.games = [self.entry("fake-game", APPID, "100", "pkg-lines.zip", files)]
        self.write_catalog()
        server.STATE.__init__()

    def test_reasons_are_the_sites_six_codes(self):
        self.assertEqual(linereports.REASONS, ("wrong", "english", "clipped", "broken", "names", "spelling"))
        self.assertEqual(set(linereports.REASON_AR), set(linereports.REASONS))
        cards = (ROOT / "arrabha_library" / "web" / "cards.js").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'\["(\w+)", "[^"]+"\]', cards[cards.index("LINE_REASONS"):cards.index("async function reportLine")]),
                         list(linereports.REASONS))

    def test_parse_is_strict(self):
        rows = linereports.parse(json.dumps(INDEX).encode())
        self.assertEqual([r[0] for r in rows], ["0123456789ab", "0123456789ac", "0123456789ad", "0123456789ae"])
        for junk in (b"", b"<html>", b"[]", json.dumps(dict(INDEX, kind="other")).encode(),
                     json.dumps(dict(INDEX, format=2)).encode(), json.dumps(dict(INDEX, lines={"a": 1})).encode()):
            self.assertEqual(linereports.parse(junk), [])
        three = linereports.parse(json.dumps(dict(INDEX, lines=[["0123456789ab", "عربي", "Arabic"]])).encode())
        self.assertEqual(three, [("0123456789ab", "عربي", "Arabic")])        # a future index with the source

    def test_search_folds_like_the_app_and_ranks_the_whole_phrase_first(self):
        from arrabha_library.common import fold
        rows = [(i, ar, en, fold(ar), fold(en)) for i, ar, en in linereports.parse(json.dumps(INDEX).encode())]
        hits, more = linereports.search(rows, "الزر")                   # the shadda in «الزرّ» is folded away
        self.assertEqual([h["l"] for h in hits], ["0123456789ac", "0123456789ab"])   # whole phrase, then shorter first
        self.assertFalse(more)
        self.assertEqual([h["l"] for h in linereports.search(rows, "اغلقت")[0]], ["0123456789ae"])   # hamza forms
        self.assertEqual([h["l"] for h in linereports.search(rows, "الأحمر اضغط")[0]], ["0123456789ab"])   # every word
        self.assertEqual(linereports.search(rows, "ا"), ([], False))                 # too short
        self.assertEqual(len(linereports.search(rows * 20, "الزر", limit=5)[0]), 5)
        self.assertTrue(linereports.search(rows * 20, "الزر", limit=5)[1])

    def test_only_an_installed_translation_with_its_own_index_offers_the_button(self):
        card = server.api_state()["games"][0]
        self.assertNotIn("can_report_line", card)                      # not installed
        with self.assertRaises(LibraryError) as c:
            server.api_post("/api/lines", {"id": "fake-game", "q": "الزر"})
        self.assertEqual(c.exception.code, "not_installed")
        installer.install(self.game())
        server.STATE.invalidate()
        self.assertTrue(server.api_state()["games"][0]["can_report_line"])
        r = server.api_post("/api/lines", {"id": "fake-game", "q": "الزر"})
        self.assertEqual([x["l"] for x in r["lines"]], ["0123456789ac", "0123456789ab"])
        self.assertEqual(r["count"], 4)
        # the file is not the one the journal recorded (changed by hand): ignored, no button
        j = installer.load_journal("fake-game")
        p = Path(j["game_dir"]) / linereports.INDEX_NAME
        p.write_text(json.dumps(dict(INDEX, lines=[["ffffffffffff", "مزوّر"]])), encoding="utf-8")
        linereports._CACHE.clear()
        with self.assertRaises(LibraryError) as c:
            server.api_post("/api/lines", {"id": "fake-game", "q": "مزوّر"})
        self.assertEqual(c.exception.code, "no_index")
        p.unlink()
        server.STATE.invalidate()
        self.assertNotIn("can_report_line", server.api_state()["games"][0])

    def test_old_translation_without_index_has_no_button(self):
        from fixtures import APPID, V1
        self.games = [self.entry("fake-game", APPID, "100", "pkg-old.zip", V1)]
        self.write_catalog()
        installer.install(self.game())
        server.STATE.invalidate()
        card = server.api_state()["games"][0]
        self.assertTrue(card["can_rate"])
        self.assertNotIn("can_report_line", card)

    def test_report_opens_the_site_with_ids_and_a_code_only(self):
        installer.install(self.game())
        opened = []
        with mock.patch.object(server, "open_external", side_effect=opened.append):
            r = server.api_post("/api/report_line", {"id": "fake-game", "line": "0123456789ad", "reason": "spelling"})
        self.assertEqual(opened, ["https://fastkiwi.app/ar/games/report-line/?id=fake-game&v=1.0&l=0123456789ad&r=spelling"])
        self.assertEqual(r["url"], opened[0])
        self.assertNotIn("انتهت", r["url"])                              # never the text
        with mock.patch.object(server, "open_external", side_effect=AssertionError("opened")):
            for line, reason, code in (("ffffffffffff", "wrong", "no_line"), ("0123456789ad", "great", "no_reason"),
                                       ("../x", "wrong", "no_line"), ("0123456789AD", "wrong", "no_line")):
                with self.assertRaises(LibraryError) as c:
                    server.api_post("/api/report_line", {"id": "fake-game", "line": line, "reason": reason})
                self.assertEqual(c.exception.code, code, (line, reason))
        for gid, ver, line, reason in (("fake-game", "1|x", "0123456789ad", "wrong"), ("Bad", "1", "0123456789ad", "wrong"),
                                       ("fake-game", "1", "0123456789ad", "<b>"), ("fake-game", "1", "0123456789a", "wrong")):
            with self.assertRaises(LibraryError):
                linereports.report_url(gid, ver, line, reason)

    def test_the_index_goes_with_the_translation(self):
        installer.install(self.game())
        j = installer.load_journal("fake-game")
        self.assertIn(linereports.INDEX_NAME, j["added"])
        installer.disable("fake-game")
        self.assertTrue(linereports.available("fake-game"))              # disabled: read from the stash
        installer.enable("fake-game")
        installer.remove("fake-game")
        self.assertFalse((Path(j["game_dir"]) / linereports.INDEX_NAME).exists())
        self.assertFalse(linereports.available("fake-game"))
