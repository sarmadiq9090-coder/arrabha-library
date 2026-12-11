"""«اقترح تصحيحاً لهذا السطر»: the player writes the Arabic he thinks is right for a wrong line, not only where it is.

Two ways, both through channels that exist already:

* **A line of the index** (the translation ships ``arrabha-lines.json``, as «بلّغ عن سطر خاطئ»), only when the catalog
  says the site takes suggestions (top-level ``"line_suggestions": 1``). The site's report page opens exactly as for a
  report (``games/report-line/?id=&v=&l=&r=``, the query unchanged) and the suggestion rides in the address's FRAGMENT,
  which a browser never sends to a server: ``#sv=1&b=<base>&w=<why>&s=<text>``. The page shows it and, on «أرسل»,
  posts the same ``@line|<id>|<version>|<line id>|<reason>`` cell as today plus the form's note cell
  ``@sg|1|<line id>|<base>|<why>|<text>``. A page, a sync or an Arrabha that does not know suggestions still counts the
  report: the legacy cell is byte-identical and nothing else reads the note of a ``@line`` row (docs/translators.md
  has the whole contract).
* **Free text** (an older translation without the index): the prefilled GitHub issue of «أبلغ عن خطأ», with the
  wrong text and the correction filled in («النص الخاطئ:» / «الصواب:», the fields Arrabha already reads).

The suggestion is untrusted text end to end. Here: plain text only (NFC; control, bidi-override and other invisible
format characters removed except ZWNJ / ZWJ / LRM / RLM / ALM; Arabic-Indic digits become 0-9 as Arrabha's store
writes them), at most :data:`MAX_CHARS` characters, every placeholder / tag of the current line kept and none added,
every number kept, the same number of line breaks, no link / e-mail / @handle / phone number, some Arabic. Each refusal
is one plain Arabic sentence that names what is wrong. At most :data:`DAY_CAP` a day from this PC.

What leaves the PC: the game id, the installed translation version, the line id, the report reason, the suggestion
format (1), 8 hex digits of a hash of the Arabic he saw (``base``: which wording the suggestion replaces), the optional
reason code and the text he typed. Never the line's current Arabic, a name, a path or anything about the PC.
«اقتراحاتي» keeps what was sent here (``suggestions.json``, this PC only) and works out its fate from the installed
index: after an update the line id's Arabic either is his text (applied), changed otherwise, did not change, or is gone.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
import unicodedata
from collections import Counter
from urllib.parse import quote

from . import installer, linereports
from .common import LibraryError, fold, home, write_json
from .popular import _HANDLE, _LINK, _PHONE

log = logging.getLogger("arrabha_library")
FORMAT = 1                           # the fragment's ``sv`` and the note cell's second field
WHY = ("meaning", "grammar", "gender", "english", "context", "other")
WHY_AR = {"meaning": "خطأ في المعنى", "grammar": "إملاء أو نحو", "gender": "مذكر/مؤنث",
          "english": "كلمة بقيت بالإنجليزية", "context": "لا يناسب المكان", "other": "غير ذلك"}
REASON_OF = {"meaning": "wrong", "grammar": "spelling", "gender": "wrong", "english": "english", "context": "wrong",
             "other": "wrong", "": "wrong"}      # the report reason a suggestion carries when none was picked
MAX_CHARS = 300                      # the address must stay under MAX_URL with 6 characters per encoded Arabic letter
MAX_URL = 2000                       # what Windows' "open this link" carries safely
DAY_CAP = 10                         # suggestions a day from this PC (both kinds)
KEEP = 200                           # «اقتراحاتي» keeps the newest
MAX_FREE_CURRENT = 400               # free text: the line as he sees it
KEEP_CF = {"‌", "‍", "‎", "‏", "؜"}    # ZWNJ, ZWJ, LRM, RLM, ALM: Arabic text needs them
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_AR = re.compile("[ء-يٱ-ۓۺ-ۿݐ-ݿ]")
# the atoms of a game line that must survive untouched: Arrabha's own rules (engines' tokens_of / unity arabic.py):
# rich-text tags, BBCode, format placeholders, escapes, RPG Maker codes, Ren'Py text tags and substitutions
TOKEN_RE = re.compile(
    r"</?[A-Za-z][\w\-]*(?:[= ][^<>\n]*)?/?>|<#[0-9A-Fa-f]{3,8}>"
    r"|\{\{[A-Z]\}\}|\{\d+(?:[,:][^{}]*)?\}|\{\[[^\]]+\]\}|\{/?[A-Za-z_][\w.]*(?:=[^{}]*)?\}|\$\{\w+\}"
    r"|\$[A-Z][A-Z0-9_]*\$|%[-+#0]*\d*(?:\.\d+)?[sdifxXeEgGcu%]|%\d+\$[sd]"
    r"|\\[A-Za-z]{1,3}\[[^\]\n]{0,20}\]|\\[nrt{}|.!<>^$]"
    r"|\[/?[A-Za-z_][\w]*(?:=[^\]\n]*)?\]")
_MARKUP = "<>{}[]\\"
_NUM = re.compile(r"\d+")
_LOCK = threading.Lock()

CHANNEL_OFF_AR = "اقتراح التصحيح غير متاح لهذا التعريب الآن."
NOT_INSTALLED_AR = "ثبّت التعريب أولاً، ثم اقترح التصحيح."
LONG_LINE_AR = "هذا السطر أطول من أن يُقترح تصحيحه من هنا. بلّغ عنه بدلاً من ذلك، وصانع التعريب يراجعه."
TOO_LONG_FOR_GITHUB_AR = "السطر واقتراحك أطول مما تحمله صفحة GitHub. اختر «انسخ النص» والصقه حيث تراسلنا."
DAY_CAP_AR = f"أرسلت {DAY_CAP} اقتراحات اليوم، وهذا أقصى ما نرسله في يوم. أكمل غداً، وشكراً لمساعدتك."


# ---------------------------------------------------------------- the text itself
def tokens(text: str) -> list[str]:
    return TOKEN_RE.findall(text or "")


def _plain(text: str) -> str:
    """The text without its tokens (numbers and markup characters are judged outside them)."""
    return TOKEN_RE.sub(" ", text or "")


def numbers(text: str) -> Counter:
    return Counter(n.lstrip("0") or "0" for n in _NUM.findall(_plain(str(text or "").translate(_DIGITS))))


def clean(text: str, current: str = "") -> tuple[str, bool]:
    """(the suggestion as plain text, whether invisible / control characters were removed). Line breaks stay only
    when the current line has them; a tab becomes a space; Arabic-Indic digits become 0-9; the ends are trimmed."""
    t = unicodedata.normalize("NFC", str(text or "")).replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    if "\n" not in (current or ""):
        t = " ".join(t.split("\n"))
    keep_pua = {c for c in current or "" if unicodedata.category(c) == "Co"}      # a game font's icon glyphs
    out, removed = [], False
    for c in t:
        cat = unicodedata.category(c)
        if c == "\n" or c in KEEP_CF or c in keep_pua:
            out.append(c)
        elif cat in ("Cc", "Cf", "Cs", "Cn", "Co"):
            removed = True
        else:
            out.append(c)
    s = "".join(out).translate(_DIGITS)
    s = "\n".join(re.sub(r" {2,}", " ", x).strip() for x in s.split("\n")).strip()
    return s, removed


def _names(items) -> str:
    return "، ".join(f"«{x}»" for x in list(dict.fromkeys(items))[:6])


def problems(current: str, text: str) -> list[str]:
    """Plain Arabic reasons why ``text`` (already :func:`clean`) cannot replace ``current``; [] = it can."""
    cur, out = str(current or ""), []
    if not text.strip():
        return ["اكتب تصحيحك للسطر أولاً."]
    if len(text) > MAX_CHARS:
        out.append(f"اقتراحك أطول من {MAX_CHARS} حرف. اختصره.")
    elif cur and len(text) > 2 * len(cur) + 40:
        out.append("اقتراحك أطول بكثير من السطر نفسه، وقد لا يتسع له مكانه في اللعبة. اختصره.")
    if cur and text == unicodedata.normalize("NFC", cur).translate(_DIGITS).strip():
        out.append("لم تغيّر شيئاً في السطر بعد.")
    if _AR.search(cur) and not _AR.search(text):
        out.append("اكتب التصحيح بالعربية.")
    have, need = Counter(tokens(text)), Counter(tokens(cur))
    missing = list((need - have).elements())
    extra = list((have - need).elements())
    if missing:
        out.append("احتفظ بهذه الرموز كما هي في السطر، فاللعبة تحتاجها: " + _names(missing) + ".")
    if extra:
        out.append("أضفت رموزاً ليست في السطر، واللعبة لا تعرفها: " + _names(extra) + ".")
    pc, pt = Counter(c for c in _plain(cur) if c in _MARKUP), Counter(c for c in _plain(text) if c in _MARKUP)
    if not extra and pt - pc:
        out.append("التصحيح نص عادي فقط: احذف " + _names((pt - pc).elements()) + ".")
    lost = list((numbers(cur) - numbers(text)).elements())
    if lost:
        out.append("أبقِ هذه الأرقام في السطر: " + _names(lost) + ".")
    if text.count("\n") != cur.count("\n"):
        out.append(f"أبقِ عدد أسطر النص كما هو ({cur.count(chr(10)) + 1}).")
    pl = _plain(text)
    for rx in (_LINK, _HANDLE, _PHONE):
        m = rx.search(pl)
        if m and m.group(0).strip() not in cur:
            out.append("لا تكتب روابط أو بريداً أو حسابات أو أرقام هواتف: الاقتراح يُنشر للعموم.")
            break
    return out


def base_of(current: str) -> str:
    """Which wording the suggestion replaces: 8 hex digits of sha256 over the UTF-8 of the index's Arabic, as is."""
    return hashlib.sha256(str(current or "").encode("utf-8")).hexdigest()[:8]


# ---------------------------------------------------------------- the addresses
def site_url(gid: str, version: str, line: str, reason: str, text: str, why: str, base: str) -> str:
    """The report page (query as today, so an older page still sends the report) + the suggestion in the fragment."""
    u = linereports.report_url(gid, version, line, reason)
    frag = f"sv={FORMAT}&b={base}" + (f"&w={why}" if why else "") + "&s=" + quote(text, safe="")
    return u + "#" + frag


def free_url(game: dict, journal: dict | None, seen: str, text: str, why: str) -> str:
    from . import catalog
    return catalog.report_url(game, journal, wrong=seen, right=text, why=WHY_AR.get(why, ""))


# ---------------------------------------------------------------- «اقتراحاتي» (this PC only)
def path():
    return home() / "suggestions.json"


def _read() -> dict:
    try:
        d = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def load() -> list[dict]:
    items = _read().get("items")
    return [x for x in items if isinstance(x, dict) and isinstance(x.get("n"), int)][-KEEP:] \
        if isinstance(items, list) else []


def _sent_today() -> int:
    """Today's count, kept apart from the list: deleting an item from «اقتراحاتي» never gives a send back."""
    day = _read().get("day")
    return day[1] if isinstance(day, list) and len(day) == 2 and day[0] == today() and isinstance(day[1], int) else 0


def _save(items: list[dict], sent: int | None = None) -> None:
    write_json(path(), {"items": items[-KEEP:], "day": [today(), _sent_today() if sent is None else sent]})


def today() -> str:
    return time.strftime("%Y-%m-%d")


def left_today() -> int:
    return max(0, DAY_CAP - _sent_today())


def record(item: dict) -> dict:
    with _LOCK:
        items = load()
        if left_today() <= 0:
            raise LibraryError(DAY_CAP_AR, "suggest_cap")
        for x in items:
            if x.get("id") == item["id"] and x.get("l") == item["l"] and x.get("s") == item["s"] \
                    and (item["l"] or x.get("ar0") == item["ar0"]):
                raise LibraryError("أرسلت هذا الاقتراح نفسه لهذا السطر من قبل. تجده في «اقتراحاتي».", "suggest_dup")
        item = dict(item, n=max([x["n"] for x in items] + [0]) + 1, t=time.strftime("%Y-%m-%d %H:%M"))
        items.append(item)
        _save(items, _sent_today() + 1)
    return item


def mark(n: int, state: str) -> dict:
    with _LOCK:
        items = load()
        it = next((x for x in items if x["n"] == n), None)
        if it is None:
            raise LibraryError("لم نجد هذا الاقتراح في «اقتراحاتي».", "no_suggestion")
        it["state"] = state
        _save(items)
    return it


def forget(n: int) -> None:
    with _LOCK:
        items = load()
        _save([x for x in items if x["n"] != n])


def find(n: int) -> dict:
    it = next((x for x in load() if x["n"] == n), None)
    if it is None:
        raise LibraryError("لم نجد هذا الاقتراح في «اقتراحاتي».", "no_suggestion")
    return it


def fate(item: dict) -> dict:
    """{"fate": queued | opened | copied | applied | changed | unchanged | gone, "version": installed version}: from
    this PC's installed translation only. A line id keeps its id across translation edits (Arrabha's rule), so after
    an update its Arabic tells what became of the suggestion."""
    state = str(item.get("state") or "opened")
    out = {"fate": state, "version": ""}
    if item.get("kind") != "line":
        return out
    try:
        j = installer.load_journal(str(item.get("id") or ""))
    except Exception:  # noqa: BLE001 - a broken journal: the stored state only
        j = None
    if not isinstance(j, dict) or j.get("state") not in ("installed", "disabled"):
        return out
    ver = str(j.get("version") or "")
    if not ver or ver == item.get("v"):
        return out
    rows = linereports.load(str(item["id"]), j)
    if not rows:
        return out
    ars = [r[1] for r in rows if r[0] == item.get("l")]
    out["version"] = ver
    sug = str(item.get("s") or "")
    if not ars:
        out["fate"] = "gone"
    elif sug in ars:
        out["fate"] = "applied"
    elif item.get("ar0") in ars:                # before the folded test: a hamza / ة fix on an untouched line
        out["fate"] = "unchanged"
    elif any(fold(a) == fold(sug) for a in ars):
        out["fate"] = "applied"
    else:
        out["fate"] = "changed"
    return out


def listing(gid: str = "", names: dict | None = None) -> dict:
    names = names or {}
    items = load()
    shown = []
    for x in reversed(items):
        if gid and x.get("id") != gid:
            continue
        shown.append({k: x.get(k) for k in ("n", "kind", "id", "v", "l", "ar0", "s", "w", "t", "state")}
                     | fate(x) | {"name_ar": names.get(x.get("id"), x.get("id")), "why_ar": WHY_AR.get(x.get("w") or "", "")})
    return {"ok": True, "items": shown, "left_today": left_today(), "day_cap": DAY_CAP}


def counts() -> dict[str, int]:
    """{game id: how many suggestions «اقتراحاتي» holds}: one read for the whole list."""
    out: dict[str, int] = {}
    for x in load():
        gid = str(x.get("id") or "")
        out[gid] = out.get(gid, 0) + 1
    return out


# ---------------------------------------------------------------- the check and the send (server: /api/suggest_*)
def _line(gid: str, line: str, base: str) -> tuple[dict, str]:
    """(the journal, the Arabic of that line in THIS install's index); the base picks among the line id's wordings."""
    j = linereports._journal(gid)
    if not j or j.get("state") not in ("installed", "disabled"):
        raise LibraryError(NOT_INSTALLED_AR, "not_installed")
    rows = linereports.load(gid, j)
    if not rows:
        raise LibraryError(linereports.NO_INDEX_AR, "no_index")
    ars = [r[1] for r in rows if r[0] == line] if linereports.LINE_ID_RE.match(line or "") else []
    if not ars:
        raise LibraryError("لم نجد هذا السطر في تعريبك المثبّت. ابحث عنه من جديد.", "no_line")
    return j, next((a for a in ars if base_of(a) == base), ars[0])


def check(game: dict, body: dict, enabled: bool) -> dict:
    """What the dialog shows before anything is sent: the cleaned text, the problems (plain Arabic), exactly what
    would leave this PC. Raises only when there is nothing to suggest on (not installed, no such line, switched off)."""
    gid = game["id"]
    text0 = str(body.get("text") or "")[:4 * MAX_CHARS]
    why = str(body.get("why") or "")
    if why not in WHY:
        why = ""
    line = str(body.get("line") or "")
    if line:
        if not enabled:
            raise LibraryError(CHANNEL_OFF_AR, "suggest_off")
        j, current = _line(gid, line, str(body.get("base") or ""))
        reason = str(body.get("reason") or "")
        if reason not in linereports.REASONS:
            reason = REASON_OF[why]
        text, stripped = clean(text0, current)
        probs = [LONG_LINE_AR] if len(current) > MAX_CHARS else problems(current, text)
        ver, base = str(j.get("version") or ""), base_of(current)
        url = ""
        if not probs:
            url = site_url(gid, ver, line, reason, text, why, base)
            if len(url) > MAX_URL:
                probs, url = ["اقتراحك أطول مما تحمله صفحة الإرسال. اختصره قليلاً."], ""
        sends = [["اللعبة", gid], ["نسخة التعريب", ver], ["رقم السطر", line],
                 ["سبب البلاغ", linereports.REASON_AR[reason]], ["سبب الاقتراح", WHY_AR.get(why, "لم تختر")],
                 ["بصمة قصيرة للسطر الحالي", base], ["تصحيحك", text]]
        return {"ok": True, "kind": "line", "current": current, "clean": text, "stripped": stripped,
                "problems": probs, "sends": sends, "left_today": left_today(), "url": url, "version": ver,
                "line": line, "base": base, "reason": reason, "why": why}
    j = installer.load_journal(gid) or {}
    if j.get("state") not in ("installed", "disabled"):
        raise LibraryError(NOT_INSTALLED_AR, "not_installed")
    current, _ = clean(str(body.get("current") or "")[:4 * MAX_FREE_CURRENT])
    text, stripped = clean(text0, current)
    probs = (["اكتب السطر كما تراه في اللعبة أولاً."] if not current.strip() else
             [f"اكتب السطر كما تراه في أقل من {MAX_FREE_CURRENT} حرف."] if len(current) > MAX_FREE_CURRENT else []) \
        + (problems(current, text) if current.strip() else [])
    github_ok = not probs and len(free_url(game, j, current, text, why)) <= MAX_URL   # else: copy only
    sends = [["اللعبة", game.get("name_en") or gid], ["نسخة التعريب", str(j.get("version") or "")],
             ["رقم نسخة اللعبة (build)", str(j.get("build_id") or game.get("build_id") or "")],
             ["السطر كما تراه", current], ["تصحيحك", text], ["سبب الاقتراح", WHY_AR.get(why, "لم تختر")]]
    return {"ok": True, "kind": "free", "current": current, "clean": text, "stripped": stripped, "problems": probs,
            "sends": sends, "left_today": left_today(), "version": str(j.get("version") or ""), "why": why,
            "github_ok": github_ok, "journal": j}


def send(game: dict, body: dict, enabled: bool, open_fn) -> dict:
    """Checks again (the page's check is only a preview), keeps it in «اقتراحاتي», then opens the site's page (a line),
    the prefilled GitHub issue (free text, ``via`` github) or gives the text to copy (``via`` copy); ``later``: kept
    as «لم يُرسل بعد» to open from «اقتراحاتي» when the internet is back."""
    c = check(game, body, enabled)
    if c["problems"]:
        raise LibraryError(" ".join(c["problems"]), "suggest_bad")
    later = body.get("later") is True
    item = {"kind": c["kind"], "id": game["id"], "v": c["version"], "l": c.get("line", ""), "ar0": c["current"],
            "s": c["clean"], "w": c["why"], "r": c.get("reason", ""), "b": c.get("base", "")}
    if c["kind"] == "line":
        item = record(dict(item, state="queued" if later else "opened"))
        if not later:
            open_fn(c["url"])
        return {"ok": True, "item": item, "opened": not later}
    via = str(body.get("via") or "copy")
    if via == "github" and not c["github_ok"]:
        raise LibraryError(TOO_LONG_FOR_GITHUB_AR, "suggest_long")
    item = record(dict(item, state="queued" if later else "opened" if via == "github" else "copied"))
    if later:
        return {"ok": True, "item": item, "opened": False}
    if via == "github":
        open_fn(free_url(game, c["journal"], c["current"], c["clean"], c["why"]))
        return {"ok": True, "item": item, "opened": True}
    return {"ok": True, "item": item, "opened": False, "text": free_text(game, c)}


def free_text(game: dict, c: dict) -> str:
    """The free-text suggestion to paste where he writes to us (the same shape as the GitHub issue's body)."""
    return "\n".join([f"اقتراح تصحيح في تعريب لعبة «{game['name_ar']}» ({game.get('name_en', '')})",
                      f"نسخة التعريب: {c['version'] or '؟'}", f"سبب الاقتراح: {WHY_AR.get(c['why'], 'لم أختر')}", "",
                      "النص الخاطئ:", c["current"], "", "الصواب:", c["clean"], "", "(أرسلته من «مكتبة عرّبها»)"])


def resend(game: dict, n: int, open_fn) -> dict:
    """«أرسل الآن» in «اقتراحاتي»: the page of a kept suggestion, as it was checked and kept."""
    it = find(n)
    if it.get("id") != game["id"]:
        raise LibraryError("لم نجد هذا الاقتراح في «اقتراحاتي».", "no_suggestion")
    if it.get("kind") == "line":
        reason = str(it.get("r")) if it.get("r") in linereports.REASONS else REASON_OF.get(str(it.get("w") or ""), "wrong")
        why = str(it.get("w") or "") if it.get("w") in WHY else ""
        url = site_url(game["id"], str(it.get("v") or ""), str(it.get("l") or ""), reason, str(it.get("s") or ""),
                       why, str(it.get("b") or ""))
        if len(url) > MAX_URL or not re.fullmatch(r"[0-9a-f]{8}", str(it.get("b") or "")):
            raise LibraryError("لا يمكن إرسال هذا الاقتراح. احذفه واكتبه من جديد.", "no_suggestion")
    else:
        url = free_url(game, installer.load_journal(game["id"]), str(it.get("ar0") or ""), str(it.get("s") or ""),
                       str(it.get("w") or ""))
        if len(url) > MAX_URL:
            raise LibraryError(TOO_LONG_FOR_GITHUB_AR, "suggest_long")
    open_fn(url)
    mark(n, "opened")
    return {"ok": True}
