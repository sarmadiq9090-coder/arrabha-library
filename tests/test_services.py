"""Library services: «قريباً» (upcoming), «حدّث تعريباتي وحدك» (auto-update), «حالة العربية في ألعابي», a cover from
the game's own icon, the modern folder picker, taskbar progress and the window that remembers its place. Never a
real game, a real Steam, the real registry or the network."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from unittest import mock

from arrabha_library import catalog, news, popular, server, settings
from arrabha_library.common import LibraryError
from fixtures import APPID, LibCase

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
