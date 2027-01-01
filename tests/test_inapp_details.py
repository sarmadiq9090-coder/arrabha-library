"""2026-12-12: nothing about a translation or a game is sent off to a web browser when it can be shown inside the app.
A page entry (no in-app install route) shows its details in the app and says why it cannot be installed from the Library;
the only external openers left are the documented ones (Steam client, folders, Windows Security, the verified installer,
and the few steps that have to reach our site or GitHub). Every opener is patched: nothing here opens a window."""
from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path
from unittest import mock

from arrabha_library import installer, launcher, server
from arrabha_library.common import LibraryError
from fixtures import LibCase

WEB = Path(__file__).resolve().parent.parent / "arrabha_library" / "web"
SERVER_SRC = (Path(__file__).resolve().parent.parent / "arrabha_library" / "server.py").read_text(encoding="utf-8")
JS = {p.name: p.read_text(encoding="utf-8") for p in WEB.glob("*.js")}
LIB = {"version": "99.0.0", "url": "https://fastkiwi.app/arrabha-library/ar/"}
GAME_PAGE = "https://fastkiwi.app/game-localizations/page-game/"


class InAppDetails(LibCase):
    def setUp(self):
        super().setUp()
        self.games.append({"id": "page-game", "name_ar": "لعبة بمثبّت خاص", "name_en": "Page Game", "store": "steam",
                           "appid": "999000555", "version": "2.0.0", "install": "page", "page": GAME_PAGE,
                           "note_ar": "يعمل على نسخة Steam فقط.", "enable_ar": "اختر العربية من إعدادات اللغة.",
                           "changes_ar": ["خط أوضح"], "size": 1234})
        self.write_catalog({"library": LIB})
        server.STATE.__init__()
        self._opener = mock.patch.object(server, "open_external", side_effect=AssertionError("opened something"))
        self.opener = self._opener.start()

    def tearDown(self):
        self._opener.stop()
        super().tearDown()

    def card(self, gid="page-game"):
        return next(g for g in server.api_state()["games"] if g["id"] == gid)

    def test_page_card_carries_everything_the_details_view_shows(self):
        c = self.card()
        self.assertEqual(c["install"], "page")
        self.assertEqual(c["status"]["state"], "page")
        self.assertNotIn("oneclick", c)
        for k, v in (("name_ar", "لعبة بمثبّت خاص"), ("name_en", "Page Game"), ("version", "2.0.0"),
                     ("note_ar", "يعمل على نسخة Steam فقط."), ("enable_ar", "اختر العربية من إعدادات اللغة."),
                     ("changes_ar", ["خط أوضح"])):
            self.assertEqual(c[k], v, k)
        self.assertEqual(c["shots"], [])

    def test_no_game_page_opens_in_a_browser(self):
        for body in ({"id": "page-game"}, {"id": "fake-game"}, {"id": "page-game", "url": GAME_PAGE},
                     {"url": GAME_PAGE}, {"url": "https://evil.example/"}, {"url": ""}, {}):
            with self.assertRaises(LibraryError) as c:
                server.api_post("/api/open-page", body)
            self.assertEqual(c.exception.code, "bad_link", body)
        self.opener.assert_not_called()

    def test_only_the_librarys_own_newer_release_page_still_opens(self):
        with mock.patch.object(server, "open_external", side_effect=lambda t: opened.append(t)) as op:
            opened: list[str] = []
            self.assertTrue(server.api_post("/api/open-page", {"url": LIB["url"]})["ok"])
            self.assertEqual(opened, [LIB["url"]])
            self.assertEqual(op.call_count, 1)
        self.write_catalog()                                 # no newer release announced: nothing at all
        server.STATE.__init__()
        with self.assertRaises(LibraryError):
            server.api_post("/api/open-page", {"url": LIB["url"]})

    def test_install_of_a_page_entry_is_refused_in_plain_arabic(self):
        g = server.STATE.game("page-game")
        for fn in (lambda: installer._install(g, False), lambda: installer.download_only(g, str(self.root)), lambda: installer.set_folder(g, str(self.root))):
            with self.assertRaises(LibraryError) as c:
                fn()
            self.assertEqual(c.exception.code, "page_only")
            self.assertIn("لا يمكن تثبيت هذا التعريب من المكتبة بعد", str(c.exception))
        self.opener.assert_not_called()

    def test_the_external_openers_are_the_documented_ones(self):
        # every open_external of the server by what it opens: a new one has to be added here on purpose. ast.unparse
        # quotes f-strings differently from one Python to the next, so both sides are compared without quotes / escapes
        def norm(text: str) -> str:
            return text.replace("\\", "").replace('"', "'")

        found = []
        for n in ast.walk(ast.parse(SERVER_SRC)):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "open_external":
                found.append(norm(ast.unparse(n.args[0])))
            elif isinstance(n, ast.Call):
                found += [f"<passed to {ast.unparse(n.func)}>" for a in n.args
                          if isinstance(a, ast.Name) and a.id == "open_external"]
        self.assertEqual(sorted(found), sorted(norm(x) for x in [
            "'windowsdefender://threat/'",                                       # Windows Security (not a web page)
            "f'steam://run/{appid}'", "f'steam://rungameid/{g['appid']}'", "f'steam://store/{g['appid']}'",   # Steam client
            "f'https://store.steampowered.com/app/{g['appid']}/'",              # the store, only when Steam is not installed
            "str(d)", "str(Path(p).parent)", "str(loc['dir'])", "str(out)", "str(storage.home())",   # folders
            "<passed to selfupdate.run>",                                        # the checked installer / its folder
            "catalog.report_url(g, installer.load_journal(gid))",               # «أبلغ عن خطأ» (GitHub, own account)
            "<passed to suggest.send>", "<passed to suggest.resend>",           # a line suggestion (site page / GitHub)
            "readygames.address(str(body.get('id', '')), int(body.get('n') or 0))",   # «تعريبات الفرق»: the page of the team that made it
            "url", "url", "url", "url",   # a game request, a rating, a line report (our site), the Library's own release page
        ]))

    def test_the_browser_fallback_of_the_window_is_only_when_edge_is_missing(self):
        with mock.patch.object(launcher, "edge_exe", return_value=None), \
                mock.patch("webbrowser.open") as wb, mock.patch.object(launcher.subprocess, "Popen") as popen:
            self.assertIsNone(launcher.open_window("http://127.0.0.1:1/"))
            wb.assert_called_once_with("http://127.0.0.1:1/")
            popen.assert_not_called()
        with mock.patch.object(launcher, "edge_exe", return_value="edge.exe"), \
                mock.patch("webbrowser.open") as wb, mock.patch.object(launcher.subprocess, "Popen") as popen:
            launcher.open_window("http://127.0.0.1:1/")
            wb.assert_not_called()
            popen.assert_called_once()


class WebSources(unittest.TestCase):
    def test_no_script_sends_a_game_to_a_browser(self):
        allj = "\n".join(JS.values())
        self.assertNotIn("افتح صفحته", allj)
        self.assertNotIn("افتح صفحة التعريب", allj)
        self.assertNotRegex(allj, r'/api/open-page",\s*\{\s*id')           # a game's page: details in the app instead
        for call in re.findall(r'api\("/api/open-page"[^)]*\)', allj):
            self.assertIn("url: lib.url", call)                           # the Library's own release page only
        self.assertNotIn("window.open", allj)
        self.assertNotRegex(allj, r'target\s*[:=]\s*["\']_blank')
        self.assertNotRegex(allj, r'el\("a"')
        self.assertNotRegex((WEB / "index.html").read_text(encoding="utf-8"), r'<a [^>]*href="https?:')

    def test_page_entry_shows_why_in_the_app_and_the_note_is_on_the_card(self):
        cards = JS["cards.js"]
        self.assertIn("لا يمكن تثبيت هذا التعريب من المكتبة بعد", cards)
        self.assertIn("ملاحظة المعرّب", cards)
        self.assertRegex(cards, r"function row\(g\)[\s\S]*?noteLine\(g\)")     # on the row
        self.assertRegex(cards, r"function tile\(g\)[\s\S]*?noteLine\(g")      # on the cover
        self.assertRegex(cards, r'data-note": "translator"')                   # in the details, its own block
        self.assertIn('open("التفاصيل")', cards)                               # the one button of a page entry

    def test_every_step_that_opens_the_browser_says_so_before_the_press(self):
        cards, screens, sg = JS["cards.js"], JS["screens.js"], JS["suggest.js"]
        self.assertRegex(cards, r"async function rateOne\(g\) \{\s*if \(!await browserStep\(")
        self.assertIn("في المتصفح", re.search(r'text: "افتح البلاغ على GitHub[^"]*"', cards).group(0))
        self.assertIn("في المتصفح", re.search(r'text: "تابع إلى صفحة البلاغ[^"]*"', cards).group(0))
        self.assertIn("في المتصفح", re.search(r'text: "افتح صفحة الطلب[^"]*", value: "open"', screens).group(0))
        self.assertIn("لماذا المتصفح", screens)
        self.assertIn("في المتصفح", re.search(r'text: "تابع إلى صفحة الإرسال[^"]*"', sg).group(0))
        self.assertIn("في المتصفح", re.search(r'text: "افتح بلاغاً على GitHub[^"]*"', sg).group(0))
        self.assertRegex(cards, r"يفتح متجر Steam في المتصفح")                   # the Steam fallback, next to its button
        self.assertNotRegex(screens, r'/api/request-game", \{name: x\.name, open: true\}')   # «أريدها أيضاً» asks first
        self.assertEqual(len(re.findall(r'"افتح صفحة التنزيل في المتصفح"', JS["app.js"])), 2)
        self.assertNotRegex(cards, r"\.append\([^;\n]*\? [^;\n]*: null\)")      # native append() would print «null»
        self.assertIn("من زر «الإجراءات» اختر «شارك هذا التعريب»", cards)


if __name__ == "__main__":
    unittest.main()
