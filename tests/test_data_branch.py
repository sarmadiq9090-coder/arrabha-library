"""1.3.1: the site's game data (ratings.json, game-requests.json) is read from the site repository's game-data branch
(raw.githubusercontent.com, that exact prefix only), with the frozen copy on fastkiwi.app as the fallback while there is no
saved copy."""
import json
import unittest
from unittest import mock

from arrabha_library import covers, net, popular, ratings
from arrabha_library.common import LibraryError
from fixtures import LibCase

RAW = "https://raw.githubusercontent.com/sarmadiq9090-coder/sarmadiq9090-coder.github.io/game-data/data/"
SITE = "https://fastkiwi.app/data/"
SUMMARY = {"games": {"fake-game": {"count": 5, "average": 4.0, "reasons": {"great": 5}}}}
REQS = {"updated": "2026-12-01", "requests": [{"name": "Hollow Knight", "count": 3, "latest": "2026-12-01"}]}


def answers(table: dict):
    """fetch_bytes stand-in: bytes for a known URL, an HTTP 404 LibraryError for any other; the calls are recorded."""
    calls = []

    def fetch(url, cap, hosts=net.ALLOWED_HOSTS, timeout=net.TIMEOUT, accept="*/*", headers=None):
        calls.append((url, hosts, timeout))
        if not net.allowed_url(url, hosts):
            raise LibraryError(net.HOST_AR, "host", url)
        a = table.get(url)
        if isinstance(a, Exception):
            raise a
        if a is None:
            raise LibraryError("x", "http", "404")
        return a
    return fetch, calls


class AllowList(unittest.TestCase):
    def test_raw_only_under_the_exact_prefix_and_only_for_data_reads(self):
        ok = [RAW + "ratings.json", RAW + "game-requests.json", RAW + "line-reports.json", SITE + "ratings.json"]
        for u in ok:
            self.assertTrue(net.allowed_url(u, net.DATA_HOSTS), u)
        bad = ["https://raw.githubusercontent.com/sarmadiq9090-coder/sarmadiq9090-coder.github.io/main/data/ratings.json",
               "https://raw.githubusercontent.com/someone/else/game-data/data/ratings.json",
               "https://raw.githubusercontent.com/", RAW, RAW + "x/ratings.json", RAW + "../../main/data/ratings.json",
               RAW + "%2e%2e/ratings.json", RAW + "ratings.json?x=1", RAW + "ratings.json#x", RAW + "Ratings.JSON",
               RAW + "ratings.exe", "http://" + RAW[8:] + "ratings.json", RAW.replace("https://", "https://u:p@") + "ratings.json",
               RAW.replace(".com/", ".com:8443/") + "ratings.json", "https://raw.githubusercontent.com.evil.example/sarmadiq9090-coder/"
               "sarmadiq9090-coder.github.io/game-data/data/ratings.json"]
        for u in bad:
            self.assertFalse(net.allowed_url(u, net.DATA_HOSTS), u)
        for hosts in (net.ALLOWED_HOSTS, covers.HOSTS):                  # downloads and covers: not even the data prefix
            self.assertFalse(net.allowed_url(RAW + "ratings.json", hosts))
        self.assertNotIn("raw.githubusercontent.com", net.DATA_HOSTS)

    def test_redirect_off_the_prefix_is_refused(self):
        r = net._Redirects(net.DATA_HOSTS)
        with self.assertRaises(LibraryError):
            r.redirect_request(None, None, 302, "Found", {}, "https://raw.githubusercontent.com/x/y/main/evil.json")

    def test_fetch_data_order_fallback_and_errors(self):
        fetch, calls = answers({RAW + "ratings.json": b'{"a": 1}', SITE + "ratings.json": b'{"a": 2}'})
        with mock.patch.object(net, "fetch_bytes", fetch):
            self.assertEqual(net.fetch_data("ratings.json", 100, json.loads), {"a": 1})
            self.assertEqual([c[0] for c in calls], [RAW + "ratings.json"])
            self.assertEqual(calls[0][1], net.DATA_HOSTS)
            self.assertLessEqual(calls[0][2], net.DATA_RAW_TIMEOUT)
        for why, live in (("404", None), ("offline", LibraryError("x", "network")), ("too big", LibraryError("x", "too_big")),
                          ("not JSON", b"<html>captive portal</html>"), ("not UTF-8", b"\xff\xfe")):
            fetch, calls = answers({RAW + "ratings.json": live, SITE + "ratings.json": b'{"a": 2}'})
            with mock.patch.object(net, "fetch_bytes", fetch):
                self.assertEqual(net.fetch_data("ratings.json", 100, json.loads), {"a": 2}, why)
                self.assertEqual([c[0] for c in calls], [RAW + "ratings.json", SITE + "ratings.json"], why)
            fetch, calls = answers({RAW + "ratings.json": live, SITE + "ratings.json": b'{"a": 2}'})
            with mock.patch.object(net, "fetch_bytes", fetch), self.assertRaises((LibraryError, ValueError)):
                net.fetch_data("ratings.json", 100, json.loads, fallback=False)
            self.assertEqual([c[0] for c in calls], [RAW + "ratings.json"], why)
        for name in ("../x.json", "x/y.json", "ratings.json?x", "RATINGS.json", ""):
            with self.assertRaises(ValueError):
                net.fetch_data(name, 100, json.loads)


class Readers(LibCase):
    def setUp(self):
        super().setUp()
        ratings._MEM.update(t=0.0, ok=False, data=None)
        popular._MEM.update(t=0.0, data=None)

    def test_ratings_published_copy_first(self):
        fetch, calls = answers({RAW + "ratings.json": json.dumps(SUMMARY).encode(), SITE + "ratings.json": b'{"games": {}}'})
        with mock.patch.object(net, "fetch_bytes", fetch):
            self.assertIn("fake-game", ratings.load(now=1000))
        self.assertEqual([c[0] for c in calls], [RAW + "ratings.json"])
        self.assertEqual(ratings.CAP, 512 << 10)

    def test_ratings_fallback_only_without_a_saved_copy(self):
        fetch, calls = answers({SITE + "ratings.json": json.dumps(SUMMARY).encode()})          # no game-data branch yet
        with mock.patch.object(net, "fetch_bytes", fetch):
            self.assertIn("fake-game", ratings.load(now=1000))                                  # first run: the frozen copy
        self.assertEqual([c[0] for c in calls], [RAW + "ratings.json", SITE + "ratings.json"])
        ratings._MEM.update(t=0.0, ok=False, data=None)                                         # a restart: the disk copy
        fetch, calls = answers({SITE + "ratings.json": b'{"games": {}}'})
        with mock.patch.object(net, "fetch_bytes", fetch):
            self.assertIn("fake-game", ratings.load(now=9000))         # the saved copy stays; the frozen file is not read
        self.assertEqual([c[0] for c in calls], [RAW + "ratings.json"])

    def test_ratings_after_a_total_failure_the_fallback_is_still_tried(self):
        fetch, _ = answers({})
        with mock.patch.object(net, "fetch_bytes", fetch):
            self.assertEqual(ratings.load(now=1000), {})                       # nothing anywhere: hidden
        fetch, calls = answers({SITE + "ratings.json": json.dumps(SUMMARY).encode()})
        with mock.patch.object(net, "fetch_bytes", fetch):
            self.assertIn("fake-game", ratings.load(now=1000 + ratings.FAIL_TTL_S + 1))
        self.assertEqual([c[0] for c in calls], [RAW + "ratings.json", SITE + "ratings.json"])

    def test_popular_published_copy_first_then_saved_copy(self):
        fetch, calls = answers({RAW + "game-requests.json": json.dumps(REQS).encode()})
        with mock.patch.object(net, "fetch_bytes", fetch):
            d = popular.load(now=1000)
        self.assertEqual([r["name"] for r in d["requests"]], ["Hollow Knight"])
        self.assertFalse(d["offline"])
        self.assertEqual([c[0] for c in calls], [RAW + "game-requests.json"])
        fetch, calls = answers({SITE + "game-requests.json": b'{"updated": null, "requests": []}'})
        with mock.patch.object(net, "fetch_bytes", fetch):
            d = popular.load(refresh=True, now=1001)
        self.assertTrue(d["offline"])                                   # the saved copy, not the frozen empty list
        self.assertEqual([r["name"] for r in d["requests"]], ["Hollow Knight"])
        self.assertEqual([c[0] for c in calls], [RAW + "game-requests.json"])

    def test_popular_fallback_without_a_saved_copy_and_offline(self):
        fetch, calls = answers({SITE + "game-requests.json": json.dumps(REQS).encode()})
        with mock.patch.object(net, "fetch_bytes", fetch):
            self.assertEqual(len(popular.load(now=1000)["requests"]), 1)
        self.assertEqual([c[0] for c in calls], [RAW + "game-requests.json", SITE + "game-requests.json"])
        popular.cache_path().unlink()
        popular._MEM.update(t=0.0, data=None)
        fetch, calls = answers({})
        with mock.patch.object(net, "fetch_bytes", fetch), self.assertRaises(LibraryError):
            popular.load(now=2000)


if __name__ == "__main__":
    unittest.main()
