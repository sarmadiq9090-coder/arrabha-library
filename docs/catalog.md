# Catalog format (`arabic-games.json`)

The app reads the catalog from `https://fastkiwi.app/data/arabic-games.json` (override: env
`ARRABHA_LIBRARY_CATALOG`, a URL or a local file path). Order: the network, then the last good copy saved in
`%LOCALAPPDATA%\ArrabhaLibrary\catalog-cache.json` (the page then shows a warning and «آخر تحديث للفهرس: <date>»).
Every entry is validated on load; an invalid entry is skipped and the reason is logged. A catalog whose
`version` is newer than the app supports (1) is refused.

## Schema

| field | type | required | meaning |
|---|---|---|---|
| `version` (top) | int | yes | format version; this app supports `1` |
| `games` (top) | array | yes | the entries below (at most 2000) |
| `library` (top) | object | no | (`signatures` allowed, see "Publisher signatures") `{"version": "1.2.0", "url": "https://fastkiwi.app/...", "sha256": "<64 hex>", "download": "https://github.com/.../ArrabhaLibrary-Setup-1.2.0.exe", "size": 31457280, "changes_ar": ["..."]}`: when the version (SemVer) is newer than the app's, a banner links to `url`. With `download` (https `.exe` on an allowed host) + `size` (bytes, ≤ 300 MiB) + `sha256`, the banner also offers «نزّل التحديث»: the app downloads it into its data folder (`app-update\`), checks size and sha256, and on the user's press starts it and closes (1.3.2: when the notice is publisher-signed, or, while the app embeds no publisher key, when `download` is exactly `https://github.com/sarmadiq9090-coder/arrabha-library/releases/download/v<version>/ArrabhaLibrary-Setup-<version>.exe` of the notice's own `version`; otherwise it opens the folder and the user starts the file). `changes_ar` (≤ 20 strings ≤ 300): «ما الجديد فيه». |
| `line_suggestions` (top) | int | no | `1`: the site takes «اقترح تصحيحاً» on indexed lines (see "Line suggestions") |
| `upcoming` (top) | array | no | «قريباً»: up to 200 announced translations, NOTHING to download (see "Upcoming") |
| `keys` (top) | array | no | at most 4 next-key statements `{"type": "next-key", "next": <base64 key>, "next_id": <16 hex>, "date", "signatures"}` (see "Publisher signatures") |
| `signatures` | array | no | on an entry and on `library`: the publisher's Ed25519 signatures (see "Publisher signatures"). Ignored while the app embeds no publisher key. |
| `id` | string | yes | `^[a-z0-9][a-z0-9-]{0,63}$`, unique (it names the backup folder) |
| `name_ar`, `name_en` | string | yes | display names (≤ 200 chars) |
| `store` | string | yes | `steam`, `gog`, `epic` or `other` |
| `appid` | digits | steam: yes | Steam app id (`appmanifest_<appid>.acf`) |
| `build_id` | digits | steam copy: yes | the Steam build the translation was tested on. Another build on the PC: install only after an explicit confirm. |
| `version` | string | no | translation version; a change offers «تحديث للتعريب متاح» to installed users |
| `install` | `copy` \| `page` | yes | `copy`: the app installs the zip; `page`: nothing to install from the app (unless `oneclick`, 1.3.2): newer apps show its details in the app and say it cannot be installed from the Library yet; older ones show «افتح صفحته» |
| `oneclick` | object | no | on a `page` entry only: the app installs it itself, see "One-click installs". Apps up to 1.3.1 ignore it and keep «افتح صفحته». |
| `page` | URL | yes | https page on an allowed host. Newer apps never open it in a browser; it is only copied by «شارك هذا التعريب» |
| `note_ar` | string | no | honest note shown on the card (two lines) and in full, marked «ملاحظة المعرّب», in the details (≤ 2000 chars) |
| `zip_url` | URL | copy: yes | https on an allowed host (see below) |
| `mirrors` | array | no | up to 5 https URLs on allowed hosts with the SAME zip (same `sha256`), tried in order only when `zip_url` cannot be reached or answers an HTTP error (never after a sha256 mismatch). |
| `patches` | array | no | up to 5 smaller updates `{from_sha256, url, sha256, size}` made by `tools/make_patch.py`: only the files changed since the version whose zip sha256 is `from_sha256`, plus a list of the sums of every file of this version. A user who has that version kept rebuilds this zip from it (each file checked); anyone else, or on any failure, downloads `zip_url`. `size` ≤ the zip's `size`. See [translators.md](translators.md). |
| `sha256` | hex64 | copy: yes | sha256 of the zip; anything else is refused |
| `size` | int | copy: yes | zip size in bytes (download cap = size + 64 KiB) |
| `removal` | object | copy: yes | `{"delete": [...], "dirs": [...], "restore": [...]}`: plain relative paths. Every file in the zip must be listed in `delete` or `restore`, else the zip is refused. Removal itself is driven by the install journal, not by this list. |
| `detect` | array | no | relative paths that must exist in a game folder the user picks («حدّد مجلد اللعبة»), e.g. `"CatMailCo.exe"`, `"CatMailCo_Data/"` (trailing `/` = folder). Without it a non-Steam folder cannot be chosen. |
| `shots` | array | no | up to 10 `{"before": url, "after": url, "caption_ar": text}` images on allowed hosts (caption ≤ 200 chars, optional). Shown in the card's «صور قبل التعريب وبعده» gallery (scroll-snap, arrow keys), fetched through the app's server (`/api/shot/<id>/<n>/<before|after>`, same rules and 7-day cache as covers) |
| `scope` | string | no | `full` (the whole game) or `menus` (menus only); the page can filter by it |
| `added` | date | no | `YYYY-MM-DD` the translation joined the catalog; «الأحدث» sort and «ما الجديد» |
| `translator` | string | no | ≤ 80 chars, shown as «عرّبها: …» |
| `date` | date | no | `YYYY-MM-DD` of this translation version (credits; also the «الأحدث» sort when `added` is absent) |
| `lines` | integer | no | number of translated lines (credits) |
| `reviewed_pct` | number | no | 0–100, share reviewed by a person (credits) |
| `epic_app` | string | no | Epic `AppName` (store `epic`): found through the launcher's manifests `C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests\*.item` |
| `gog_id` | digits | no | GOG game id (store `gog`): found through `HKLM\SOFTWARE\WOW6432Node\GOG.com\Games\<id>` (`path`) |
| `quality_ar` | string | no | short badge text (≤ 80 chars) |
| `toggle_hint` | bool | no | shows «اضغط Alt+T للتبديل بين العربية والإنجليزية» |
| `tested_builds` | array | no | Steam build ids (digit strings) the translation was tested on. When present it replaces the `build_id` comparison: the card shows «متوافق مع نسختك» on a match, «غير مجرَّب على نسختك» on a mismatch (install then needs the confirm), «نسخة اللعبة غير معروفة» without an appmanifest. A Steam `copy` entry needs `build_id` or `tested_builds`. |
| `known_issues_ar` | array | no | up to 20 short strings (≤ 300 chars), shown in a collapsible «مشاكل معروفة» |
| `enable_ar` | string | no | ≤ 1000 chars: the step the player must take inside the game for the Arabic to show (e.g. «من الإعدادات ← اللغة اختر English»). Shown right after the install and in «التفاصيل». Leave it out when the Arabic shows by itself. |
| `changes_ar` | array | no | up to 20 short strings (≤ 300 chars): what changed in this translation `version`. Shown before «حدّث» and in the game's status window. |
| `cover` | URL | no | card image (https, allowed host). Default: Steam's store header for `appid` (`shared.akamai.steamstatic.com`, then `cdn.akamai.steamstatic.com`), then the first `shots[].after`, then (a game found on this PC) the largest icon of its own exe (read as a resource file, never run; `exeicon.py`), then a styled title block. Images are fetched by the app's own server (`/api/cover/<id>`; image/* only, ≤ 1 MB, cached 7 days), never bundled. |
| `report_url` | URL | no | `https://github.com/<owner>/<repo>/issues/new` for «أبلغ عن خطأ في الترجمة» (default: the FastKiwi site repo). The prefilled issue carries only the game name, id, translation version and build id. |

### One-click installs (`oneclick`, 1.3.2)

Two translations are not a zip of game files: a mod that lives in the game's own per-user mods folder (Prison
Architect), and a game file built from the player's own copy (Click the Button). Their entries keep `"install":
"page"` (apps up to 1.3.1 skip an entry with any other `install` value, and ignore unknown fields, so they keep showing
«افتح صفحته»), and carry `oneclick`, which 1.3.2 reads. An invalid `oneclick` is logged and the entry stays a page
entry; it is never skipped. `oneclick` is inside the signed bytes of the entry; once publisher keys are embedded, a
`mod` / `build` entry is marked «غير موقّع» like a `copy` one, and after the cut-off an unsigned one falls back to its
page.

Common fields: `kind` (`mod` | `build`), `zip_url` (same rules as a copy zip, never an `.exe`), `sha256`, `size`. The
zip is downloaded and checked exactly like a copy zip (allowed hosts, size cap, sha256, the zip safety rules). The
entry must be `steam` with an `appid`; only a Steam copy found through its appmanifest is installed into.

**`mod`**: `mods_dir` names a mods folder the app knows (`catalog.KNOWN_MODS_DIRS`; today only
`%LOCALAPPDATA%/Introversion/Prison Architect/mods`): the catalog cannot point anywhere else. `folder` is the zip's one
top folder (a plain name) and `files` lists every file in the zip, each under `folder/` (anything else in the zip is
refused). The journal's root is the game's settings folder (`%LOCALAPPDATA%\Introversion\Prison Architect`), so a
`mods` folder the app had to create is journaled and removed again; the game folder itself is only read (the process
check: the game and Steam must be closed, as for a copy). The settings folder missing (the game was never run) is the
state `first_run` («شغّل اللعبة مرة واحدة…»); a `folder` already in the mods folder without our journal is `elsewhere`
(never written over). The player then turns the mod on inside the game: put that step in `enable_ar` (shown right after
the install). Tests and real checks: `ARRABHA_LIBRARY_MODS_BASE` replaces `%LOCALAPPDATA%` for these folders.

**`build`**: `format` (`ctbar1`, `arrabha_library/pckbuild.py`), `patch` (its name inside the zip; the zip may also hold
a `*LICENSE.txt`, nothing else), `target` (a file name at the top of the game folder), `from_sha256` / `from_size` (the
game file the patch was made from: one Steam build, `build_id`), `to_sha256` / `to_size` (the file it builds). The app
reads the patch (never runs anything), checks its header against these four values, and installs only when `target` has
exactly `from_sha256`: any other file, whatever the appmanifest says, is refused before any write («نسخة اللعبة عندك لا
تطابق…»), with no «install anyway». It decodes the compressed entries the patch copies from out of the player's file
(pure-Python zstd, `arrabha_library/zstd.py`; each decoded buffer checked against its sha256 in the patch), builds the
new file in memory and checks `to_sha256`, then backs up the original into `backups/<id>/` (checked), writes the journal
and replaces the file through a checked temp copy, like any install; removal puts the original back only while the file
is still the one we wrote. `target` already equal to `to_sha256` without our journal (the published installer was used)
is `elsewhere`: left alone, the player is told how to remove it that way.

For both kinds the page offers install, check («افحص التعريب»), update (remove, then install the new version, the old
one put back on failure) and removal; disable, play-in-English, the previous version, repair, adopt and download-only are
refused (`not_for_kind`).

### Upcoming («قريباً»)

`"upcoming": [{"id", "name_ar", "name_en", "store", "appid", "note_ar", "expected", "epic_app", "gog_id"}]`: games
being translated now. `id`, `name_ar`, `name_en`, `store` follow the entry rules (`appid` required for `steam`);
`note_ar` ≤ 1000 chars, `expected` `YYYY-MM` or `YYYY-MM-DD` (both optional); `epic_app` / `gog_id` only to tell
whether the player owns the game. Any other key is ignored (an item never carries a download). Give the item the SAME
`id` the published entry will have: an id that is already an entry in `games` is dropped from «قريباً», and the
players who pressed «أخبرني حين تجهز» are told once (the in-app banner, and the daily start-with-Windows check's
notification). A bad item is skipped (and logged); a bad `upcoming` never affects `games`. Apps up to 1.2.1 ignore
the key (an unknown top-level key is never an error), so it can be published at any time. `tools/check_catalog.py` fails
on an item the app would skip.

### Line suggestions («اقترح تصحيحاً لهذا السطر», 1.3.0)

`"line_suggestions": 1` (top level, optional) says the site's `games/report-line/` page takes suggestions of format 1.
Without it (or with any other value) the app shows «اقترح تصحيحاً» only as free text for translations without
`arrabha-lines.json` (the prefilled GitHub issue below); with it, also on every line of an installed index. Apps up to
1.2.1 ignore the key. Publish it only once the site's page and sync handle format 1.

The suggestion travels on the line-report channel and never changes what an older part reads:

1. **Library → page.** The address of a plain report, unchanged (`?id=<game>&v=<version>&l=<line id>&r=<reason>`),
   plus a fragment the browser never sends to a server: `#sv=1&b=<base>&w=<why>&s=<text>`. `sv` = 1; `b` = the first
   8 hex digits of sha256 over the UTF-8 bytes of the line's Arabic exactly as in the installed `arrabha-lines.json`
   (which wording the suggestion replaces: one line id can carry more than one); `w` = optional, one of `meaning`
   (خطأ في المعنى), `grammar` (إملاء أو نحو), `gender` (مذكر/مؤنث), `english` (كلمة بقيت بالإنجليزية), `context`
   (لا يناسب المكان), `other` (غير ذلك); `s` = the text, percent-encoded UTF-8. `r` is the reason picked in «بلّغ عن
   سطر خاطئ», else derived from `w` (`grammar` → `spelling`, `english` → `english`, anything else or none → `wrong`).
   The whole address is at most 2000 characters. An old page ignores the fragment and sends the plain report.
2. **Page → form.** The game-name cell stays byte-identical (`@line|<id>|<version>|<line id>|<reason>`, so an old
   sync still counts the report); the note cell (`entry.731059280`, empty today for `@line` rows) carries
   `@sg|1|<line id>|<base>|<why or empty>|<text>`, where `<text>` is everything after the fifth `|` (it may
   itself hold `|`, e.g. in `\|`). The page must show the text before sending and re-check it (below); the sync keeps
   a suggestion only when the note's line id equals the cell's and the cell itself is a valid report.
3. **Sync → public data.** A separate file, `data/line-suggestions.json`, never `line-reports.json` (an old Arrabha
   rejects that file whole above 2 MiB): `{"format": 1, "updated": "YYYY-MM-DD", "games": {<id>: {<version>: {<line
   id>: [{"ar": <text>, "base": <8 hex>, "why": <code or "">, "count": <n>}]}}}}`, the same damping as the reports
   (a burst counts once, per line per day, per game per day), identical texts merged (`count`), at most 3 per line by
   count, 200 lines per game, 10 versions per game.

**The text's rules** (the app applies them before anything is sent; the page, the sync and Arrabha must apply them
again, the text being untrusted end to end): NFC; control characters and format characters removed except ZWNJ, ZWJ,
LRM, RLM and ALM (U+200C, U+200D, U+200E, U+200F, U+061C); a tab becomes a space; line breaks only where the current
line has them, and the same count; Arabic-Indic digits become 0-9; at most 300 characters and at most twice the line
plus 40; some Arabic when the line has Arabic; not the line unchanged; every tag / placeholder of the current line
kept and none added (Arrabha's token rules: rich-text and BBCode tags, `{0}`, `{name}`, `%s`, `%1$s`, `${x}`, `$X$`,
`\n`, RPG Maker `\N[1]`, Ren'Py `[name]` / `{i}`); every number kept (by value); no `< > { } [ ] \` outside those
tokens; no link, e-mail, @handle or phone-like number (`popular.py`'s rules). A line whose Arabic is longer than 300
characters is not offered (report it instead). At most 10 suggestions a day from one PC (`suggestions.json`, which
also feeds «اقتراحاتي»).

**Free text** (no index): the prefilled GitHub issue of «أبلغ عن خطأ» with `سبب الاقتراح: <reason>` after `build_id`
and the two fields Arrabha's player reports already read filled in: `النص الخاطئ:` (the line as the player typed it)
and `الصواب:` (his correction), the same rules applied against the typed line.

### Allowed hosts

Exact host names, https only, port 443, no `user@`: `github.com`, `objects.githubusercontent.com`,
`release-assets.githubusercontent.com`, `fastkiwi.app`. Every redirect hop is checked again.
The site's game data (`ratings.json`, `game-requests.json`; 1.3.1) is read from exactly
`https://raw.githubusercontent.com/sarmadiq9090-coder/sarmadiq9090-coder.github.io/game-data/data/<name>.json` (the
branch the site's sync publishes to; no other path of that host, never for a download), and from
`https://fastkiwi.app/data/<name>.json` (frozen) only when that fails and no copy is saved yet.
Steam's image hosts (`shared.` / `cdn.` × `akamai` / `fastly` / `cloudflare` `.steamstatic.com`) are used only for card
images (GET, image/* only, ≤ 1 MB). Newer Steam apps keep their header under a hashed folder, so when the plain
`header.jpg` paths fail the app reads `header_image` from `https://store.steampowered.com/api/appdetails?appids=<appid>&filters=basic`
(JSON only, the image URL must be on a Steam image host).
The same `appdetails` endpoint (`filters=basic&l=english`, JSON only, ≤ 4 MiB) answers «حالة العربية في كل ألعابي»:
for Steam games found on this PC that the catalog does not translate, the app reads `supported_languages` (Arabic
listed = official Arabic; `Arabic<strong>*</strong>` = with full audio; the store does not separate interface text
from subtitles). One appid per request and nothing else (no account, no cookie), only when that list is opened, one
request at a time at least 1.5 s apart, at most 60 an hour, a 30-minute pause after HTTP 429/403; answers are kept
7 days in `steam-lang.json` (the list works offline from them). Off with the setting «اسأل متجر Steam هل في ألعابي
عربية رسمية» (`lang_lookup`). Epic / GOG games are "unknown". Covers of games outside the catalog
(`/api/cover/steam-<appid>`, `epic-…`, `gog-…`) are only their exe icon, read on this PC: no request.
`api.github.com` is used only to read a release asset's public `download_count` («نُزّل N مرة») when `zip_url`
is `https://github.com/<owner>/<repo>/releases/download/<tag>/<file>` (no token, cached 24 h, hidden on any error).

A **local** catalog file (tests, demos) may give `zip_url` as a plain relative path; it resolves beside the catalog.
A network or cached catalog never accepts a local path.

### The zip

* Its root is the game's install folder (the folder named by `installdir` in the appmanifest, or the folder the
  user picked). `Data/strings.txt` in the zip is written to `<game>/Data/strings.txt`.
* Refused: absolute paths, `..`, drive letters, Windows reserved names (`CON`, `NUL`, `COM1`…), names ending in a
  dot or a space, `~`, symlinks, encrypted members, duplicate names (case-insensitive), more than 20000 files,
  more than 8 GiB unpacked, abnormal compression ratios.
* `اقرأني.txt` at the root is never installed; «نزّل الملف فقط» shows it as the manual steps.
* Nothing from the zip is ever executed.
* Its file types follow "File types" below (1.3.3).

### File types (1.3.3)

Checked on every file an entry writes (a `copy` or `mod` zip's files, a `build` entry's `target`) after the checks
above and before anything is written into the game folder; on a failure the whole install (or update, or «ارجع للنسخة
السابقة»: checked before the installed version is removed) is refused with «ملف التعريب يحوي برنامجاً أو ملفاً من نوع
لا نسمح به، فرفضناه ولم نغيّر شيئاً.» (code `file_type`, detail = the path). `tools/check_catalog.py` applies the
name rules to the files the entry declares (`removal.delete` / `restore`, `oneclick.files`, `target`) with or without
`--download`, and the loader bytes with `--download`; `tools/make_translation.py` applies both to the zip it makes
(`arrabha_library/zipcheck.py`, `arrabha_library/loaderpins.py`). The type is the last suffix of the file name; a
suffix with any non-ASCII character is refused (`.ſcr` upper-cases to `.SCR`), and the suffix is compared lower-cased,
case-folded and upper-cased.

* **Programs, never** (any kind, any folder): `.exe` `.com` `.scr` `.pif` `.bat` `.cmd` `.msi` `.msp` `.mst` `.ps1`
  `.psm1` `.psd1` `.ps1xml` `.psc1` `.vbs` `.vbe` `.jse` `.wsf` `.wsh` `.wsc` `.wsb` `.sct` `.hta` `.lnk` `.url`
  `.scf` `.reg` `.cpl` `.msc` `.inf` `.sys` `.drv` `.ocx` `.jar` `.application` `.appref-ms` `.gadget` `.appx`
  `.appxbundle` `.msix` `.msixbundle` `.appinstaller` `.chm` `.settingcontent-ms` `.library-ms` `.search-ms` `.xll`
  `.xbap` `.diagcab` `.pyw` `.pyz` `.pyzw` `.pyc` `.iso` `.img` `.vhd` `.vhdx`.
* **Code** (`.dll` `.so` `.dylib` `.asi` `.node` `.pyd` `.py` `.pyo` `.rpy` `.rpyc` `.rpym` `.rpymc` `.rpa` `.rvdata`
  `.rvdata2` `.rxdata` `.js` `.mjs` `.cjs` `.html` `.htm` `.asar` `.lua` `.luac` `.class`): refused, except where the
  entry's kind needs it. Only `copy` has such places today, the Unity route (BepInEx + XUnity.AutoTranslator, Mono or
  IL2CPP):
  * **The loader, pinned.** `winhttp.dll`, `doorstop_config.ini` and `.doorstop_version` at the top, and every file
    under `BepInEx/core/`, `BepInEx/patchers/`, `dotnet/`, `BepInEx/plugins/XUnity.AutoTranslator/` and
    `BepInEx/plugins/XUnity.ResourceRedirector/`, must be a file of one of the official releases «عرّبها» installs,
    at its own path and with its sha256 (`loaderpins.py`: BepInEx 5.4.23.6 win x64, BepInEx 6.0.0-be.793+dbc82f0
    Unity.IL2CPP win x64, XUnity.AutoTranslator 5.6.3.1 for BepInEx and for BepInEx-IL2CPP; XUnity's online
    `Translators/` folder is not in the table, so it is refused). Any other file there, or other bytes, is refused.
  * **The translator's own plugin, not pinned.** A `.dll` anywhere else under `BepInEx/plugins/` (e.g.
    `BepInEx/plugins/Arrabha.Rtl/Arrabha.Rtl.dll`) is accepted by name only. **It is still code that the game runs**:
    today it is covered only by the catalog review before an entry is published; a later release covers it with
    the publisher signature (an entry's signed bytes include its zip's sha256).
  * **Proxy names, never** outside the pinned table: `version.dll` `dinput8.dll` `winmm.dll` `dxgi.dll` `d3d11.dll`
    `xinput1_3.dll` `dsound.dll` `winhttp.dll` at any depth (Windows or the game loads them by themselves), and `.asi`.
  * A `mod` or `build` entry writes no code. A `.dll` anywhere else (e.g. a replaced
    `Game_Data/Managed/Assembly-CSharp.dll`) is refused.
* **Not yet:** Ren'Py (`.rpy` / `.rpyc` / `.rpa`), RPG Maker (`.rvdata2` / `.rxdata`, `.js` plugins, `.html`),
  Electron (`.asar`), Lua or Python: no published translation ships them, so they are refused. The first translation
  that needs one gets its place (pinned where it is a loader) in a new app release, before its entry is published.
* Anything else (text, images, fonts, configs, game data files) is allowed as before. A new loader release (a newer
  BepInEx or XUnity) needs `loaderpins.py` regenerated from its official zip in an app release first.

## Publisher signatures

Arrabha's «انشر» signs each entry it publishes on the owner's PC (its key never leaves that PC; design 2026-12-10).
This is the trust anchor for entries and the app's own update; the whole-file `.sig` below stays as it is.

* **Format**: `"signatures": [{"key": "<first 16 hex of sha256(public key)>", "ed25519": "<base64 of 64 bytes>"}]`,
  1 to 4 items; one valid signature by a trusted key is enough (`key` is only a hint). Signed bytes: a domain tag,
  then the canonical JSON of the object WITHOUT its `signatures` (keys sorted, `,` / `:` with no spaces, UTF-8, ASCII
  keys; floats, `null` and integers of 2^53 or more are never signed). Tags: `arrabha-catalog-entry-v1\n` (an entry),
  `arrabha-library-release-v1\n` (the top-level `library`), `arrabha-next-key-v1\n` (a next-key statement). The whole
  entry is covered, including fields added later.
* **Keys**: `PUBLISHER_PUBKEYS` in `arrabha_library/catalog.py` (base64 of 32 bytes; from `python -m arrabha.signing
  export-public` on the owner's PC). Trusted = those + the `next` key of each valid next-key statement in the top-level
  `keys` signed by a trusted key (planned rotation).
* **Empty `PUBLISHER_PUBKEYS`** (1.2.1 as shipped): signatures are not looked at; every entry shows and installs
  exactly as before, with no mark. Older apps ignore the field too (an unknown field is never an error).
* **With a key**, checked on the RAW entry before `validate_entry`:
  * a signature that is present but does not verify (changed content, wrong key, malformed, more than 4): the entry is
    skipped, and the app says «تجاهلنا تعريباً لأن توقيعه لا يطابق محتواه.»;
  * an unsigned `copy` entry: shown and installable as before, marked «غير موقّع» (its title: «لم يُوقَّع هذا التعريب
    بمفتاح ناشر عرّبها بعد، ويمكنك تثبيته كما من قبل.»); «التفاصيل» says «موقّع من ناشر عرّبها» for a signed one;
  * `signed-seen.json` (data folder) remembers each id seen signed with its highest version: that id is never shown
    unsigned again, and a signed version older than it is refused (rollback guard). Only the network catalog and its
    cache update it; local files and `tools/check_catalog.py` never do;
  * `page` entries install nothing: never marked and exempt from the cut-off.
* **Cut-off**: `REQUIRE_SIGNED = True` (the first release after every `copy` entry is signed) hides unsigned `copy`
  entries: «لم نعرض تعريباً غير موقّع.»
* **The app's own update**: the installer is started by the app (after «ثبّت الآن») only when the `library` notice
  carries a valid publisher signature (its `download`, `size` and `sha256` are inside the signed bytes); a notice whose
  signature does not verify is ignored; an unsigned one works as before (download, then the user starts the file).
* `tools/check_catalog.py`: a bad signature fails, an unsigned entry is a warning (until the cut-off).

## Signature (whole file)

A `sha256` in the catalog only proves the zip is the one the catalog names; whoever can change the catalog (a
compromised GitHub or site account) could name a malicious zip with a matching hash. So the app can require the
catalog to be signed with the owner's Ed25519 key (RFC 8032, verified in pure Python: `arrabha_library/ed25519.py`).

* **Format**: `<catalog URL>.sig` (e.g. `https://fastkiwi.app/data/arabic-games.json.sig`) is the ASCII base64 of the
  64-byte Ed25519 signature over the **exact bytes** of the catalog file as served (no re-serialisation: sign the
  file after its last edit, and publish both together). A trailing newline is fine. During a key rotation the file may
  hold up to 4 lines, one signature per line; one valid line is enough. Fetched from the same allowed hosts, at most
  1 KiB, 10 s timeout.
* **Keys**: `python tools/catalog_key.py new` prints a private seed and its public key. The seed lives ONLY in the
  GitHub secret `CATALOG_SIGNING_KEY` (the publishing workflow runs `python tools/catalog_key.py sign
  arabic-games.json` with it in the env, which writes `arabic-games.json.sig`); never in a file, a commit or a chat.
  The public key goes into `CATALOG_PUBKEYS` in `arrabha_library/catalog.py`. Check a published pair with
  `python tools/catalog_key.py verify arabic-games.json <pubkey-b64> [arabic-games.json.sig]` (exit 0 / 1).
* **Rotation**: `CATALOG_PUBKEYS` is a tuple; a signature by any key in it is accepted. Ship an app with
  `(old, new)`, publish a `.sig` with both lines while old apps are still around, then sign with the new key only and
  later drop the old key from the tuple. A key that is not valid base64 of 32 bytes verifies nothing (the app does
  not fall back to "unsigned").
* **Empty `CATALOG_PUBKEYS`** (the state until the owner makes a key): no signature is required or fetched; the
  catalog is trusted on its host and TLS alone, as before.
* **On failure** (no `.sig`, unreadable, wrong key, or the catalog bytes changed): handled exactly like a failed
  download. Nothing from the new catalog is used or saved; the app shows the last good copy with «تعذّر التحقق من
  توقيع الفهرس، فلم نعتمد أي شيء جديد منه. نعرض آخر نسخة محفوظة من الفهرس.», or, with no trusted copy, an empty
  list and the same reason.
* **Cache**: `catalog-cache.json` keeps the raw bytes (base64, `raw`) and the `.sig` text (`sig`) and is verified
  again every time it is read (first paint and fallback), so an edited cache file is refused too. An older cache
  (parsed `data` only) or one saved while no key was set is not trusted once a key is set.
* **Local catalog files** (`ARRABHA_LIBRARY_CATALOG` = a path: tests, demos) are exempt, unless a sibling
  `<file>.sig` exists: it is then verified the same way. Tests set the key with `mock.patch.object(catalog,
  "CATALOG_PUBKEYS", (...))`; there is no environment override.

## Example

```json
{
  "version": 1,
  "library": {"version": "1.0.0", "url": "https://fastkiwi.app/downloads/"},
  "games": [
    {
      "id": "cat-mail-co",
      "name_ar": "شركة بريد القطط",
      "name_en": "Cat Mail Co.",
      "store": "steam",
      "appid": "1234560",
      "build_id": "15012345",
      "version": "1.0.0",
      "install": "copy",
      "zip_url": "https://github.com/sarmadiq9090-coder/arabic-games/releases/download/cat-mail-co-1.0.0/cat-mail-co-ar.zip",
      "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
      "size": 1048576,
      "page": "https://fastkiwi.app/game-localizations/cat-mail-co/",
      "note_ar": "كل نصوص اللعبة والقوائم بالعربية.",
      "detect": ["CatMailCo.exe", "CatMailCo_Data/"],
      "shots": [{"before": "https://fastkiwi.app/game-localizations/cat-mail-co/cm-english-menu.jpg",
                 "after": "https://fastkiwi.app/game-localizations/cat-mail-co/cm-arabic-menu.jpg"}],
      "quality_ar": "مراجعة بشرية كاملة",
      "toggle_hint": true,
      "tested_builds": ["15012345", "15099999"],
      "known_issues_ar": ["بعض نصوص لوحة الإعدادات ما زالت بالإنجليزية."],
      "removal": {
        "delete": ["BepInEx/plugins/ArabicText.dll", "CatMailCo_Data/StreamingAssets/ar.json"],
        "dirs": ["BepInEx"],
        "restore": ["CatMailCo_Data/sharedassets0.assets"]
      }
    },
    {
      "id": "one-million-coins",
      "name_ar": "مليون عملة",
      "name_en": "One Million Coins",
      "store": "steam",
      "appid": "2345670",
      "version": "1.0.0",
      "install": "page",
      "page": "https://fastkiwi.app/game-localizations/",
      "note_ar": "يُثبَّت بمثبّته الخاص."
    }
  ]
}
```

(The `appid`, `build_id`, `sha256` and `size` values above are placeholders.)

Top-level `report_url` (optional, same rule as the entry field) is the default for entries without their own. A translation whose `removal.dirs` names a top-level folder (e.g. `BepInEx`, `dotnet`) is refused when that folder already exists in the game and the app has no journal and the translation is not installed by hand there (someone else's mods).

Before downloading, the app refuses a game folder that already has another mod loader it did not install: a top-level
folder from `removal.dirs`, `BepInEx`, `MelonLoader`, `winhttp.dll` / `version.dll` / `dinput8.dll` proxies or a
doorstop (`doorstop_config.ini`, `.doorstop_version`), unless it is this very translation installed by hand (adopt).

Game requests («اطلب تعريب لعبة») open a prefilled issue «طلب تعريب: <name>» with the `game-request` label at the
top-level `report_url` (default: the site repo's issues).
