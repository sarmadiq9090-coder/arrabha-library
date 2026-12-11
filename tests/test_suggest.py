"""«اقترح تصحيحاً لهذا السطر» (1.3.0): the checks on the player's text, what leaves the PC, the legacy report kept
byte-identical, the daily cap, «اقتراحاتي» and its fate after an update, the free-text way and the catalog's switch."""
import json
import re
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, unquote, urlsplit

from arrabha_library import catalog, installer, linereports, server, suggest
from arrabha_library.common import LibraryError
from fixtures import LibCase

ROOT = Path(__file__).resolve().parent.parent
TAGGED = "لديك {0} رسائل جديدة من <b>القطة</b>"
LINES = [["0123456789ab", "اضغط الزر الأحمر"], ["0123456789ac", TAGGED], ["0123456789ad", "اجمع 3 عملات لتفتح الباب"],
         ["0123456789ae", "ا" * 320], ["0123456789af", "انتهت اللعبه"], ["0123456789b1", "الابواب مغلقه"]]
INDEX = {"kind": "arrabha-lines", "format": 1, "fields": ["id", "ar"], "lines": LINES}


class TextRules(LibCase):
    def p(self, cur, text):
        return suggest.problems(cur, suggest.clean(text, cur)[0])

    def test_placeholders_and_tags_must_all_stay_and_none_be_added(self):
        self.assertEqual(self.p(TAGGED, "لديك {0} رسالة جديدة من <b>القطة</b>"), [])
        miss = self.p(TAGGED, "لديك رسائل جديدة من القطة")
        self.assertEqual(len(miss), 1)
        for t in ("«{0}»", "«<b>»", "«</b>»"):
            self.assertIn(t, miss[0])                                    # each missing token named
        extra = self.p(TAGGED, "لديك {0} {1} رسائل <i>جديدة</i> من <b>القطة</b>")
        self.assertTrue(any("«{1}»" in x and "«<i>»" in x for x in extra), extra)
        for cur, ok in (("%s نقطة", "%s نقاط"), ("[player] فاز", "فاز [player]"), ("مرحباً \\N[1]", "أهلاً \\N[1]"),
                        ("{i}مرحباً{/i}", "{i}أهلاً{/i}"), ("[color=red]خطر[/color]", "[color=red]احذر[/color]"),
                        ("السطر الأول\\nالثاني", "الأول\\nالثاني")):
            self.assertEqual(self.p(cur, ok), [], cur)
            self.assertTrue(self.p(cur, re.sub(r"%s|\[[^\]]+\]|\\N\[1\]|\{/?i\}|\\n", "", ok)), cur)

    def test_numbers_kept_by_value_and_indic_digits_become_western(self):
        cur = "اجمع 3 عملات لتفتح الباب"
        text, _ = suggest.clean("اجمع ٣ قطع نقدية لتفتح الباب", cur)
        self.assertEqual(text, "اجمع 3 قطع نقدية لتفتح الباب")                # Arrabha's store writes 0-9
        self.assertEqual(suggest.problems(cur, text), [])
        self.assertIn("«3»", self.p(cur, "اجمع قطعاً لتفتح الباب")[0])

    def test_plain_text_only(self):
        cur = "اضغط الزر الأحمر"
        text, removed = suggest.clean("‮اضغط⁦ الزر\u200b \u0007الأحمر‬ الكبير﻿", cur)
        self.assertTrue(removed)
        self.assertEqual(text, "اضغط الزر الأحمر الكبير")
        kept, removed = suggest.clean("مِئة‌الف ‏نقطة", cur)                   # what Arabic needs stays
        self.assertFalse(removed)
        self.assertIn("‌", kept)
        self.assertIn("‏", kept)
        self.assertEqual(suggest.clean("سطر\nثانٍ", cur)[0], "سطر ثانٍ")           # no line break unless the line has one
        self.assertTrue(self.p("أ\nب", "أ ب"))                                      # the line's breaks are kept
        self.assertTrue(self.p(cur, "اضغط <b>الزر</b> الأحمر"))                      # markup it did not have
        self.assertTrue(self.p(cur, "اضغط [الزر] الأحمر"))
        for contact in ("اضغط الزر fastkiwi.app", "اضغط الزر a@b.co", "اضغط الزر @someone", "اتصل 0791234567 الآن"):
            self.assertTrue(any("روابط" in x for x in self.p(cur, contact)), contact)

    def test_length_empty_same_and_arabic(self):
        cur = "اضغط الزر الأحمر"
        self.assertEqual(self.p(cur, "   "), ["اكتب تصحيحك للسطر أولاً."])
        self.assertIn("لم تغيّر شيئاً في السطر بعد.", self.p(cur, " اضغط الزر الأحمر "))
        self.assertIn("اكتب التصحيح بالعربية.", self.p(cur, "Press the red button"))
        self.assertTrue(any("300" in x for x in self.p("ا" * 200, "ب" * 301)))
        self.assertTrue(any("أطول بكثير" in x for x in self.p(cur, "ب" * 200)))


class SuggestFlow(LibCase):
    def setUp(self):
        super().setUp()
        from fixtures import APPID, V1
        files = dict(V1, **{linereports.INDEX_NAME: json.dumps(INDEX, ensure_ascii=False).encode("utf-8")})
        self.games = [self.entry("fake-game", APPID, "100", "pkg-sg.zip", files)]
        self.write_catalog({"line_suggestions": 1})
        server.STATE.__init__()
        linereports._CACHE.clear()

    def base(self, ar):
        return suggest.base_of(ar)

    def send(self, line, text, **kw):
        opened = []
        with mock.patch.object(server, "open_external", side_effect=opened.append):
            r = server.api_post("/api/suggest", dict({"id": "fake-game", "line": line, "base": "", "text": text}, **kw))
        return r, opened

    def test_catalog_switch(self):
        self.assertEqual(catalog.suggest_format({"line_suggestions": 1}), 1)
        for v in (None, 0, 2, True, "1", [1]):
            self.assertEqual(catalog.suggest_format({"line_suggestions": v}), 0, v)
        installer.install(self.game())
        server.STATE.invalidate()
        card = server.api_state()["games"][0]
        self.assertTrue(card["can_report_line"] and card["can_suggest"])
        self.write_catalog()                                           # the site does not take them (yet): hidden
        server.STATE.__init__()
        card = server.api_state()["games"][0]
        self.assertTrue(card["can_report_line"])
        self.assertNotIn("can_suggest", card)
        with self.assertRaises(LibraryError) as c:
            self.send("0123456789ab", "اضغط على الزر الأحمر")
        self.assertEqual(c.exception.code, "suggest_off")

    def test_the_report_stays_byte_identical_and_the_suggestion_rides_in_the_fragment(self):
        installer.install(self.game())
        r, opened = self.send("0123456789ac", "لديك {0} رسالة جديدة من <b>القطة</b>", why="grammar")
        self.assertEqual(len(opened), 1)
        u = urlsplit(opened[0])
        legacy = opened[0].split("#")[0]
        self.assertEqual(legacy, linereports.report_url("fake-game", "1.0", "0123456789ac", "spelling"))   # grammar -> spelling
        frag = parse_qs(u.fragment, keep_blank_values=True)
        self.assertEqual(sorted(frag), ["b", "s", "sv", "w"])
        self.assertEqual(frag["sv"], ["1"])
        self.assertEqual(frag["b"], [self.base(TAGGED)])
        self.assertEqual(frag["w"], ["grammar"])
        self.assertEqual(frag["s"], ["لديك {0} رسالة جديدة من <b>القطة</b>"])
        self.assertNotIn(TAGGED, unquote(opened[0]))                  # never the current line
        self.assertNotIn(quote_path(self.root), unquote(opened[0]))
        self.assertEqual(r["item"]["state"], "opened")
        # a report reason picked in «بلّغ عن سطر خاطئ» wins over the derived one; no reason picked: «wrong», no w=
        r, opened = self.send("0123456789ab", "اضغط على الزر الأحمر", reason="names")
        self.assertIn("&r=names#sv=1&b=", opened[0])
        self.assertNotIn("&w=", opened[0])

    def test_refusals_send_nothing(self):
        installer.install(self.game())
        with mock.patch.object(server, "open_external", side_effect=AssertionError("opened")):
            for line, text, code in (("0123456789ac", "لديك رسائل من القطة", "suggest_bad"),
                                     ("0123456789ae", "ب" * 10, "suggest_bad"),             # a line too long for here
                                     ("ffffffffffff", "نص", "no_line"), ("../x", "نص", "no_line")):
                with self.assertRaises(LibraryError) as c:
                    server.api_post("/api/suggest", {"id": "fake-game", "line": line, "text": text})
                self.assertEqual(c.exception.code, code, line)
        self.assertEqual(suggest.load(), [])
        c = server.api_post("/api/suggest_check", {"id": "fake-game", "line": "0123456789ac", "text": "لديك رسائل"})
        self.assertTrue(c["problems"])
        self.assertNotIn("url", c)
        self.assertEqual([k for k, _ in c["sends"]], ["اللعبة", "نسخة التعريب", "رقم السطر", "سبب البلاغ", "سبب الاقتراح",
                                                      "بصمة قصيرة للسطر الحالي", "تصحيحك"])

    def test_daily_cap_duplicates_and_later(self):
        installer.install(self.game())
        r, opened = self.send("0123456789ab", "اضغط على الزر الأحمر", later=True)
        self.assertEqual((opened, r["item"]["state"]), ([], "queued"))           # offline: kept, nothing opened
        with self.assertRaises(LibraryError) as c:
            self.send("0123456789ab", "اضغط على الزر الأحمر")
        self.assertEqual(c.exception.code, "suggest_dup")
        for i in range(suggest.DAY_CAP - 1):
            self.send("0123456789ab", "اضغط على الزر الأحمر " + "رقم " * (i + 1))
        with self.assertRaises(LibraryError) as c:
            self.send("0123456789ab", "اضغط الزر الأحمر الكبير")
        self.assertEqual(c.exception.code, "suggest_cap")
        n = suggest.load()[0]["n"]
        opened = []
        with mock.patch.object(server, "open_external", side_effect=opened.append):
            server.api_post("/api/suggestion_send", {"id": "fake-game", "n": n})
        self.assertTrue(opened[0].startswith("https://fastkiwi.app/ar/games/report-line/?id=fake-game&v=1.0&l=0123456789ab"))
        self.assertEqual(suggest.find(n)["state"], "opened")
        server.api_post("/api/suggestion_forget", {"n": n})
        self.assertEqual(len(suggest.load()), suggest.DAY_CAP - 1)
        with self.assertRaises(LibraryError) as c:                       # deleting one never gives a send back
            self.send("0123456789ab", "اضغط الزر الأحمر الكبير")
        self.assertEqual(c.exception.code, "suggest_cap")
        self.assertEqual(server.api_post("/api/suggestions", {})["left_today"], 0)

    def test_fate_after_an_update_from_the_installed_index(self):
        installer.install(self.game())
        self.send("0123456789af", "انتهت اللعبة")                       # applied in the next version
        self.send("0123456789b1", "الأبواب مغلقة")                       # a hamza fix on a line left as it was
        self.send("0123456789ab", "اضغط على الزر الأحمر")               # the line changed otherwise
        self.send("0123456789ad", "اجمع 3 قطع لتفتح الباب")             # untouched
        self.send("0123456789ac", "لديك {0} رسالة من <b>القطة</b>")     # gone
        mine = server.api_post("/api/suggestions", {"id": "fake-game"})
        self.assertEqual({x["fate"] for x in mine["items"]}, {"opened"})   # same version: only «فُتحت صفحة الإرسال»
        from fixtures import APPID, V1
        new = [["0123456789af", "انتهت اللعبة"], ["0123456789ab", "اضغط الزر الأحمر الآن"],
               ["0123456789ad", "اجمع 3 عملات لتفتح الباب"], ["0123456789b1", "الابواب مغلقه"]]
        files = dict(V1, **{linereports.INDEX_NAME: json.dumps(dict(INDEX, lines=new), ensure_ascii=False).encode()})
        self.games = [dict(self.entry("fake-game", APPID, "100", "pkg-sg2.zip", files), version="1.1")]
        self.write_catalog({"line_suggestions": 1})
        installer.remove("fake-game")
        installer.install(self.game())
        linereports._CACHE.clear()
        mine = server.api_post("/api/suggestions", {"id": "fake-game"})
        fates = {x["l"]: (x["fate"], x["version"]) for x in mine["items"]}
        self.assertEqual(fates, {"0123456789af": ("applied", "1.1"), "0123456789ab": ("changed", "1.1"),
                                 "0123456789ad": ("unchanged", "1.1"), "0123456789ac": ("gone", "1.1"),
                                 "0123456789b1": ("unchanged", "1.1")})
        self.assertEqual(server.api_post("/api/suggestions", {"id": "other"})["items"], [])

    def test_free_text_for_a_translation_without_index(self):
        from fixtures import APPID, V1
        self.games = [self.entry("fake-game", APPID, "100", "pkg-old.zip", V1)]
        self.write_catalog()
        installer.install(self.game())
        server.STATE.__init__()
        card = server.api_state()["games"][0]
        self.assertTrue(card["can_suggest_free"])
        self.assertNotIn("can_suggest", card)
        opened = []
        with mock.patch.object(server, "open_external", side_effect=opened.append):
            r = server.api_post("/api/suggest", {"id": "fake-game", "current": "لديك {0} رسائل", "text": "لديك {0} رسالة",
                                                 "why": "grammar", "via": "github"})
        self.assertTrue(r["opened"])
        body = parse_qs(urlsplit(opened[0]).query)["body"][0]
        self.assertIn("النص الخاطئ:\nلديك {0} رسائل\n\nالصواب:\nلديك {0} رسالة", body)   # Arrabha's playerreports fields
        self.assertIn("سبب الاقتراح: إملاء أو نحو", body)
        with mock.patch.object(server, "open_external", side_effect=AssertionError("opened")):
            r = server.api_post("/api/suggest", {"id": "fake-game", "current": "اجمع 3 عملات", "text": "اجمع 3 قطع",
                                                 "via": "copy"})
            self.assertIn("الصواب:\nاجمع 3 قطع", r["text"])
            with self.assertRaises(LibraryError):
                server.api_post("/api/suggest", {"id": "fake-game", "current": "لديك {0} رسائل", "text": "لديك رسالة"})
        self.assertEqual([x["state"] for x in suggest.listing()["items"]], ["copied", "opened"])
        long_seen, long_fix = "ب" * 390, "ت" * 300                      # too long for a GitHub address: copy only
        c = server.api_post("/api/suggest_check", {"id": "fake-game", "current": long_seen, "text": long_fix})
        self.assertEqual((c["problems"], c["github_ok"]), ([], False))
        with mock.patch.object(server, "open_external", side_effect=AssertionError("opened")):
            with self.assertRaises(LibraryError) as e:
                server.api_post("/api/suggest", {"id": "fake-game", "current": long_seen, "text": long_fix, "via": "github"})
            self.assertEqual(e.exception.code, "suggest_long")
            self.assertIn("ت" * 300, server.api_post("/api/suggest", {"id": "fake-game", "current": long_seen,
                                                                       "text": long_fix, "via": "copy"})["text"])

    def test_empty_report_body_unchanged(self):
        g = self.game()
        body = parse_qs(urlsplit(catalog.report_url(g, {})).query)["body"][0]
        self.assertTrue(body.endswith("\n\nالنص الخاطئ:\n\nالصواب:\n"))

    def test_not_installed(self):
        with self.assertRaises(LibraryError) as c:
            server.api_post("/api/suggest_check", {"id": "fake-game", "line": "0123456789ab", "text": "نص"})
        self.assertEqual(c.exception.code, "not_installed")


class PageAndWords(LibCase):
    def test_reasons_match_the_page_and_the_task_list(self):
        self.assertEqual(suggest.WHY, ("meaning", "grammar", "gender", "english", "context", "other"))
        self.assertEqual([suggest.WHY_AR[c] for c in suggest.WHY],
                         ["خطأ في المعنى", "إملاء أو نحو", "مذكر/مؤنث", "كلمة بقيت بالإنجليزية", "لا يناسب المكان", "غير ذلك"])
        self.assertTrue(set(suggest.REASON_OF.values()) <= set(linereports.REASONS))
        js = (ROOT / "arrabha_library" / "web" / "suggest.js").read_text(encoding="utf-8")
        block = js[js.index("SUGGEST_WHY"):js.index("SUGGEST_MAX")]
        self.assertEqual(re.findall(r'\["(\w+)", "([^"]+)"\]', block), [(c, suggest.WHY_AR[c]) for c in suggest.WHY])
        self.assertIn(f"const SUGGEST_MAX = {suggest.MAX_CHARS};", js)
        self.assertIn("suggest.js", server.STATIC)
        html = (ROOT / "arrabha_library" / "web" / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index("/static/cards.js"), html.index("/static/suggest.js"))
        self.assertLess(html.index("/static/suggest.js"), html.index("/static/app.js"))

    def test_worst_case_address_fits(self):
        u = suggest.site_url("a" * 64, "1" * 16, "0123456789ab", "spelling", "ض" * suggest.MAX_CHARS, "grammar", "abcdef01")
        self.assertLessEqual(len(u), suggest.MAX_URL)


def quote_path(p) -> str:
    return str(p).replace("\\", "/").split("/")[-1]
