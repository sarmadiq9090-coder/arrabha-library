# مكتبة عرّبها — Arrabha Library

## بالعربية

برنامج صغير لويندوز يعرض تعريبات الألعاب المنشورة في فهرس fastkiwi.app، ويجد ألعابك في Steam (أو المجلد الذي
تحدّده)، ويثبّت التعريب بأمان ويزيله متى شئت.

نافذته نافذة برنامج لا صفحة ويب: شريط جانبي فيه «ألعابي» و«كل التعريبات» و«لها تحديث» و«قريباً» و«العربية في ألعابي»
و«ما الجديد»، وفي أسفله العملية الجارية و«عندي مشكلة» و«المزيد» و«الإعدادات». الألعاب صفوف قصيرة (صورة واسم وحالة واحدة
وزر واحد) أو أغلفة كبيرة، ومعها بحث (Ctrl+K) وترتيب وتصفية. اختيار لعبة يفتح تفاصيلها في لوحة جانبية: «العب» الأخضر أولاً
بعد التثبيت وبقية الأوامر تحت «المزيد»، وصورة قبل التعريب وبعده بفاصل يُسحب. للبرنامج قائمة زر أيمن خاصة به واختصارات
(اضغط ? لقائمتها)، وF5 يحدّث الفهرس. وفي النافذة الضيقة يصير الشريط أيقونات وتغطي التفاصيل القائمة.

![ألعابي وتفاصيل لعبة مثبّتة](docs/shots/main-light.png)

* يُنزَّل ملف التعريب من GitHub أو fastkiwi.app فقط، ويُتحقق من بصمته (sha256) قبل أي تغيير.
* قبل الكتابة نحفظ نسخة احتياطية من كل ملف سيُستبدل، ونكتب سجلّاً بكل ما نفعله؛ وإن انقطع التثبيت أرجعنا اللعبة
  إلى ما كانت عليه عند التشغيل التالي.
* الإزالة تُرجع ملفات اللعبة الأصلية، ولا تحذف ملفاً تغيّر بعد التثبيت (تخبرك باسمه).
* لا يعمل التثبيت أو الإزالة واللعبة تعمل، أو وSteam يحدّثها (يمكن أن يبقى Steam مفتوحاً).
* «عطّل التعريب» يُرجع اللعبة إلى أصلها ويحفظ ملفات التعريب جانباً، و«فعّل» يعيدها دون تنزيل.
* «ارجع للنسخة السابقة» بعد أي تحديث للتعريب، دون إنترنت.
* «تبنَّ التعريب» لتعريب ثبّتّه يدوياً من قبل، و«أنشئ ملف تشخيص» تراجعه كاملاً قبل حفظه ولا يُرسل تلقائياً.
* لا يشغّل البرنامج أي ملف تعريب نزّله، أبداً. الملف الوحيد الذي قد يشغّله هو مثبّت تحديثه هو، حين تضغط «ثبّت الآن»،
  وبعد التحقق من بصمته وتوقيع ناشر عرّبها على إشعار التحديث (وإن لم يكن موقّعاً يفتح لك المجلد فقط).
* توقيع الناشر: كل تعريب ينشره «عرّبها» يمكن أن يحمل توقيعاً من مفتاح على حاسوب الناشر. حين يُضاف المفتاح إلى البرنامج
  يظهر «غير موقّع» على التعريب الذي لم يُوقَّع بعد (ويُثبَّت كما من قبل)، ويُتجاهل أي تعريب لا يطابق توقيعه محتواه، ولا يُقبل
  تعريب أقدم من نسخة موقّعة رأيتها. «التفاصيل» تعرض «ما الجديد في هذه النسخة» حين يذكره المعرّب.
* يخبرك إن أعاد Steam ملفات لعبة إلى الإنجليزية، ويكتشف نسخ Game Pass ومتجر مايكروسوفت ويشرح لماذا لا يُثبَّت
  عليها التعريب. وفيه صفحة «مساعدة» وشاشة «مساحة التخزين».
* «اطلب تعريب لعبة» يفتح صفحة الطلبات في موقعنا والاسم مكتوب (بلا حساب)، و«الأكثر طلباً» و«شكراً للمعرّبين».
* تقييم التعريب بالنجوم وسبب واحد: «قيّم هذا التعريب» يفتح صفحة التقييم في موقعنا، والتفاصيل تعرض تقييم اللاعبين (مجهول وتقريبي).
  بعد أول «العب» يلي تثبيت التعريب نسأل مرة واحدة فقط لكل لعبة (تنبيه صغير يُغلق ولا يتكرر، ولا يرسل شيئاً بنفسه).
* «اقترح تصحيحاً لهذا السطر»: يكتب اللاعب الترجمة الصحيحة لسطر خاطئ، ويتحقق البرنامج أن رموزه وأرقامه بقيت كما هي
  ويريه ما يُرسل بالضبط قبل الإرسال؛ و«اقتراحاتي» تعرض ما أرسله وهل طُبّق في نسخة أحدث.
* «أخبرني حين يصير معرّباً»، وزر «افتحه في مكتبة عرّبها» في صفحات الموقع (`arrabha://game/<id>`)، و«انقل تعريباتي
  إلى جهاز آخر»، وإعادة التعريب تلقائياً إن أرجعه Steam (اختياري)، وتحديثات أصغر تنزّل التغييرات فقط.
* للمعرّبين: [docs/translators.md](docs/translators.md) وأداتا `make_translation.py` و`make_patch.py`.

التشغيل: `python -m arrabha_library` (تفتح نافذة Edge خاصة بالبرنامج).

## English

A small Windows app (Python 3.12 stdlib only) that lists the Arabic translations in the public catalog, finds the
games via Steam (`HKCU\Software\Valve\Steam` → `libraryfolders.vdf` → `appmanifest_<appid>.acf`) or a folder the
user picks, and installs / removes them reversibly (verified download, backups, an fsync'd journal, rollback of an
interrupted install at the next start). Catalog format: [docs/catalog.md](docs/catalog.md).

The window is a program's frame, not a web page: a side bar of pages (my games, all translations, updates, upcoming,
Arabic status of every game, what's new; the running job, «عندي مشكلة», «المزيد» and settings at its foot), short
rows or large covers with search (Ctrl+K), sort and filter, and the chosen game's details in a side panel (a green
«العب» first once installed, every other action under «المزيد», a draggable before / after picture). Its own
right-click menu and keyboard shortcuts (listed with ?), F5 reloads the data, no browser zoom or menus; a narrow
window collapses the side bar to icons. Screenshots (fake data from `tools/demo_server.py`) in `docs/shots/`.

```
python -m arrabha_library                 # server on 127.0.0.1 + an Edge --app window (own profile)
python -m arrabha_library --no-browser --port 8765
python -m arrabha_library --restore-all [result.json]    # remove every installed translation (uninstaller step)
python -m pytest -q tests                 # or: python -m unittest discover -s tests
python tools/demo_server.py <new-folder> [--slow] [--no-games --installed ""] [--app-update] [--many 1000] [--update-available ID [--auto-failed]] [--hold-job] [--suggestions]   # the UI on fake data only
python tools/build_installer.py [--iss-only]             # Inno Setup per-user installer (needs ISCC.exe)
python tools/check_catalog.py <catalog.json> [--download] [--base-dir DIR]   # fail on any entry the app would skip, a bad zip, sha256/size or removal list
python tools/winget_manifest.py --url <asset URL> --installer <exe>   # winget manifests (docs/distribution.md)
python tools/make_translation.py <folder> --id ... --version ...   # a translator's zip + catalog entry (docs/translators.md)
python tools/make_patch.py <old.zip> <new.zip> --out <patch.zip>   # a smaller update: only the changed files
ruff check . && mypy                      # code checks (settings in pyproject.toml; CI job "lint")
node tests/ui/ui.test.cjs                 # the page in Chromium + axe-core accessibility (npm i --prefix tests/ui playwright axe-core)
```

Env (tests / demos): `ARRABHA_LIBRARY_CATALOG` (URL or file), `ARRABHA_STEAM_LIBS` (os.pathsep-separated library
roots), `ARRABHA_LIBRARY_HOME` (data folder, default `%LOCALAPPDATA%\ArrabhaLibrary`), `ARRABHA_LIBRARY_EDGE=none`,
`ARRABHA_XBOX_DIRS` (Game Pass / Microsoft Store roots instead of `<drive>:\XboxGames`).

Layout: `arrabha_library/` (`catalog.py`, `steam.py`, `installer.py`, `zipcheck.py` (the zip safety check), `net.py`, `counts.py`, `jobs.py`,
`covers.py`, `diagnostics.py`, `stores.py` (Epic / GOG / Game Pass), `storage.py`, `selfupdate.py`, `changes.py`
(«ما الجديد في المكتبة»: add the new version on top), `news.py`, `popular.py` («الأكثر طلباً», followed games), `ratings.py` (stars from the site's `data/ratings.json`, «قيّم هذا التعريب»), `linereports.py` («بلّغ عن سطر خاطئ»: searches the installed translation's own `arrabha-lines.json`, opens the site's `games/report-line/` with ids and a reason code only),
`transfer.py` («انقل تعريباتي»), `patch.py` (smaller updates), `autoupdate.py` («حدّث تعريباتي وحدك», opt-in), `mygames.py` + `langs.py` («حالة العربية في كل ألعابي»: every game on this PC; Steam store `supported_languages` by appid, cached 7 days, opt-out `lang_lookup`), `health.py` (the self-check at start), `server.py`, `launcher.py`
(also `arrabha://game/<id>`),
`suggest.py` («اقترح تصحيحاً لهذا السطر» and «اقتراحاتي»: the text's checks, the suggestion in the report page's fragment; contract in docs/catalog.md),
`web/` (`core.js`, `screens.js`, `cards.js`, `suggest.js`, `app.js`, loaded in that order)), `tests/`, `tools/`, `docs/` (catalog format,
translators, distribution, screenshots in `docs/shots/`).

Fonts: Lalezar and Mada, SIL Open Font License 1.1 (`arrabha_library/web/fonts/OFL-*.txt`).

Icon: `arrabha_library/web/app.ico` (16-256 px) is the project's own drawing, made by `tools/make_icon.py`
(a development tool that needs Pillow; the app does not): a shelf of game cases on a teal-blue tile, in the family
of Arrabha's icon, no letters.
