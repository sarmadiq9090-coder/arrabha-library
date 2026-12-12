# دليل المعرّبين: جهّز تعريبك للمكتبة

هذا الدليل لمن صنع تعريباً ويريد أن يُثبَّت من «مكتبة عرّبها» بضغطة. الأدوات تعمل على أي حاسوب فيه Python 3.12،
ولا ترفع شيئاً إلى الإنترنت.

## ١. جهّز مجلد التعريب

ضع في مجلد واحد ملفات التعريب فقط، مرتبة **كما هي داخل مجلد اللعبة**. مثلاً إن كان الملف يوضع في
`Game_Data\StreamingAssets\ar.json` فضعه في `my-translation\Game_Data\StreamingAssets\ar.json`.

## ٢. اصنع الملف المضغوط وسطر الفهرس

```
python tools/make_translation.py my-translation --id my-game --name-ar "اسم اللعبة" --name-en "Game Name"
    --appid 123456 --build 7890123 --version 1.0.0 --game-dir "C:\Program Files (x86)\Steam\steamapps\common\Game"
    --translator "اسمك" --detect Game.exe
```

- `--game-dir`: مجلد اللعبة الحقيقي (نقرؤه فقط، لا نغيّر فيه شيئاً). نعرف منه أي ملفاتك تستبدل ملفاً أصلياً للعبة،
  فتحفظ المكتبة الأصل وتعيده عند إزالة التعريب.
- `--appid` و`--build`: رقم اللعبة في Steam ورقم نسختها (من ملف `appmanifest_<appid>.acf`، السطر `buildid`).
- `--detect`: ملف أو مجلد لا يوجد إلا في هذه اللعبة، لنتعرف عليها.

تكتب الأداة في مجلد `dist`:
- `my-game-ar-1.0.0.zip` الذي يُرفع للتنزيل، وفيه ملف «اقرأني» بخطوات التثبيت اليدوي.
- `my-game.entry.json` سطر الفهرس. بعد رفع الملف ضع رابطه في `zip_url`.

ثم تفحص الأداة الاثنين بقواعد البرنامج نفسها. إن ظهر `problem:` فأصلحه قبل النشر.

**أنواع الملفات (1.3.3).** لا تضع في تعريبك أي برنامج (`.exe` و`.bat` و`.cmd` و`.msi` و`.ps1` و`.vbs` و`.lnk`
و`.js` و`.html` وأمثالها): المكتبة ترفض التعريب كله قبل أن تكتب أي ملف. ملفات الشيفرة مسموحة فقط في طريقة Unity مع
BepInEx: ملفات المحمِّل (`winhttp.dll` و`doorstop_config.ini` و`BepInEx\core\` و`dotnet\` وإضافات XUnity) يجب أن
تكون كما هي في الإصدارات الرسمية التي يثبّتها «عرّبها» بالبصمة نفسها، وإضافتك أنت (`.dll` داخل `BepInEx\plugins\`)
تُقبل بالاسم وتراجَع في الفهرس. أسماء مثل `version.dll` و`dinput8.dll` مرفوضة في أي مكان. ملفات Ren'Py وRPG Maker وLua
وPython مرفوضة حتى يُنشر أول تعريب يحتاجها ونضيف طريقته في إصدار جديد من المكتبة. القائمة الكاملة في
[catalog.md](catalog.md) («File types»).

## ٣. تحديث أصغر (التغييرات فقط)

حين تنشر نسخة جديدة من تعريبك يمكنك أن تصنع ملف تغييرات صغيراً، فلا يعيد من ثبّت النسخة السابقة تنزيل التعريب كله:

```
python tools/make_patch.py my-game-ar-1.0.0.zip my-game-ar-1.1.0.zip --out my-game-1.0.0-to-1.1.0.patch.zip
```

ارفع ملف التغييرات بجانب الملف الكامل، وأضف ما تطبعه الأداة إلى سطر النسخة الجديدة تحت `"patches"` مع رابطه في
`url`. البرنامج يتحقق من كل ملف، وإن فشل أي شيء ينزّل الملف الكامل كالعادة.

## ٤. اقتراحات اللاعبين

حين يحمل تعريبك ملف `arrabha-lines.json` (يضيفه «عرّبها» عند النشر) يستطيع اللاعب أن يقترح الترجمة الصحيحة لسطر،
لا أن يبلّغ عنه فقط. يتحقق البرنامج أن رموز السطر وأرقامه بقيت كما هي قبل الإرسال، ويصلك الاقتراح مع البلاغ. اعتبره
نصاً غير موثوق: راجعه وطبّقه عبر فحوص أداتك، لا تلقائياً. التفاصيل التقنية في [catalog.md](catalog.md) («Line
suggestions»).

## ٥. قبل النشر

```
python tools/check_catalog.py arabic-games.json --download
```

يجب أن ينتهي بـ «All entries OK».

---

**English summary.** `tools/make_translation.py` turns a folder laid out like the game folder into the zip the app
installs (with the Arabic readme) and its catalog entry, sorting files into `removal.restore` (replaces a game file,
read from `--game-dir`) and `removal.delete`, then checks both with the app's own rules, including the file-type rule
(no program ever; code only in the Unity + BepInEx layout, its loader files pinned by sha256 to the official releases;
see catalog.md "File types"). `tools/make_patch.py`
makes a `patches` entry (only the changed files plus the sums of every file); the app rebuilds and checks the new zip
from the kept previous version and falls back to the whole zip on any failure. Run `tools/check_catalog.py
--download` before publishing: it also checks each patch's file list against the new zip.
