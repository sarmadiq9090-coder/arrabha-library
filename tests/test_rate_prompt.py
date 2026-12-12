"""1.3.3: «قيّم هذا التعريب» asked once per game, after the first «العب» that follows an install of its translation:
a small toast that blocks nothing and sends nothing; its button is the usual rating step. Every opener is patched."""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from test_oneclick import OneClickCase

from arrabha_library import installer, ratings, server, settings
from arrabha_library.common import LibraryError
from fixtures import LibCase

CARDS = (Path(__file__).resolve().parent.parent / "arrabha_library" / "web" / "cards.js").read_text(encoding="utf-8")


class RatePrompt(LibCase):
    def setUp(self):
        super().setUp()
        self.opened = []
        self._op = mock.patch.object(server, "open_external", side_effect=self.opened.append)
        self._op.start()
        server.STATE.__init__()

    def tearDown(self):
        self._op.stop()
        super().tearDown()

    def play(self) -> dict:
        return server.api_post("/api/play", {"id": "fake-game"})

    def test_asked_once_after_the_first_play_that_follows_an_install(self):
        self.assertNotIn("ask_rate", self.play())                          # not installed: nothing to rate
        installer.install(self.game())
        self.assertTrue(self.play()["ask_rate"])
        self.assertTrue(self.play()["ask_rate"])                            # not shown yet (the player never came back)
        self.assertTrue(server.api_post("/api/rate_asked", {"id": "fake-game"})["ok"])
        self.assertNotIn("ask_rate", self.play())                          # shown once: never again for this game
        self.assertEqual(settings.load()["rate_asked"], ["fake-game"])
        installer.remove("fake-game")
        installer.install(self.game())
        self.assertNotIn("ask_rate", self.play())                          # not even after a new install
        self.assertEqual(self.opened, ["steam://rungameid/999000111"] * 5)   # the prompt itself opened nothing

    def test_not_asked_when_already_rated_disabled_or_unknown(self):
        installer.install(self.game())
        ratings.remember("fake-game", "1.0")
        self.assertNotIn("ask_rate", self.play())
        settings.update(rated=None)
        installer.disable("fake-game")
        self.assertNotIn("ask_rate", self.play())                          # «عطّل»: the game runs in English
        with self.assertRaises(LibraryError):
            server.api_post("/api/rate_asked", {"id": "no-such-game"})
        self.assertFalse(ratings.should_ask("fake-game", "1.0|5"))

    def test_an_install_made_by_an_older_version_is_never_asked(self):
        installer.install(self.game())
        j = installer.load_journal("fake-game")
        self.assertEqual(j["rate_prompt"], 1)                               # stamped at install time
        del j["rate_prompt"]                                                # as 1.3.2 wrote it
        installer._save(j)
        self.assertNotIn("ask_rate", self.play())
        self.assertEqual(settings.load()["rate_asked"], None)
        installer.remove("fake-game")
        installer.install(self.game())                                      # a new install by this version: asked
        self.assertTrue(self.play()["ask_rate"])

    def test_the_memory_is_capped(self):
        settings.update(rate_asked=[f"g{i}" for i in range(ratings.MAX_ASKED)])
        ratings.mark_asked("fake-game")
        a = ratings.asked()
        self.assertEqual((len(a), a[-1], a[0]), (ratings.MAX_ASKED, "fake-game", "g1"))

    def test_the_page_shows_a_toast_that_leads_to_the_usual_rating_step(self):
        body = CARDS[CARDS.index("function showRateAsk"):CARDS.index('addEventListener("focus", showRateAsk)')]
        self.assertIn('api("/api/rate_asked", {id: g.id})', body)
        self.assertIn('toast(', body)
        self.assertIn('{text: "قيّم هذا التعريب", run: () => rateOne(g)}', body)   # rateOne: the browser notice first
        for opener in ("/api/rate\"", "open-page", "window.open", "location"):      # the prompt opens nothing itself
            self.assertNotIn(opener, body)
        self.assertNotIn('api("/api/play", {id: g.id}).then(okOrToast)', CARDS)  # every «العب» goes through playOne



class OneClickStamped(OneClickCase):
    def test_mod_and_build_installs_carry_the_flag(self):
        for gid in ("prison-architect", "click-the-button"):
            installer.install(self.game(gid))
            self.assertEqual(installer.load_journal(gid)["rate_prompt"], 1, gid)


if __name__ == "__main__":
    unittest.main()
