import json
import os
import time
import unittest
from unittest import mock

from fixtures import LibCase

from arrabha_library import catalog, counts, net
from arrabha_library.common import LibraryError, fold


class Catalog(LibCase):
    def test_valid_and_skipped(self):
        self.games.append({"id": "Bad Id", "name_ar": "x"})
        self.games.append(dict(self.games[0], id="page-only", install="page"))
        self.games.append(dict(self.games[0], id="badrem", removal={"delete": ["../x"]}))
        self.games.append(dict(self.games[0], id="badshot", shots=[{"before": "https://evil.example/a.png",
                                                                    "after": "https://fastkiwi.app/b.png"}]))
        self.write_catalog()
        cat = catalog.load()
        self.assertEqual([g["id"] for g in cat["games"]], ["fake-game", "page-only"])
        self.assertEqual({s["reason"] for s in cat["skipped"]} >= {"bad id", "bad removal.delete"}, True)

    def test_newer_catalog_refused(self):
        self.write_catalog({"version": 2})
        cat = catalog.load()
        self.assertEqual(cat["games"], [])
        self.assertIn("أحدث", cat["error_ar"])

    @mock.patch.object(catalog, "CATALOG_PUBKEYS", ())     # an unsigned network catalog: the no-key behaviour
    def test_network_then_cache(self):
        data = {"version": 1, "games": self.games[:0] + [dict(self.games[0], zip_url="https://github.com/o/r/releases/download/v1/a.zip")]}
        data["games"][0].pop("zip_local", None)
        with mock.patch.object(net, "fetch_bytes", return_value=json.dumps(data).encode()):
            cat = catalog.load("https://fastkiwi.app/data/arabic-games.json")
        self.assertEqual((cat["origin"], len(cat["games"])), ("url", 1))
        with mock.patch.object(net, "fetch_bytes", side_effect=LibraryError("لا اتصال", "network")):
            cat = catalog.load("https://fastkiwi.app/data/arabic-games.json")
        self.assertEqual((cat["origin"], len(cat["games"])), ("cache", 1))
        self.assertIn("آخر نسخة محفوظة", cat["warning_ar"])
        self.assertTrue(cat["updated"])
        self.assertEqual(catalog.load_cached("https://fastkiwi.app/data/arabic-games.json")["origin"], "cache")
        # a cached (network) catalog never accepts a local zip path
        bad = {"version": 1, "games": [dict(self.games[0])]}
        self.assertEqual(catalog.parse(bad, "cache")[0], [])

    def test_library_notice(self):
        self.write_catalog({"library": {"version": "9.0.0", "url": "https://fastkiwi.app/downloads/"}})
        self.assertEqual(catalog.load()["library"]["version"], "9.0.0")
        self.write_catalog({"library": {"version": "0.1.0", "url": "https://fastkiwi.app/downloads/"}})
        self.assertIsNone(catalog.load()["library"])
        self.write_catalog({"library": {"version": "9.0.0", "url": "https://evil.example/"}})
        self.assertIsNone(catalog.load()["library"])

    def test_search_folding(self):
        g = {"name_ar": "شركة البريد للقطط", "name_en": "Cat Mail Co.", "id": "cat-mail-co"}
        for q in ("cat mail", "CAT", "البريد", "شَرِكَة", "mail co."):
            self.assertTrue(catalog.matches(g, q), q)
        self.assertFalse(catalog.matches(g, "dog"))
        self.assertEqual(fold("أإآ ئؤ ى ة"), "ااا يو ي ه")

    def test_report_url_has_no_private_data(self):
        g = self.game()
        url = catalog.report_url(g, {"version": "1.0", "build_id": "100", "game_dir": str(self.game_dir)})
        self.assertTrue(url.startswith(catalog.DEFAULT_REPORT_URL + "?title="))
        from urllib.parse import unquote
        text = unquote(url)
        self.assertIn("fake-game", text)
        self.assertIn("النص الخاطئ", text)
        self.assertIn("build_id: 100", text)
        for private in (str(self.root), os.environ.get("USERNAME", "zz-no-user"), "\\", "C:"):
            self.assertNotIn(private, text)


class Counts(LibCase):
    URL = "https://github.com/owner/repo/releases/download/v1.0/cat-mail-ar.zip"

    def test_parse(self):
        self.assertEqual(counts.release_of(self.URL), ("owner", "repo", "v1.0", "cat-mail-ar.zip"))
        self.assertIsNone(counts.release_of("https://fastkiwi.app/x.zip"))
        self.assertIsNone(counts.release_of("https://github.com/owner/repo/archive/v1.zip"))
        self.assertIsNone(counts.release_of("pkg.zip"))

    def test_cache_and_hide_on_error(self):
        reply = {"assets": [{"name": "other.zip", "download_count": 1}, {"name": "cat-mail-ar.zip", "download_count": 42}]}
        with mock.patch.object(counts, "_fetch", return_value=reply) as f:
            self.assertEqual(counts.count(self.URL, now=1000), 42)
            self.assertEqual(counts.count(self.URL, now=1000 + 3600), 42)       # cached
            self.assertEqual(f.call_count, 1)
            f.assert_called_with("owner", "repo", "v1.0")
        with mock.patch.object(counts, "_fetch", side_effect=LibraryError("rate", "http", "403")):
            self.assertIsNone(counts.count(self.URL, now=1000 + 25 * 3600))   # expired + error: hidden
        self.assertIsNone(counts.count("https://fastkiwi.app/a.zip"))

    def test_api_host_only_for_counts(self):
        self.assertFalse(net.allowed_url("https://api.github.com/repos/o/r"))
        self.assertTrue(net.allowed_url("https://api.github.com/repos/o/r", counts.API_HOSTS))
        with mock.patch("urllib.request.OpenerDirector.open") as op:
            resp = mock.MagicMock()
            resp.geturl.return_value = "https://api.github.com/repos/o/r/releases/tags/v1"
            resp.headers = {}
            resp.read.side_effect = [json.dumps({"assets": []}).encode(), b""]
            resp.__enter__.return_value = resp
            op.return_value = resp
            counts._fetch("o", "r", "v1")
            req = op.call_args[0][0]
            self.assertEqual(req.get_header("User-agent"), "ArrabhaLibrary")
            self.assertIsNone(req.get_header("Authorization"))


if __name__ == "__main__":
    unittest.main()
