"""A translation published while the library is installed reaches it (owner 2026-12-10): every network read of the
catalog skips the CDN's copy (cache-busting query + no-cache headers), the page refreshes itself while open, and
entries added since the last visit carry «جديد» (also those that arrive by a refresh during the run)."""
import json
import re
from pathlib import Path
from unittest import mock

from arrabha_library import catalog, net, server, settings
from fixtures import LibCase

URL = "https://fastkiwi.app/data/arabic-games.json"
WEB = Path(server.__file__).resolve().parent / "web"


class FreshFetch(LibCase):
    @mock.patch.object(catalog, "CATALOG_PUBKEYS", ())
    def test_every_read_skips_the_cdn_copy_and_the_cache_keeps_the_plain_address(self):
        data = {"version": 1, "games": []}
        seen = []

        def fetch(url, cap, hosts=net.ALLOWED_HOSTS, timeout=net.TIMEOUT, accept="*/*", headers=None):
            seen.append((url, headers))
            return json.dumps(data).encode()
        with mock.patch.object(net, "fetch_bytes", side_effect=fetch):
            self.assertEqual(catalog.load(URL)["origin"], "url")
        url, headers = seen[0]
        self.assertRegex(url, r"^" + re.escape(URL) + r"\?t=\d+$")
        self.assertEqual(headers.get("Cache-Control"), "no-cache")
        self.assertTrue(net.allowed_url(url))
        self.assertEqual(json.loads(catalog.cache_path().read_text(encoding="utf-8"))["url"], URL)
        self.assertEqual(catalog.fresh_url(URL + "?a=1").split("&")[0], URL + "?a=1")

    def test_launch_reads_the_network_after_the_cached_first_paint(self):
        """Each start: the saved copy paints first (stale), then the page asks for the network copy (1.0.1 too)."""
        st = server.State()
        with mock.patch.object(catalog, "load_cached", return_value={"games": [], "stale": True}), \
                mock.patch.object(catalog, "load", return_value={"games": [], "origin": "url"}) as ld:
            self.assertTrue(st.catalog()["stale"])
            ld.assert_not_called()
            self.assertEqual(st.catalog(refresh=True)["origin"], "url")
            ld.assert_called_once()
        js = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertIn("if (s.catalog.stale && !opts.refresh) load({refresh: true});", js)


class NewMark(LibCase):
    def state(self, q=""):
        return {g["id"]: g for g in server.api_state(q)["games"]}

    def refresh(self):
        return {g["id"]: g for g in server.api_state("", refresh=True)["games"]}

    def add_game(self):
        self.games.append(self.entry("new-game", "777", "5", "new.zip", {"Data/strings.txt": b"ar"}))
        self.write_catalog()

    def test_new_since_last_visit_and_by_a_refresh_while_open(self):
        settings.update(seen_versions={"fake-game": "1.0"})      # the last visit saw fake-game only
        with mock.patch.object(server, "STATE", server.State()):
            cards = self.state()
            self.assertFalse(cards["fake-game"]["is_new"])
            self.add_game()                                       # published while the library is open
            cards = self.refresh()
            self.assertTrue(cards["new-game"]["is_new"])
            self.assertFalse(cards["fake-game"]["is_new"])
            self.assertEqual([x["id"] for x in server.STATE.whats_new], ["new-game"])
            self.assertTrue(self.refresh()["new-game"]["is_new"])   # stays «جديد» for the whole run
        with mock.patch.object(server, "STATE", server.State()):   # the next run: seen now
            self.assertFalse(self.state()["new-game"]["is_new"])

    def test_first_open_marks_nothing(self):
        self.add_game()
        with mock.patch.object(server, "STATE", server.State()):
            self.assertFalse(any(g["is_new"] for g in self.state().values()))
            self.assertFalse(any(g["is_new"] for g in self.refresh().values()))

    def test_page_wiring(self):
        js = (WEB / "app.js").read_text(encoding="utf-8")
        for needle in ("AUTO_REFRESH_MS = 30 * 60 * 1000", "FOCUS_REFRESH_MS = 10 * 60 * 1000",
                       'addEventListener("focus", () => autoRefresh(FOCUS_REFRESH_MS))', "visibilitychange",
                       "busyId !== null", '$("dlg").open', "document.hidden", "if (opts.refresh) lastFresh = Date.now();"):
            self.assertIn(needle, js)
        cards = (WEB / "cards.js").read_text(encoding="utf-8")
        self.assertIn('if (g.is_new) badges.append(el("span", {class: "badge new newmark"', cards)
        self.assertIn('text: "جديد"', cards)
