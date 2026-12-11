"""Library services: «قريباً» (upcoming), «حدّث تعريباتي وحدك» (auto-update), «حالة العربية في ألعابي», a cover from
the game's own icon, the modern folder picker, taskbar progress and the window that remembers its place. Never a
real game, a real Steam, the real registry or the network."""
from __future__ import annotations

import io
import json
import sys
import time
from pathlib import Path
from unittest import mock

from arrabha_library import autoupdate, catalog, installer, jobs, langs, news, popular, server, settings
from arrabha_library.common import LibraryError
from fixtures import APPID, APPID2, NOT_RUNNING, V1, V2, LibCase

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import check_catalog  # noqa: E402

UP = {"id": "soon-game", "name_ar": "لعبة قادمة", "name_en": "Soon Game", "store": "steam", "appid": APPID,
      "note_ar": "نصف النصوص جاهز.", "expected": "2027-02"}


class Upcoming(LibCase):
    def setUp(self):
        super().setUp()
        server.STATE.__init__()

    def test_parse_keeps_only_known_fields_and_skips_bad_items(self):
        data = {"version": 1, "games": [], "upcoming": [
            dict(UP, zip_url="https://github.com/x/y/releases/download/t/f.zip", sha256="0" * 64),   # never kept
            {"id": "Bad Id", "name_ar": "x", "name_en": "x", "store": "steam", "appid": "1"},
            {"id": "no-appid", "name_ar": "x", "name_en": "x", "store": "steam"},
            dict(UP, id="bad-date", expected="soon"),
            dict(UP),                                                           # duplicate id
            {"id": "gog-one", "name_ar": "س", "name_en": "G", "store": "gog", "gog_id": "123"},
            "not an object"]}
        items, skipped = catalog.parse_upcoming(data)
        self.assertEqual([x["id"] for x in items], ["soon-game", "gog-one"])
        self.assertNotIn("zip_url", items[0])
        self.assertEqual(set(items[0]), {"id", "name_ar", "name_en", "store", "appid", "note_ar", "expected",
                                         "epic_app", "gog_id"})
        self.assertEqual([s["reason"] for s in skipped],
                         ["bad id", "bad appid", "expected must be YYYY-MM or YYYY-MM-DD", "duplicate id",
                          "not an object"])
        self.assertEqual(catalog.parse_upcoming({"upcoming": {"x": 1}})[0], [])
        self.assertEqual(catalog.parse_upcoming({}), ([], []))

    def test_old_parse_ignores_it_and_a_real_entry_drops_it(self):
        self.write_catalog({"upcoming": [UP, dict(UP, id="fake-game")]})
        cat = catalog.load()
        self.assertEqual(cat["error_ar"], "")
        self.assertEqual([g["id"] for g in cat["games"]], ["fake-game"])      # games exactly as before
        self.assertEqual([u["id"] for u in cat["upcoming"]], ["soon-game"])   # the published one is not «قريباً»
        raw = json.loads((self.root / "cat" / "catalog.json").read_text(encoding="utf-8"))
        games, skipped = catalog.parse(raw, "file", self.root / "cat")       # what an older app does
        self.assertEqual(([g["id"] for g in games], skipped), (["fake-game"], []))
        self.assertEqual(catalog.load(str(self.root / "missing.json"))["upcoming"], [])

    def test_api_owned_followed_then_told_when_published(self):
        other = dict(UP, id="not-here", name_en="Elsewhere", appid="123")
        self.write_catalog({"upcoming": [other, UP]})
        r = server.api_post("/api/upcoming", {})
        self.assertEqual([(u["id"], u["owned"], u["followed"]) for u in r["upcoming"]],
                         [("soon-game", True, False), ("not-here", False, False)])    # owned first
        r = server.api_post("/api/follow", {"upcoming": "soon-game", "on": True})
        self.assertEqual(r["followed_ids"], ["soon-game"])
        self.assertTrue(server.api_post("/api/upcoming", {})["upcoming"][0]["followed"])
        with self.assertRaises(LibraryError) as c:
            server.api_post("/api/follow", {"upcoming": "nope", "on": True})
        self.assertEqual(c.exception.code, "unknown_upcoming")
        # published under the same id but another name: told once, by id, in the banner
        self.games.append(self.entry("soon-game", "555", "1", "soon.zip", {"a.txt": b"x"}, name_en="Soon Game: Remastered",
                                     removal={"delete": ["a.txt"], "dirs": [], "restore": []}))
        self.write_catalog({"upcoming": [other, UP]})
        cat = catalog.load()
        self.assertEqual([u["id"] for u in cat["upcoming"]], ["not-here"])
        news.open_app(cat["games"])
        self.assertEqual([(x["id"], x["kind"]) for x in news.pending()], [("soon-game", "followed")])
        self.assertEqual(popular.followed_ids(), [])
        self.assertEqual(popular.arrived(cat["games"]), [])                   # said once

    def test_unfollow_also_forgets_the_name(self):
        self.write_catalog({"upcoming": [UP]})
        popular.follow("soon game", True)                                     # followed earlier from «الأكثر طلباً»
        self.assertTrue(server.api_post("/api/upcoming", {})["upcoming"][0]["followed"])
        server.api_post("/api/follow", {"upcoming": "soon-game", "on": False})
        self.assertEqual((popular.followed(), popular.followed_ids()), ([], []))

    def test_background_check_notifies(self):
        settings.update(followed_ids=["fake-game"], last_background="")
        with mock.patch.object(news, "notify", return_value=True) as n:
            r = news.run_background()
        self.assertIn(("fake-game", "followed"), [(x["id"], x["kind"]) for x in r["items"]])
        self.assertIn("صار معرّباً ما طلبتَ", n.call_args[0][1])

    def test_check_catalog_fails_on_a_bad_item(self):
        self.write_catalog({"upcoming": [UP, dict(UP, id="x", store="steam", appid="")]})
        out = io.StringIO()
        rc = check_catalog.run(self.root / "cat" / "catalog.json", base_dir=self.root / "cat", out=out)
        self.assertEqual(rc, 1, out.getvalue())
        self.assertIn("upcoming skipped by the app: bad appid", out.getvalue())
        self.write_catalog({"upcoming": [UP]})
        out = io.StringIO()
        self.assertEqual(check_catalog.run(self.root / "cat" / "catalog.json", base_dir=self.root / "cat", out=out), 0,
                         out.getvalue())
        self.assertIn("1 upcoming", out.getvalue())


class AutoUpdate(LibCase):
    def setUp(self):
        super().setUp()
        server.STATE.__init__()
        installer.install(self.game())
        self.games[0] = self.entry("fake-game", APPID, "100", "pkg2.zip", V2, version="2.0")
        self.write_catalog()
        settings.update(auto_update=True)

    def run_auto(self):
        return autoupdate.run(catalog.load()["games"])

    def test_off_by_default_and_off_does_nothing(self):
        self.assertFalse(settings.DEFAULTS["auto_update"])
        settings.update(auto_update=False)
        self.assertEqual(self.run_auto(), {"updated": [], "failed": [], "later": []})
        self.assertEqual(installer.load_journal("fake-game")["version"], "1.0")

    def test_updates_once_then_rollback_still_works(self):
        r = self.run_auto()
        self.assertEqual([(x["id"], x["kind"], x["version"]) for x in r["updated"]], [("fake-game", "auto_updated", "2.0")])
        self.assertEqual(installer.load_journal("fake-game")["version"], "2.0")
        self.assertEqual((self.game_dir / "Data" / "strings.txt").read_bytes(), V2["Data/strings.txt"])
        self.assertEqual(self.run_auto()["updated"], [])                       # up to date: nothing to do
        r = installer.rollback_version(self.game())                             # «ارجع للنسخة السابقة», offline
        self.assertTrue(r["ok"], r)
        self.assertEqual(installer.load_journal("fake-game")["version"], "1.0")
        self.assertEqual((self.game_dir / "Data" / "strings.txt").read_bytes(), V1["Data/strings.txt"])
        self.assertEqual(self.run_auto()["updated"], [], "the version rolled back from is never re-applied by itself")

    def test_a_failure_is_tried_once_per_version_and_shown(self):
        self.games[0]["sha256"] = "0" * 64                                     # the download will not verify
        self.write_catalog()
        r = self.run_auto()
        self.assertEqual([x["kind"] for x in r["failed"]], ["auto_update_failed"])
        self.assertIn("البصمة", r["failed"][0]["message_ar"])
        self.assertEqual(installer.load_journal("fake-game")["version"], "1.0")   # the installed version untouched
        self.assertEqual(self.run_auto(), {"updated": [], "failed": [], "later": []})   # never a loop
        games = catalog.load()["games"]
        self.assertEqual(list(autoupdate.failures(games)), ["fake-game"])
        st = server.api_state()
        self.assertEqual([x["id"] for x in st["auto_failed"]], ["fake-game"])
        self.games[0] = self.entry("fake-game", APPID, "100", "pkg3.zip", V2, version="2.1")   # a fixed release
        self.write_catalog()
        self.assertEqual(autoupdate.failures(catalog.load()["games"]), {})
        self.assertEqual([x["version"] for x in self.run_auto()["updated"]], ["2.1"])

    def test_not_now_when_the_game_runs_then_later(self):
        self.tasks = '"fakegame.exe","1","Console","1","1 K"\n'
        r = self.run_auto()
        self.assertEqual((r["updated"], r["later"]), ([], ["fake-game"]))
        self.assertEqual(settings.load()["auto_tried"] or {}, {})              # the one attempt is still unused
        self.tasks = '"steam.exe","1","Console","1","1 K"\n'                      # Steam open, no appmanifest state
        self.assertEqual(self.run_auto()["later"], ["fake-game"])
        self.tasks = NOT_RUNNING
        with mock.patch.object(autoupdate, "_space_ok", return_value=False):
            self.assertEqual(self.run_auto()["later"], ["fake-game"])
        self.assertEqual(len(self.run_auto()["updated"]), 1)

    def test_skips_what_a_manual_update_would_ask_about(self):
        cases = [dict(tested_builds=["999"]),                                   # not tested on this build
                 dict(signed=False)]                                            # unsigned while keys are in use
        for extra in cases:
            g = dict(catalog.load()["games"][0], **extra)
            self.assertEqual(autoupdate.due([g]), [], extra)
        installer.disable("fake-game")                                          # turned off by the player
        self.assertEqual(autoupdate.due(catalog.load()["games"]), [])

    def test_background_check_one_notification_and_no_plain_update_item(self):
        settings.update(last_background="")
        with mock.patch.object(news, "notify", return_value=True) as n:
            r = news.run_background()
        self.assertEqual([(x["id"], x["kind"]) for x in r["items"]], [("fake-game", "auto_updated")])
        self.assertEqual(n.call_count, 1)
        self.assertIn("حدّثنا تلقائياً تعريب", n.call_args[0][1])
        self.assertEqual([x["kind"] for x in news.pending()], ["auto_updated"])

    def test_in_app_tick_runs_a_job_only_from_a_fresh_catalog(self):
        server.STATE.cat = dict(catalog.load(), stale=True)                   # the saved copy shown at first paint
        self.assertFalse(server.auto_update_tick())
        server.STATE.cat = None
        server.STATE.catalog()
        with mock.patch.object(news, "notify", return_value=True):
            self.assertTrue(server.auto_update_tick())
            j = jobs.busy()
            self.assertEqual(j.kind, "auto-update")
            for _ in range(400):
                if j.state != "running":
                    break
                time.sleep(0.02)
        self.assertEqual(j.state, "done", j.result)
        self.assertEqual(j.result["updated"], ["fake-game"])
        self.assertEqual([x["kind"] for x in news.pending()], ["auto_updated"])
        self.assertFalse(server.auto_update_tick())                             # nothing due any more


def appdetails(appid: str, langs_html: str | None, success: bool = True) -> bytes:
    data = {"type": "game", "name": "x", "header_image": "https://shared.akamai.steamstatic.com/h.jpg"}
    if langs_html is not None:
        data["supported_languages"] = langs_html
    return json.dumps({appid: {"success": success, "data": data} if success else {"success": False}}).encode()


class ArabicStatus(LibCase):
    def setUp(self):
        super().setUp()
        server.STATE.__init__()
        self.make_game(APPID2, "OtherGame", "7")
        self.make_game("999000333", "ThirdGame", "7")
        self.make_game("228980", "Steamworks Shared", "1")                       # a redistributable, not a game
        (self.root / "epic").mkdir()
        epic_dir = self.root / "epicgames" / "EpicOne"
        epic_dir.mkdir(parents=True)
        (self.root / "epic" / "a.item").write_text(json.dumps({"AppName": "Epic.One", "DisplayName": "Epic One",
                                                               "InstallLocation": str(epic_dir)}), encoding="utf-8")

    def status(self):
        return server.api_post("/api/arabic-status", {})

    def test_known_now_then_filled_in_from_the_store(self):
        r = self.status()
        by = {g["key"]: g for g in r["games"]}
        self.assertEqual(set(by), {f"steam-{APPID}", f"steam-{APPID2}", "steam-999000333",
                                   next(k for k in by if k.startswith("epic-epic-one-"))})
        self.assertEqual((by[f"steam-{APPID}"]["arabic"], by[f"steam-{APPID}"]["id"]), ("ours", "fake-game"))
        self.assertEqual(by[f"steam-{APPID2}"]["arabic"], "unknown")
        self.assertEqual(r["pending"], 2)                                         # the two Steam games not in the catalog
        self.assertNotIn("dir", by[f"steam-{APPID2}"])                            # no folder ever reaches the page
        answers = {APPID2: appdetails(APPID2, "English<strong>*</strong>, Arabic<strong>*</strong><br><strong>*</strong>"
                                      "languages with full audio support"),
                   "999000333": appdetails("999000333", "English, French<br>")}
        sleeps = []
        with mock.patch.object(langs, "fetch", side_effect=lambda a: answers[a]):
            while langs.work(sleep=sleeps.append):
                pass
        self.assertTrue(sleeps and all(s <= langs.MIN_GAP_S for s in sleeps))    # paced
        r = self.status()
        by = {g["key"]: g for g in r["games"]}
        self.assertEqual((by[f"steam-{APPID2}"]["arabic"], by[f"steam-{APPID2}"]["audio"]), ("official", True))
        self.assertEqual(by["steam-999000333"]["arabic"], "none")                  # «اطلب تعريبها»
        self.assertEqual(r["pending"], 0)
        self.assertEqual(r["games"][0]["key"], "steam-999000333")                 # no Arabic first
        self.assertEqual(r["counts"], {"none": 1, "unknown": 1, "official": 1, "ours": 1})

    def test_parse_forms(self):
        self.assertEqual(langs.parse(appdetails("1", "Arabic, English"), "1"), "text")
        self.assertEqual(langs.parse(appdetails("1", "English<strong>*</strong>, Arabic<br>"), "1"), "text")
        self.assertEqual(langs.parse(appdetails("1", "English, Arabic<strong>*</strong>"), "1"), "audio")
        self.assertEqual(langs.parse(appdetails("1", "English, Arabicish"), "1"), "none")
        self.assertEqual(langs.parse(appdetails("1", None), "1"), "none")
        self.assertEqual(langs.parse(appdetails("1", None, success=False), "1"), "na")
        with self.assertRaises(ValueError):
            langs.parse(b'{"2": {}}', "1")

    def test_off_means_no_lookup_but_the_cache_still_answers(self):
        langs._save(APPID2, "text", time.time())
        server.api_post("/api/settings", {"lang_lookup": False})
        r = self.status()
        self.assertEqual((r["lookup"], r["pending"]), (False, 0))
        self.assertEqual(next(g for g in r["games"] if g["key"] == f"steam-{APPID2}")["arabic"], "official")
        self.assertEqual(langs.pending(), 0)

    def test_stale_answers_are_asked_again_and_429_pauses(self):
        langs._save(APPID2, "none", time.time() - langs.TTL_S - 5)
        self.assertEqual(self.status()["pending"], 2)
        err = LibraryError("x", "http", "429")
        with mock.patch.object(langs, "fetch", side_effect=err) as f:
            self.assertFalse(langs.work(sleep=lambda s: None))
            self.assertEqual(f.call_count, 1)
            self.assertEqual(langs.pending(), 0)                                   # the queue is dropped
            self.status()
            self.assertFalse(langs.work(sleep=lambda s: None))                    # still paused: nothing sent
            self.assertEqual(f.call_count, 1)

    def test_offline_answer_is_not_cached(self):
        self.status()
        with mock.patch.object(langs, "fetch", side_effect=LibraryError("x", "network")):
            while langs.work(sleep=lambda s: None):
                pass
        self.assertEqual(langs.known([APPID2, "999000333"]), {})
        self.assertEqual(self.status()["pending"], 2)

    def test_hourly_cap(self):
        with mock.patch.object(langs, "MAX_PER_HOUR", 1), \
                mock.patch.object(langs, "fetch", side_effect=lambda a: appdetails(a, "English")):
            self.status()
            while langs.work(sleep=lambda s: None):
                pass
        self.assertEqual(len(langs.known([APPID2, "999000333"])), 1)
