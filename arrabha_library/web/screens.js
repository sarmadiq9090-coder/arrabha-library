/* مكتبة عرّبها: what is not a game in the list: the help, the shortcuts, «ما الجديد في المكتبة», the app's own update,
   storage, the gallery, requests, «الأكثر طلباً», «شكراً للمعرّبين», and the pages «قريباً», «العربية في ألعابي» and
   «ما الجديد». Loaded after core.js (index.html: core, screens, cards, app). */
"use strict";

/* ---------------------------------------------------------------- no game of the library on this PC («ألعابي» empty) */
function noGames(s) {
  const gp = s.games.filter((g) => g.status && g.status.gamepass).map((g) => g.name_ar);
  const ul = el("ul", {class: "why-list"},
    el("li", {}, el("strong", {text: "اللعبة غير مثبّتة بعد: "}), document.createTextNode("ثبّتها من Steam ثم اضغط «ابحث مرة أخرى».")),
    el("li", {}, el("strong", {text: "اللعبة في مجلد آخر أو على قرص آخر: "}),
      document.createTextNode("افتحها في «كل التعريبات»، ثم من «المزيد» في تفاصيلها اختر «حدّد مجلد اللعبة».")),
    el("li", {}, el("strong", {text: "نسخة Game Pass أو متجر مايكروسوفت: "}),
      document.createTextNode("لا يُثبَّت عليها التعريب، لأن ويندوز يحمي ملفاتها" + (gp.length ? ". وجدنا منها: " + gp.join("، ") : "") + ".")),
    el("li", {}, el("strong", {text: "لعبتك ليست في المكتبة بعد: "}), document.createTextNode("اطلب تعريبها، ونعرّب الأكثر طلباً أولاً.")));
  return el("div", {class: "nogames", id: "nogames", role: "region", "aria-labelledby": "nogames-h"},
    el("h2", {id: "nogames-h", text: "لم نجد على هذا الحاسوب لعبة لها تعريب هنا"}),
    el("p", {text: "التعريبات كلها في «كل التعريبات». هذه أسباب شائعة لعدم ظهور لعبتك، وما تفعله في كل حالة:"}), ul,
    el("div", {class: "acts"},
      el("button", {type: "button", class: "primary", text: "ابحث مرة أخرى", onclick: () => load({refresh: true})}),
      el("button", {type: "button", class: "secondary", text: "اعرض كل التعريبات", onclick: () => goPage("all")}),
      el("button", {type: "button", class: "secondary", text: "اطلب تعريب لعبة", onclick: () => requestGame("")}),
      el("button", {type: "button", class: "ghost", text: "مساعدة", onclick: () => helpDialog("notfound")})));
}

/* ---------------------------------------------------------------- help */
const HELP = [
  ["install", "كيف أثبّت تعريباً؟", [
    "ابحث عن لعبتك واضغطها لتفتح تفاصيلها، ثم اضغط «ثبّت التعريب». أو اضغط الزر الذي بجانب اسمها في القائمة مباشرة.",
    "نفحص أولاً: هل اللعبة مغلقة؟ هل تكفي المساحة؟ ثم نحفظ نسخة من ملفات اللعبة الأصلية قبل أي تغيير.",
    "بعد التثبيت شغّل اللعبة كالعادة. إن احتاجت خطوة منك لتظهر العربية نخبرك بها."]],
  ["notfound", "لماذا لا تظهر لعبتي في «ألعابي»؟", [
    "اللعبة غير مثبّتة، أو مثبّتة في مجلد لا نعرفه: افتحها في «كل التعريبات»، ثم من «المزيد» في تفاصيلها اختر «حدّد مجلد اللعبة».",
    "نسخة Game Pass أو متجر مايكروسوفت لا تُدعم (انظر السؤال التالي).",
    "إن لم تكن اللعبة في المكتبة أصلاً فاضغط «اطلب تعريباً» في الشريط الجانبي. لا يلزمك أي حساب.",
    "صفحة «العربية في ألعابي» تعرض كل ألعاب حاسوبك: ما عرّبناه، وما فيه عربية رسمية، وما ليس فيه."]],
  ["request", "كيف أطلب تعريب لعبة؟", [
    "اضغط «اطلب تعريباً» في الشريط الجانبي واكتب اسمها، ثم «افتح صفحة الطلب في المتصفح»: هذه الخطوة وحدها تفتح المتصفح، لأن الطلبات تُجمع في موقعنا. والاسم مكتوب فاضغط زر الإرسال. أو انسخ نص الطلب بدلاً منه.",
    "في «الأكثر طلباً» (زر «المزيد» أسفل الشريط الجانبي) ترى ما يطلبه الناس، واضغط «أريدها أيضاً» لتضيف صوتك. نعرّب الأكثر طلباً أولاً."]],
  ["gamepass", "عندي اللعبة من Game Pass أو متجر مايكروسوفت", [
    "ويندوز يحمي ملفات هذه النسخ فلا يمكن تعديلها، وهي تختلف عن نسخة Steam التي صُنع لها التعريب.",
    "لذلك لا نثبّت التعريب عليها كي لا تتلف اللعبة. التعريب يعمل مع نسخة Steam (أو المتجر المكتوب في تفاصيل اللعبة)."]],
  ["reverted", "رجعت اللعبة إلى الإنجليزية (تحدّثت اللعبة أو أعاد Steam الملفات)", [
    "حين يحدّث Steam اللعبة أو تختار «التحقق من سلامة الملفات» قد يعيد ملفات اللعبة الأصلية مكان التعريب.",
    "اضغط «أعد تثبيت التعريب» في تفاصيل اللعبة. إن تحدّثت اللعبة فأزل التعريب أولاً ثم ثبّته من جديد.",
    "إن فعّلت «التشغيل مع ويندوز» من الإعدادات نخبرك بتنبيه حين يحدث هذا."]],
  ["antivirus", "نبّهني برنامج الحماية أو اختفى ملف", [
    "بعض برامج الحماية تظن خطأً أن ملفات التعريب خطرة. لا تُطفئ الحماية.",
    "اضغط «افتح أمان Windows» في تفاصيل اللعبة، ثم استرجع الملف من «سجل الحماية»، ثم اضغط «أعد المحاولة»."]],
  ["manual", "التثبيت اليدوي (بدون البرنامج)", [
    "من «المزيد» في تفاصيل اللعبة اختر «نزّل الملف فقط»، ثم اضغط «خطوات التثبيت اليدوي».",
    "تظهر لك أربع خطوات مع زرّين: واحد يفتح الملف المنزّل، وآخر يفتح مجلد اللعبة. انسخ محتوى الملف إلى مجلد اللعبة.",
    "التثبيت من داخل البرنامج أفضل: يحفظ نسخة احتياطية وتزيله بضغطة."]],
  ["remove", "كيف أزيل التعريب أو ألعب بالإنجليزية؟", [
    "«أزل التعريب» يرجع ملفات اللعبة الأصلية كما كانت.",
    "«عطّل التعريب» يوقفه دون حذفه، و«فعّل» يعيده. و«العب بالإنجليزية هذه المرة» يعيده وحده بعد إغلاق اللعبة."]],
  ["page", "لماذا لا أستطيع تثبيت بعض التعريبات من المكتبة؟", [
    "هذه التعريبات تُثبَّت بمثبّت خاص أو إضافة داخل اللعبة، والمكتبة لا تشغّل ملفات منزّلة أبداً حفاظاً على أمانك.",
    "نعرض كل ما نعرفه عنها في تفاصيلها داخل البرنامج، ولا نفتح المتصفح من أجلها."]],
  ["storage", "كم يأخذ البرنامج من مساحة؟", [
    "النسخ الاحتياطية لملفات ألعابك الأصلية تبقى ما دام التعريب مثبّتاً، وتُحذف حين تزيله.",
    "من «مساحة التخزين» في الإعدادات ترى كل شيء وتنظّف ما لا يلزم بضغطة."]],
  ["running", "قال البرنامج إن اللعبة أو Steam يعمل", [
    "أغلق اللعبة تماماً (وتأكد أنها ليست مصغّرة قرب الساعة)، ثم اضغط «أعد المحاولة».",
    "يمكن أن يبقى Steam مفتوحاً، لكن انتظر حتى ينتهي من تحديث اللعبة أو تنزيلها."]],
  ["space", "قال البرنامج إن المساحة لا تكفي", [
    "نحتاج مساحة للملف المنزّل وللنسخة الاحتياطية من ملفات اللعبة الأصلية.",
    "احذف ما لا يلزم من القرص الذي عليه اللعبة، أو نظّف من «مساحة التخزين» في الإعدادات، ثم أعد المحاولة."]],
  ["network", "مشكلة في الاتصال أو التنزيل", [
    "تأكد أن الإنترنت يعمل، ثم أعد المحاولة. إن انقطع التنزيل نكمله من حيث توقف.",
    "بعض الشبكات تحجب مواقع التنزيل: جرّب شبكة أخرى، أو «نزّل الملف فقط» وثبّته يدوياً."]],
  ["longpath", "قال البرنامج إن المسار طويل", [
    "ويندوز يرفض المسارات الأطول من 260 حرفاً إلا إن فُعّلت «المسارات الطويلة».",
    "الأسهل: انقل اللعبة من Steam إلى مجلد قصير مثل D:\\Games (زر أيمن على اللعبة ← خصائص ← الملفات المثبّتة ← نقل)."]],
  ["zip", "رفضنا ملف التعريب", [
    "نفحص كل ملف تعريب قبل فكّه، ونرفضه إن كان تالفاً أو لا تطابق بصمته الفهرس أو فيه مسار غير آمن. لم نغيّر شيئاً في لعبتك.",
    "أعد المحاولة بعد قليل، فربما انقطع التنزيل. إن تكرر فأرسل لنا «ملف تشخيص» لنصلح الملف."]],
  ["follow", "كيف أعرف حين يصير تعريب لعبة متاحاً؟", [
    "في «الأكثر طلباً» اضغط «أخبرني حين يصير معرّباً» بجانب اللعبة. نحفظ ذلك على جهازك فقط.",
    "حين يُضاف تعريبها نخبرك في أعلى البرنامج وفي «ما الجديد»، وبتنبيه من ويندوز إن فعّلت «التشغيل مع ويندوز»."]],
  ["rate", "كيف أقيّم تعريباً؟ وماذا تعني النجوم؟", [
    "في تعريب مثبّت عندك افتح تفاصيله واختر «قيّم هذا التعريب». نخبرك أولاً أن المتصفح سيُفتح (لأن التقييمات تُجمع في موقعنا)، ثم اختر في صفحته النجوم والسبب و«أرسل التقييم».",
    "التقييم مجهول: لا يُرسل إلا اسم اللعبة ونسخة التعريب والنجوم والسبب. تظهر الأرقام حين يقيّم التعريبَ ثلاثة على الأقل، وهي تقريبية."]],
  ["report-line", "رأيت سطراً مترجماً خطأً في اللعبة: كيف أبلّغ عنه؟", [
    "في تعريب مثبّت عندك افتح تفاصيله واختر «بلّغ عن سطر خاطئ». اكتب كلمات رأيتها في السطر، ثم اختر السطر والسبب واضغط «تابع إلى صفحة البلاغ في المتصفح».",
    "تفتح صفحة في المتصفح: اضغط فيها «أرسل البلاغ». يُرسل رقم السطر والسبب فقط، ونص السطر يبقى على جهازك. يظهر الزر في التعريبات الحديثة فقط."]],
  ["suggest", "أعرف الترجمة الصحيحة لسطر: كيف أقترحها؟", [
    "في تعريب مثبّت عندك افتح تفاصيله واختر «اقترح تصحيحاً لسطر». ابحث عن السطر الذي رأيته، ثم عدّل ترجمته واختر السبب إن شئت، واضغط «عاين قبل الإرسال».",
    "نتحقق أن رموز السطر (مثل {0} و<b>) وأرقامه بقيت كما هي، ونريك ما يُرسل بالضبط: رقم السطر ونسخة التعريب وتصحيحك والسبب، لا اسمك ولا شيء من جهازك. ثم تفتح صفحة في المتصفح لتضغط فيها «أرسل».",
    "اقتراحك نص عام يقرؤه صانع التعريب. تجد ما أرسلته في «اقتراحاتي» (زر «المزيد» أسفل الشريط الجانبي)، ونخبرك هناك إن طُبّق في نسخة أحدث. حتى 10 اقتراحات في اليوم."]],
  ["transfer", "اشتريت حاسوباً جديداً: كيف أنقل تعريباتي؟", [
    "اضغط «انقل تعريباتي إلى جهاز آخر» في الإعدادات ثم «احفظ قائمة تعريباتي»، وانقل الملف إلى الجهاز الجديد.",
    "هناك ثبّت المكتبة وألعابك، ثم افتح القائمة: نثبّت كل التعريبات الجاهزة بضغطة."]],
  ["keys", "اختصارات لوحة المفاتيح", [
    "Ctrl+K أو / : البحث.  F5 : حدّث الفهرس.  Ctrl+1 إلى Ctrl+6 : الأقسام.  Esc : أغلق التفاصيل أو النافذة أو امسح البحث.",
    "على لعبة في القائمة: Enter يفتح تفاصيلها، Ctrl+P للّعب، Delete للإزالة (نسألك أولاً)، وزر الفأرة الأيمن أو Shift+F10 لقائمة إجراءاتها.",
    "القائمة كاملة في «عندي مشكلة» ← «اختصارات لوحة المفاتيح»، أو اضغط ؟."]],
  ["auto", "كيف يعمل «حدّث تعريباتي وحدك»؟", [
    "تشغّله من الإعدادات. حين يصدر تحديث لتعريب مثبّت نثبّته بلا ضغطة: والبرنامج مفتوح (بعد دقيقتين من فتحه ثم كل ساعة)، ومع الفحص اليومي إن كان «التشغيل مع ويندوز» مفعّلاً.",
    "فقط إن كان التحديث مجرَّباً على نسخة لعبتك، واللعبة مغلقة، وSteam لا يحدّثها، والمساحة تكفي. لا نلمس تعريباً تغيّرت ملفاته أو معه تعديلات أخرى.",
    "محاولة واحدة لكل نسخة. إن تعذّرت تراها في «ألعابي» وفي الإعدادات، فحدّثه بنفسك. ونحتفظ بالنسخة السابقة لترجع إليها."]],
  ["arabic", "ما صفحة «العربية في ألعابي»؟", [
    "تعرض كل ألعاب حاسوبك: «معرّبة عندنا»، أو «فيها عربية رسمية» (ومعها طريقة تفعيلها)، أو «بلا عربية» (فاطلب تعريبها)، أو «غير معروف».",
    "لنعرف لغات لعبة Steam نسأل متجر Steam برقمها فقط، ونحفظ الجواب أسبوعاً. توقفه من الإعدادات متى شئت."]],
  ["stuck", "لم أجد حلاً", [
    "من «عندي مشكلة» في الشريط الجانبي اضغط «أنشئ ملف تشخيص» وأرسله لنا مع وصف المشكلة. لا يحوي اسمك ولا ملفاتك الشخصية."]],
];
async function helpDialog(open) {
  const items = HELP.map(([key, q, lines]) => {
    const d = el("details", {class: "faq", "data-key": key}, el("summary", {text: q}),
      ...lines.map((t) => el("p", {text: t})));
    if (key === open) d.open = true;
    return d;
  });
  const v = await dialog("مساعدة", [el("p", {class: "soft", text: "اضغط على سؤال لترى جوابه."}), ...items,
    el("div", {class: "acts"},
      el("button", {type: "button", class: "ghost", text: "ما الجديد في المكتبة", onclick: () => appChangesDialog()}),
      el("button", {type: "button", class: "ghost", text: "مساحة التخزين", onclick: () => storageDialog()}),
      el("button", {type: "button", class: "ghost", text: "أنشئ ملف تشخيص", onclick: () => diagnosticsFlow()}))],
    [{text: "إغلاق", value: true, cls: "primary"}]);
  $("dlg").classList.add("wide");
  if (open) { const d = $("dlg-body").querySelector(`[data-key="${CSS.escape(open)}"]`); if (d) d.scrollIntoView({block: "nearest"}); }
  return v;
}
$("help").addEventListener("click", () => helpDialog());


/* «ما الحل؟» on an error: the help answer for that error */
const HELP_FOR = {
  steam_running: "running", steam_busy: "running", game_running: "running", tasklist: "running",
  no_space: "space", space: "space", network: "network", catalog: "network", host: "network",
  path_too_long: "longpath", antivirus: "antivirus", no_game: "notfound", page_only: "page",
  bad_zip: "zip", verify: "zip", magic: "zip", too_big: "zip", undeclared: "zip", sha256: "zip", zip_url: "zip",
  unfinished: "stuck", internal: "stuck", os: "stuck", write: "stuck", unsafe_path: "stuck",
};
function helpAction(code) {
  const key = HELP_FOR[code];
  return key ? {text: "ما الحل؟", run: () => helpDialog(key)} : undefined;
}

/* ---------------------------------------------------------------- «ما الجديد في المكتبة» (the app itself) */
function changesList(groups) {
  const out = [];
  for (const g of groups) {
    out.push(el("h3", {}, document.createTextNode("الإصدار "), el("bdi", {dir: "ltr", text: g.version})));
    const ul = el("ul", {class: "changes"});
    for (const t of g.items) ul.append(el("li", {text: t}));
    out.push(ul);
  }
  return out;
}
async function appChangesDialog() {
  const r = await api("/api/app-changes", {});
  if (!r.changes) { okOrToast(r); return; }
  dialog("ما الجديد في مكتبة عرّبها", [el("p", {class: "soft"}, document.createTextNode("إصدارك الآن: "), el("bdi", {dir: "ltr", text: r.version})),
    ...changesList(r.changes)], [{text: "حسناً", value: true, cls: "primary"}]);
}
function appNewsDialog(groups) {
  return dialog("حُدّثت مكتبة عرّبها", [el("p", {text: "هذا ما تغيّر في الإصدار الجديد:"}), ...changesList(groups)],
    [{text: "رائع", value: true, cls: "primary"}], {focus: "primary"});
}

/* ---------------------------------------------------------------- the app's own update */
const APP_JOB = "__app";
function libChanges(lib) {
  dialog("ما الجديد في الإصدار " + lib.version, changesList([{version: lib.version, items: lib.changes_ar}]),
    [{text: "حسناً", value: true, cls: "primary"}]);
}
/* «تحديث البرنامج»: read the catalog again now and say what is there; a newer version is then one press away */
let appChecking = false;
async function appCheck() {
  if (appChecking) return;
  appChecking = true;
  const b = $("appcheck");
  b.disabled = true;
  $("appcheck-t").textContent = "نتحقّق الآن…";
  let r;
  try { r = await api("/api/app-check", {}); } finally { appChecking = false; b.disabled = false; }
  await load({quiet: true});                      // the banner, the settings badge and this button show what was found
  if (!r || !r.ok) { toast((r && r.message_ar) || "تعذّر التحقق من وجود إصدار أحدث الآن. لم نغيّر شيئاً.", true); return; }
  if (r.latest) { toast(r.message_ar); return; }
  const lib = r.library;
  const body = [el("p", {text: r.message_ar + (!lib.download ? " لا نستطيع تنزيله والتحقق منه من داخل البرنامج، فنفتح لك صفحته الرسمية في المتصفح."
    : r.can_run ? " ننزّله ونتحقق من بصمته، ثم نشغّل مثبّته ونغلق المكتبة. تعريباتك المثبّتة تبقى كما هي."
    : " ننزّله ونتحقق من بصمته، ثم نفتح مجلده لتشغّل مثبّته بنفسك. تعريباتك المثبّتة تبقى كما هي.")})];
  if ((lib.changes_ar || []).length) body.push(...changesList([{version: lib.version, items: lib.changes_ar}]));
  const v = await dialog("تحديث البرنامج", body, [{text: "لاحقاً", value: false},
    lib.download ? {text: "حدّث الآن (" + size(lib.size) + ")", value: "go", cls: "primary"} : {text: "افتح صفحة التنزيل في المتصفح", value: "page", cls: "primary"}],
    {focus: "primary"});
  if (v === "go") appUpdate(lib);
  else if (v === "page") api("/api/open-page", {url: lib.url}).then(okOrToast);
}
function appClosing() {
  document.body.replaceChildren(el("main", {class: "closed"}, el("h1", {class: "brand", text: "يُثبَّت التحديث الآن"}),
    el("p", {text: "أغلقنا المكتبة. أكمل خطوات المثبّت، ثم افتح مكتبة عرّبها من قائمة ابدأ."})));
  setTimeout(() => window.close(), 1200);
}
/* one press: download, check size + sha256, start the checked installer and close (an official / signed release);
   otherwise the folder is opened for the player to start it. Any mismatch or error: nothing is started or changed. */
async function appUpdate(lib) {
  const r = await runJob("/api/app-update", {id: APP_JOB, name_ar: "مكتبة عرّبها"});
  if (!r || r._bad || !r.app_update) return;
  const runs = !!r.can_run;
  if (runs) {
    const x = await api("/api/app-update-run", {});
    if (!x.ok) { okOrToast(x); return; }
    if (x.started) appClosing();
    return;
  }
  const v = await dialog("التحديث جاهز", [
    el("p", {text: "نزّلنا الإصدار " + lib.version + " وتحققنا من أنه الملف الصحيح (بصمته تطابق الفهرس)."}),
    el("p", {text: runs ? "اضغط «ثبّت الآن»: نغلق المكتبة ونفتح المثبّت، فاضغط فيه «التالي» حتى ينتهي. تعريباتك المثبّتة تبقى كما هي."
      : "اضغط «افتح المجلد»، ثم أغلق المكتبة وافتح الملف المنزّل واضغط فيه «التالي» حتى ينتهي. تعريباتك المثبّتة تبقى كما هي."})],
    [{text: "لاحقاً", value: false}, {text: runs ? "ثبّت الآن" : "افتح المجلد", value: true, cls: "primary"}], {focus: "primary"});
  if (!v) return;
  const x = await api("/api/app-update-run", {});
  if (!x.ok) { okOrToast(x); return; }
  if (x.started) appClosing();
  else toast("فتحنا المجلد. الملف اسمه " + x.file + ".");
}


/* ---------------------------------------------------------------- storage */
async function storageDialog() {
  const r = await api("/api/storage", {});
  if (!r.rows) { okOrToast(r); return; }
  const list = el("ul", {class: "store-list"});
  for (const row of r.rows) {
    const li = el("li", {}, el("div", {}, el("strong", {text: row.label_ar}), el("small", {class: "soft", text: row.why_ar})),
      el("bdi", {class: "size", dir: "rtl", text: size(row.bytes)}));
    if (row.clean) li.append(el("button", {type: "button", class: "ghost", text: "احذف", "aria-label": "احذف: " + row.label_ar, onclick: async (e) => {
      if (row.kind === "versions" && !await confirmDanger("حذف النسخة السابقة", [row.why_ar], "احذفها")) { storageDialog(); return; }
      e.target.disabled = true;
      const x = await api("/api/storage-clean", {kind: row.kind, id: row.id || ""});
      toast(x.message_ar || "تمّ.", !x.ok);
      storageDialog();
    }}));
    else li.append(el("span", {class: "small soft keep", text: "تبقى"}));
    list.append(li);
  }
  dialog("مساحة التخزين", [
    el("p", {}, document.createTextNode("يحفظ البرنامج على جهازك "), el("bdi", {dir: "rtl", text: size(r.total)}),
      document.createTextNode(" في مجلد بياناته. ما عليه «احذف» آمن حذفه.")),
    r.rows.length ? list : el("p", {class: "soft", text: "لا شيء محفوظ الآن."}),
    el("button", {type: "button", class: "linkish", text: "افتح مجلد بيانات البرنامج", onclick: () => api("/api/open-data-folder", {}).then(okOrToast)})],
    [{text: "إغلاق", value: true, cls: "primary"}]);
}

/* ---------------------------------------------------------------- before / after gallery */
function gallery(g) {
  const track = el("div", {class: "gtrack", tabindex: "0", role: "group", "aria-label": "صور قبل التعريب وبعده، استعمل الأسهم للتنقل"});
  g.shots.forEach((x, n) => {
    const fig = (side, label) => {
      const ph = el("p", {class: "gload small soft", text: "تُحمَّل الصورة…"});
      const img = el("img", {src: shotSrc(g, n, side), alt: label + " — " + g.name_ar, decoding: "async"});
      img.addEventListener("load", () => ph.remove());
      img.addEventListener("error", () => { ph.textContent = "تعذّر تحميل الصورة."; img.remove(); });
      return el("figure", {}, ph, img, el("figcaption", {text: label}));
    };
    track.append(el("div", {class: "gslide", "aria-label": (n + 1) + " من " + g.shots.length},
      el("div", {class: "gpair"}, fig("before", "قبل"), fig("after", "بعد")),
      x.caption_ar ? el("p", {class: "small", text: x.caption_ar}) : null));
  });
  const go = (d) => track.scrollBy({left: (document.dir === "rtl" ? -d : d) * track.clientWidth, behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth"});
  track.addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft") { e.preventDefault(); go(-1 * (document.dir === "rtl" ? -1 : 1)); }
    else if (e.key === "ArrowRight") { e.preventDefault(); go(document.dir === "rtl" ? -1 : 1); }
  });
  const one = g.shots.length < 2;
  const nav = el("div", {class: "gnav"},
    el("button", {type: "button", class: "ghost", text: "→ السابقة", disabled: one, onclick: () => go(-1)}),
    el("span", {class: "small soft", text: g.shots.length + (g.shots.length === 1 ? " صورة" : " صور")}),
    el("button", {type: "button", class: "ghost", text: "التالية ←", disabled: one, onclick: () => go(1)}));
  const hint = g.toggle_hint ? el("p", {class: "hint"}, document.createTextNode("داخل اللعبة اضغط "), el("kbd", {text: "Alt+T"}), document.createTextNode(" للتبديل بين العربية والإنجليزية.")) : null;
  dialog("قبل التعريب وبعده: «" + g.name_ar + "»", [track, nav, hint].filter(Boolean),
    [{text: "إغلاق", value: true, cls: "primary"}]);
  $("dlg").classList.add("wide");
}


/* ---------------------------------------------------------------- request a translation */
/* a step that has to open the player's own browser: said BEFORE the press, with the reason (owner 2026-12-12: nothing is
   sent off to a browser unless it cannot be done inside the app). true = go on, false = not now */
async function browserStep(title, lines, goText) {
  const v = await dialog(title, [el("div", {class: "note r", "data-note": "browser"}, el("strong", {text: "هذه الخطوة تفتح المتصفح"}),
    ...lines.map((t) => el("p", {text: t})))], [{text: "لاحقاً", value: false}, {text: goText || "افتح في المتصفح", value: true, cls: "primary"}], {focus: "primary"});
  return v === true;
}

async function requestGame(prefill) {
  const inp = el("input", {type: "text", id: "req-name", maxlength: "120", value: prefill || "", autocomplete: "off"});
  const v = await dialog("اطلب تعريب لعبة", [
    el("p", {text: "اكتب اسم اللعبة التي تريد تعريبها. نجمع الطلبات ونعرّب الأكثر طلباً أولاً."}),
    el("label", {for: "req-name", text: "اسم اللعبة"}), inp,
    el("p", {class: "small", "data-note": "browser", text: "«افتح صفحة الطلب في المتصفح» يفتح المتصفح على صفحة الطلبات في موقعنا واسم اللعبة مكتوب؛ اضغط فيها زر الإرسال. "
      + "لماذا المتصفح؟ لأن الطلبات تُجمع في موقعنا ولا خادم للبرنامج يستقبلها. وإن فضّلت فانسخ نص الطلب."}),
    el("button", {type: "button", class: "linkish", text: "اعرض الألعاب الأكثر طلباً", onclick: () => popularDialog()})],
    [{text: "إلغاء", value: null}, {text: "انسخ نص الطلب", value: "copy"}, {text: "افتح صفحة الطلب في المتصفح", value: "open", cls: "primary"}], {focus: "first"});
  if (!v) return false;                         // cancelled: a caller that had a list open puts it back
  const name = inp.value.trim();
  if (name.length < 2) { toast("اكتب اسم اللعبة أولاً.", true); return; }
  if (v === "open") {
    const y = await api("/api/request-game", {name, open: true});
    okOrToast(y);
    if (y.ok) toast("فتحنا صفحة الطلب في المتصفح واسم اللعبة مكتوب. اضغط فيها زر الإرسال.");
    return;
  }
  const text = "طلب تعريب: " + name + "\nالمتجر (Steam / GOG / Epic): \nرابط صفحة اللعبة: ";
  try { await navigator.clipboard.writeText(text); toast("نسخنا نص الطلب. الصقه وأرسله لنا."); }
  catch (e) { toast("تعذّر النسخ تلقائياً.", true); }
}

/* ---------------------------------------------------------------- «الأكثر طلباً» (the site's public list) */
function people(n) {
  if (n === 1) return "طلبه شخص واحد";
  if (n === 2) return "طلبه شخصان";
  return n <= 10 ? "طلبه " + n + " أشخاص" : "طلبه " + n + " شخصاً";
}
async function popularDialog(refresh) {
  const r = await api("/api/popular", {refresh: !!refresh});
  if (!r.requests) { okOrToast(r); return; }
  const body = [el("p", {text: "هذه الألعاب التي طلب الناس تعريبها، والأكثر طلباً أولاً. نعرّب الأكثر طلباً قبل غيره."})];
  if (r.offline) body.push(el("p", {class: "small soft", text: "بلا اتصال: نعرض آخر قائمة محفوظة."}));
  if (!r.requests.length) body.push(el("p", {class: "soft", text: "لا توجد طلبات بعد. كن أول من يطلب."}));
  const ul = el("ul", {class: "store-list"});
  for (const x of r.requests) {
    const li = el("li", {}, el("div", {}, el("strong", {dir: "auto", text: x.name}), el("small", {class: "soft", text: people(x.count)})),
      el("bdi", {class: "size", dir: "ltr", text: String(x.count)}));
    if (x.game) li.append(el("button", {type: "button", class: "ghost", text: "معرّبة الآن", onclick: () => {
      $("dlg").close(); goPage("all"); $("q").value = x.name; $("qclear").hidden = false; load(); }}));
    else {
      li.append(el("button", {type: "button", class: "ghost", text: "أريدها أيضاً", "aria-label": "أريد تعريب " + x.name + " أيضاً",
        onclick: async () => { if (await requestGame(x.name) === false) popularDialog(); }}));   // its own dialog says the browser opens, and why, before the press
      li.append(followButton(x.name, x.followed));
    }
    ul.append(li);
  }
  if (r.requests.length) body.push(ul);
  if (r.updated) body.push(el("p", {class: "small soft"}, document.createTextNode("آخر تحديث للقائمة: "), el("bdi", {dir: "ltr", text: r.updated})));
  dialog("الألعاب الأكثر طلباً", body, [{text: "اطلب لعبة أخرى", value: "req"}, {text: "إغلاق", value: true, cls: "primary"}])
    .then((v) => { if (v === "req") requestGame(""); });
}
$("popular").addEventListener("click", () => popularDialog());

/* «أخبرني حين يصير معرّباً»: a toggle; the list stays on this PC */
function followButton(name, on) {
  const b = el("button", {type: "button", class: "ghost follow", "aria-pressed": String(!!on),
    "aria-label": "أخبرني حين يصير تعريب " + name + " متاحاً"});
  const show = (v) => { b.setAttribute("aria-pressed", String(v)); b.replaceChildren(icon(v ? "ok" : "bell"),
    document.createTextNode(v ? " سنخبرك" : " أخبرني حين يصير معرّباً")); };
  show(!!on);
  b.addEventListener("click", async () => {
    const v = b.getAttribute("aria-pressed") !== "true";
    const r = await api("/api/follow", {name, on: v});
    if (!r.ok) { okOrToast(r); return; }
    show(v);
    toast(v ? "سنخبرك حين يُضاف تعريب " + name + " (بتنبيه من ويندوز إن كان «التشغيل مع ويندوز» مفعّلاً)." : "ألغينا المتابعة.");
  });
  return b;
}


/* ---------------------------------------------------------------- keyboard shortcuts (listed here and in the help) */
const KEYS = [
  ["ابحث عن لعبة", ["Ctrl+K", "/"]],
  ["حدّث الفهرس وحالة الألعاب", ["F5", "Ctrl+R"]],
  ["انتقل بين الأقسام: ألعابي، كل التعريبات، لها تحديث، قريباً، العربية في ألعابي، ما الجديد", ["Ctrl+1 … Ctrl+6"]],
  ["الإعدادات", ["Ctrl+,"]],
  ["تنقّل في القائمة", ["↑", "↓"]],
  ["افتح تفاصيل اللعبة المحدّدة", ["Enter"]],
  ["العب اللعبة المحدّدة (إن كان تعريبها مثبّتاً)", ["Ctrl+P"]],
  ["افتح مجلد اللعبة المحدّدة", ["Ctrl+O"]],
  ["أزل تعريب اللعبة المحدّدة (نسألك أولاً)", ["Delete"]],
  ["قائمة إجراءات اللعبة", ["Shift+F10", "زر الفأرة الأيمن"]],
  ["أغلق التفاصيل أو القائمة أو النافذة، أو امسح البحث", ["Esc"]],
  ["هذه القائمة", ["?"]],
];
function keysDialog() {
  const t = el("table", {class: "keytable"}, el("caption", {class: "sr-only", text: "اختصارات لوحة المفاتيح"}));
  const tb = el("tbody");
  for (const [what, keys] of KEYS) {
    const td = el("td");
    keys.forEach((k, i) => { if (i) td.append(document.createTextNode(" أو ")); td.append(/^[A-Za-z0-9+,?/↑↓ …]+$/.test(k) ? el("kbd", {text: k}) : el("span", {text: k})); });
    tb.append(el("tr", {}, el("td", {text: what}), td));
  }
  t.append(tb);
  return dialog("اختصارات لوحة المفاتيح", [t, el("p", {class: "small soft", text: "لا تعمل الاختصارات وأنت تكتب في مربع نص، إلا Esc و Ctrl+K."})],
    [{text: "حسناً", value: true, cls: "primary"}], {focus: "primary"});
}
$("keys").addEventListener("click", keysDialog);

/* ---------------------------------------------------------------- the pages that are not a list of translations */
function pageError(r) {
  return el("div", {class: "empty"}, el("span", {class: "eic"}, icon("wifi")), el("h2", {text: "تعذّر عرض هذه الصفحة الآن"}),
    el("p", {text: (r && r.message_ar) || "حاول مرة أخرى بعد قليل."}),
    el("div", {class: "acts"}, el("button", {type: "button", class: "secondary", text: "حاول مرة أخرى", onclick: () => showPage()})));
}
function followToggle(label, on, send, done) {
  const b = el("button", {type: "button", class: "follow", "aria-label": label});
  const show = (v) => { b.setAttribute("aria-pressed", String(v)); b.replaceChildren(icon(v ? "ok" : "bell"),
    document.createTextNode(v ? "سنخبرك" : "أخبرني حين تجهز")); };
  show(!!on);
  b.addEventListener("click", async () => {
    const v = b.getAttribute("aria-pressed") !== "true";
    const y = await send(v);
    if (!y.ok) { okOrToast(y); return; }
    show(v);
    toast(done(v));
  });
  return b;
}

/* «قريباً»: announced translations, a shelf of covers; «عندك هذه اللعبة» when it is on this PC */
async function upcomingPage(body) {
  const r = await api("/api/upcoming", {});
  if (PAGE !== "upcoming") return;
  if (!r.upcoming) { body.replaceChildren(pageError(r)); return; }
  $("count").textContent = r.upcoming.length ? r.upcoming.length + " قادمة" : "";
  const out = [el("p", {class: "intro", text: "تعريبات نعمل عليها الآن. اضغط «أخبرني حين تجهز» ونخبرك حين تُنشر: في «ما الجديد»، "
    + "وبتنبيه من ويندوز إن كان «التشغيل مع ويندوز» مفعّلاً. لا يُرسل شيء من جهازك."})];
  if (!r.upcoming.length) {
    out.push(el("div", {class: "empty"}, el("span", {class: "eic"}, icon("clock")), el("h2", {text: "لا توجد تعريبات معلنة الآن"}),
      el("p", {text: "اطلب تعريب لعبتك، ونعرّب الأكثر طلباً أولاً."}),
      el("div", {class: "acts"}, el("button", {type: "button", class: "secondary", text: "اطلب تعريب لعبة", onclick: () => requestGame("")}))));
    body.replaceChildren(...out);
    return;
  }
  const mineFirst = [...r.upcoming].sort((a, b) => Number(!!b.owned) - Number(!!a.owned));
  const ul = el("ul", {class: "tiles uptiles"});
  for (const x of mineFirst) {
    const key = x.owned && x.store === "steam" && /^[0-9]{1,10}$/.test(x.appid || "") ? "steam-" + x.appid : "";
    const pic = art(key, x.name_ar, "tart", !!key);
    if (x.owned) pic.append(el("span", {class: "own"}, el("span", {text: "عندك هذه اللعبة"})));
    const info = el("div", {class: "upinfo"}, el("span", {class: "nm", text: x.name_ar}));
    if (x.name_en) info.append(el("bdi", {class: "en", dir: "ltr", lang: "en", text: x.name_en}));
    if (x.expected) info.append(el("span", {class: "meta"}, document.createTextNode("الموعد المتوقع: "), el("bdi", {dir: "ltr", text: x.expected})));
    if (x.note_ar) info.append(el("span", {class: "meta", text: x.note_ar}));
    info.append(el("div", {class: "acts"}, followToggle("أخبرني حين يجهز تعريب " + x.name_ar, x.followed,
      (v) => api("/api/follow", {upcoming: x.id, on: v}), (v) => v ? "سنخبرك حين يُنشر تعريب " + x.name_ar + "." : "ألغينا المتابعة.")));
    ul.append(el("li", {class: "tile up", "data-up": x.id}, pic, info));
  }
  out.push(ul);
  body.replaceChildren(...out);
}

/* the games other Arabic teams translated, in the same list as ours («كل التعريبات»): a game opens the same details panel with
   its facts and every translation of it, each with who made it. The button goes to that team's own page */
const TEAM_STEP = 60, TEAM = "team--";
let TEAMS = null, teamMax = TEAM_STEP, teamAsked = 0;
const READY_GENRE = {Action: "أكشن", Adventure: "مغامرات", RPG: "تقمّص أدوار", Strategy: "استراتيجية", Simulation: "محاكاة",
  Casual: "خفيفة", Indie: "مستقلة", Racing: "سباق", Sports: "رياضة", "Massively Multiplayer": "جماعية ضخمة", "Free To Play": "مجانية"};
async function loadTeams() {
  if (TEAMS || Date.now() - teamAsked < 60000) return;
  teamAsked = Date.now();
  const r = await api("/api/ready", {});
  if (!r.games) return;                // offline: our own list is there, the next visit asks again
  TEAMS = r;
  if (!S) return;
  if (PAGE !== "all") { renderNav(); if (SEL) renderDetail(); return; }
  renderNav();
  addTeams();
}
const teamKey = (t) => String(t || "").toLowerCase().replace(/[^a-z0-9\u0600-\u06ff]+/g, "");
const sameGame = (x, g) => (x.appid && g.store === "steam" && x.appid === String(g.appid || "")) || teamKey(x.name) === teamKey(g.name_en);
/* the teams' games our own catalog does not have; one it has shows theirs inside its details */
function teamGames(q) {
  if (!TEAMS) return [];
  const k = teamKey(q);
  return TEAMS.games.filter((x) => (!q || (k && teamKey(x.name).includes(k))) && !S.games.some((g) => sameGame(x, g)));
}
function teamPic(x, cls) {
  const box = el("span", {class: "art " + cls, "aria-hidden": "true"}), name = () => el("span", {class: "titletile", text: x.name});
  if (!x.pic) { box.append(name()); return box; }
  const img = el("img", {class: "pic", src: "/api/ready-pic/" + x.id + "/wide?t=" + encodeURIComponent(TOKEN), alt: "", decoding: "async", loading: "lazy"});
  img.addEventListener("error", () => img.replaceWith(name()));
  box.append(img);
  return box;
}
const teamLabel = (x) => x.from.length === 2 ? "تعريبان" : x.from.length > 2 ? x.from.length + " تعريبات" : "عند " + TEAMS.sources[x.from[0].s].name;
function teamCard(x) {
  const id = TEAM + x.id, covers = VIEW === "covers", open = () => openGame(id);
  const li = el("li", {class: "card " + (covers ? "tile" : "lrow") + (SEL === id ? " sel" : ""), "data-id": id});
  const at = {type: "button", class: covers ? "tilelink" : "rowlink", "data-act": "open", "aria-current": SEL === id ? "true" : null, "aria-label": covers ? x.name + "، " + teamLabel(x) : null, onclick: open};
  if (covers) li.append(teamPic(x, "tart"), el("button", at, el("bdi", {dir: "auto", text: x.name})), el("span", {class: "tsub", text: teamLabel(x)}));
  else li.append(el("button", at, teamPic(x, "thumb"), el("span", {class: "rtxt"}, el("bdi", {class: "nm", dir: "auto", text: x.name}), el("span", {class: "sub", text: teamLabel(x)}))));
  return li;
}
function teamOffers(x, title) {
  return el("div", {class: "dsec"}, el("h3", {text: title}), el("ul", {class: "tmlist"}, ...x.from.map((f, n) => el("li", {},
    el("span", {class: "nm", text: TEAMS.sources[f.s].name + (f.by ? " (" + f.by + ")" : "")}),
    el("button", {type: "button", class: "secondary", "data-act": "team-" + n, text: "صفحة التحميل", "aria-label": "صفحة التحميل عند " + TEAMS.sources[f.s].name,
      onclick: async () => okOrToast(await api("/api/ready-open", {id: x.id, n}))})))),
  el("p", {class: "soft", text: "الزر يفتح صفحة التعريب في متصفحك، والشكر لمن عرّبها. المكتبة لا تنزّل هذه الملفات ولا تثبّتها."}));
}
function teamPanel(x) {
  const facts = [["المنصة", x.plat.join("، ")], ["الناشر", x.pub], ["المطوّر", x.dev], ["سنة الإصدار", x.year], ["النوع", x.genres.map((g) => READY_GENRE[g]).filter(Boolean).join("، ")],
    ["العربية الرسمية", {audio: "نعم، نصاً وصوتاً", text: "نعم، نصاً", none: "لا"}[x.official]]].filter((f) => f[1]);
  return [el("div", {class: "tmhead"}, teamPic(x, "tmpic"), el("h2", {id: "d-title"}, el("bdi", {dir: "auto", text: x.name})),
    x.owned ? el("span", {class: "pill k", text: "عندك هذه اللعبة"}) : ""),
  el("div", {class: "dsec"}, el("dl", {class: "tmfacts"}, ...facts.map(([k, v]) => el("div", {}, el("dt", {text: k}), el("dd", {}, el("bdi", {dir: "auto", text: v})))))),
  teamOffers(x, x.from.length > 1 ? "التعريبات المتوفرة" : "التعريب المتوفر")];
}

/* «حالة العربية في كل ألعابي»: every game on this PC, ours or not, in one of four states */
const AR_STATE = {
  ours: ["k", "معرّبة عندنا"],
  official: ["k", "فيها عربية رسمية"],
  none: ["w", "بلا عربية"],
  unknown: ["i", "غير معروف"],
};
let arFilter = "", arTimer = null;
async function arabicPage(body) {
  clearTimeout(arTimer);
  const r = await api("/api/arabic-status", {});
  if (PAGE !== "arabic") return;
  if (!r.games) { body.replaceChildren(pageError(r)); return; }
  const keep = body.scrollTop;
  $("count").textContent = r.games.length ? r.games.length + " لعبة على هذا الحاسوب" : "";
  const out = [];
  const exp = el("div", {class: "explain"}, el("strong", {text: "كيف نعرف؟"}),
    el("p", {text: "«معرّبة عندنا»: لها تعريب في هذه المكتبة. لباقي ألعاب Steam نسأل متجر Steam عن لغاتها: نرسل رقم اللعبة فقط، "
      + "بلا حساب ولا أي معلومة أخرى، لعبةً بعد لعبة على مهل، ونحفظ الجواب أسبوعاً. ألعاب المتاجر الأخرى تبقى «غير معروف»."}));
  if (!r.lookup) {
    exp.append(el("p", {}, el("strong", {text: "السؤال متوقف الآن من الإعدادات، "}),
      document.createTextNode("فنعرض ما نعرفه فقط.")),
      el("div", {class: "acts"}, el("button", {type: "button", class: "secondary", "data-act": "lookup-on", text: "شغّل السؤال من الإعدادات",
        onclick: () => goPage("settings", "set-lang")})));
  } else exp.append(el("div", {class: "acts"}, el("button", {type: "button", class: "linkish", text: "أوقف السؤال من الإعدادات",
    onclick: () => goPage("settings", "set-lang")})));
  out.push(exp);
  if (r.pending > 0) out.push(el("p", {class: "note r", role: "status"}, el("span", {text: "نسأل متجر Steam عن " + r.pending
    + (r.pending === 1 ? " لعبة" : " ألعاب") + " الآن. تمتلئ القائمة وحدها؛ لا تحتاج أن تنتظر هنا."})));
  else if (r.later) out.push(el("p", {class: "note w", text: "لم نستطع السؤال عن بعض الألعاب الآن (لا اتصال، أو طلب المتجر أن ننتظر). نعيد المحاولة لاحقاً وحدنا."}));
  if (!r.games.length) {
    out.push(el("div", {class: "empty"}, el("span", {class: "eic"}, icon("gamepad")), el("h2", {text: "لم نجد ألعاباً على هذا الحاسوب"}),
      el("p", {text: "نقرأ ألعاب Steam وEpic وGOG المثبّتة. إن كانت لعبتك في مجلد آخر فحدّده من تفاصيلها في «كل التعريبات»."})));
    body.replaceChildren(...out);
    return;
  }
  const chips = el("div", {class: "chips arch", role: "group", "aria-label": "اعرض"});
  const opts = [["", "الكل", r.games.length], ...Object.entries(AR_STATE).map(([k, [, t]]) => [k, t, r.counts[k] || 0])];
  for (const [k, t, n] of opts) {
    chips.append(el("button", {type: "button", class: "chip", "aria-pressed": String(arFilter === k), "data-filter": k,
      onclick: () => { arFilter = k; arabicPage(body); }}, el("span", {text: t}), el("span", {class: "cn", text: String(n)})));
  }
  out.push(chips);
  const ul = el("ul", {class: "lrows arlist"});
  for (const x of r.games.filter((x) => !arFilter || x.arabic === arFilter)) {
    const [tone, label] = AR_STATE[x.arabic] || AR_STATE.unknown;
    const sub = el("span", {class: "sub"}, el("span", {class: "st " + tone, text: label + (x.arabic === "official" && x.audio ? "، بصوت عربي أيضاً" : "")}),
      el("span", {class: "sep", "aria-hidden": "true", text: "·"}), el("span", {text: {steam: "Steam", epic: "Epic", gog: "GOG"}[x.store] || x.store}));
    const txt = el("span", {class: "rtxt"}, el("bdi", {class: "nm", dir: "auto", text: x.name}), sub);
    if (x.arabic === "official") txt.append(el("span", {class: "how", text: "فعّلها من إعدادات اللغة داخل اللعبة، أو في Steam: زر أيمن على اللعبة ← خصائص ← عام ← اللغة ← العربية."}));
    if (x.arabic === "unknown" && r.pending > 0 && x.store === "steam" && r.lookup) sub.append(el("span", {class: "sk line", "aria-hidden": "true"}));
    const li = el("li", {class: "lrow arow", "data-key": x.key}, el("div", {class: "rowlink"}, art(x.cover, x.name, "thumb", true), txt));
    if (x.arabic === "ours" && x.id) li.append(el("button", {type: "button", class: "go k", "data-act": "card", text: "افتح تعريبها",
      "aria-label": "افتح تعريب " + x.name, onclick: () => openFromAnywhere(x.id)}));
    else if (x.arabic === "none") li.append(el("button", {type: "button", class: "go w", "data-act": "request", text: "اطلب تعريبها",
      "aria-label": "اطلب تعريب " + x.name, onclick: () => requestGame(x.name)}));
    ul.append(li);
  }
  out.push(ul.childElementCount ? ul : el("p", {class: "soft", text: "لا ألعاب في هذا القسم."}));
  body.replaceChildren(...out);
  body.scrollTop = keep;
  if (r.pending > 0 && r.lookup) arTimer = setTimeout(() => { if (PAGE === "arabic" && !document.hidden) arabicPage(body); }, 2500);
}

/* «ما الجديد»: translations added or updated since the last visit (open one: its details) */
function newsPage(body) {
  const list = (S && S.whats_new) || [];
  $("count").textContent = list.length ? list.length + " جديد" : "";
  const out = [];
  if (!list.length) {
    out.push(el("div", {class: "empty"}, el("span", {class: "eic"}, icon("spark")), el("h2", {text: "لا جديد الآن"}),
      el("p", {text: "نخبرك هنا حين يُضاف تعريب جديد أو يُحدَّث تعريب."})));
  } else {
    const ul = el("ul", {class: "lrows wnlist"});
    for (const x of list) {
      const g = S.games.find((y) => y.id === x.id);
      const sub = el("span", {class: "sub"}, el("span", {class: "st " + (x.kind === "new" ? "k" : "r"), text: x.kind === "new" ? "جديد" : "تحديث"}),
        el("span", {class: "sep", "aria-hidden": "true", text: "·"}), el("bdi", {dir: "ltr", text: x.version || ""}));
      if (x.added) sub.append(el("span", {class: "sep", "aria-hidden": "true", text: "·"}), el("span", {text: "أُضيف " + x.added}));
      const inner = [art(x.id, x.name_ar, "thumb", !!(g && g.has_cover)), el("span", {class: "rtxt"}, el("span", {class: "nm", text: x.name_ar}), sub)];
      ul.append(el("li", {class: "lrow", "data-wn": x.id}, g
        ? el("button", {type: "button", class: "rowlink", "data-act": "open", onclick: () => openFromAnywhere(x.id)}, ...inner)
        : el("div", {class: "rowlink"}, ...inner)));
    }
    out.push(ul);
  }
  out.push(el("div", {class: "acts"}, el("button", {type: "button", class: "ghost", text: "ما الجديد في المكتبة نفسها", onclick: () => appChangesDialog()})));
  body.replaceChildren(...out);
}

/* ---------------------------------------------------------------- «شكراً للمعرّبين» (from the catalog) */
function thanksDialog() {
  const by = new Map();
  for (const g of S.games) {
    const t = (g.translator || "").trim();
    if (!t || g.offline) continue;
    if (!by.has(t)) by.set(t, []);
    by.get(t).push(g.name_ar);
  }
  const body = [el("p", {text: "كل تعريب هنا صنعه أشخاص بوقتهم وجهدهم. شكراً لهم."})];
  if (!by.size) body.push(el("p", {class: "soft", text: "سنذكر هنا أسماء المعرّبين حين تُضاف إلى الفهرس."}));
  else {
    const ul = el("ul", {class: "store-list"});
    for (const [t, names] of [...by.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0], "ar"))) {
      ul.append(el("li", {}, el("div", {}, el("strong", {dir: "auto", text: t}), el("small", {class: "soft", text: names.join("، ")})),
        el("bdi", {class: "size", text: names.length === 1 ? "تعريب واحد" : names.length === 2 ? "تعريبان" : names.length + " تعريبات"})));
    }
    body.push(ul);
  }
  dialog("شكراً للمعرّبين", body, [{text: "إغلاق", value: true, cls: "primary"}]);
}
$("thanks").addEventListener("click", thanksDialog);

