/* مكتبة عرّبها: the windows that are not a game card (no games here, help, «ما الجديد في المكتبة», the app's update, storage, the gallery, requests, «الأكثر طلباً», «شكراً للمعرّبين»). Loaded after core.js (index.html: core, screens, cards, app). */
"use strict";

/* ---------------------------------------------------------------- no game of the library on this PC */
function noGames(s) {
  const box = $("nogames");
  const none = !s.query && s.games.length > 0 && !s.games.some((g) => g.mine) && !s.catalog.error_ar
    && !$("show").value && !$("scope").value;
  box.hidden = !none;
  if (!none) { box.replaceChildren(); return; }
  const gp = s.games.filter((g) => g.status && g.status.gamepass).map((g) => g.name_ar);
  const ul = el("ul", {class: "why-list"},
    el("li", {}, el("strong", {text: "اللعبة غير مثبّتة بعد: "}), document.createTextNode("ثبّتها من Steam ثم اضغط «ابحث مرة أخرى».")),
    el("li", {}, el("strong", {text: "اللعبة في مجلد آخر أو على قرص آخر: "}),
      document.createTextNode("في بطاقة اللعبة اضغط زر النقاط (⋯) ثم «حدّد مجلد اللعبة».")),
    el("li", {}, el("strong", {text: "نسخة Game Pass أو متجر مايكروسوفت: "}),
      document.createTextNode("لا يُثبَّت عليها التعريب، لأن ويندوز يحمي ملفاتها" + (gp.length ? ". وجدنا منها: " + gp.join("، ") : "") + ".")),
    el("li", {}, el("strong", {text: "لعبتك ليست في المكتبة بعد: "}), document.createTextNode("اطلب تعريبها، ونعرّب الأكثر طلباً أولاً.")));
  box.replaceChildren(
    el("h2", {id: "nogames-h", text: "لم نجد على هذا الحاسوب لعبة لها تعريب هنا"}),
    el("p", {text: "التعريبات كلها تحت. هذه أسباب شائعة لعدم ظهور لعبتك، وما تفعله في كل حالة:"}), ul,
    el("div", {class: "acts"},
      el("button", {type: "button", class: "primary", text: "ابحث مرة أخرى", onclick: () => load({refresh: true})}),
      el("button", {type: "button", class: "secondary", text: "اطلب تعريب لعبة", onclick: () => requestGame("")}),
      el("button", {type: "button", class: "ghost", text: "مساعدة", onclick: () => helpDialog("notfound")})));
}

/* ---------------------------------------------------------------- help */
const HELP = [
  ["install", "كيف أثبّت تعريباً؟", [
    "ابحث عن لعبتك، ثم اضغط «ثبّت التعريب» على بطاقتها.",
    "نفحص أولاً: هل اللعبة مغلقة؟ هل تكفي المساحة؟ ثم نحفظ نسخة من ملفات اللعبة الأصلية قبل أي تغيير.",
    "بعد التثبيت شغّل اللعبة كالعادة. إن احتاجت خطوة منك لتظهر العربية نخبرك بها."]],
  ["notfound", "لماذا لا تظهر لعبتي في «ألعابك المتوافقة»؟", [
    "اللعبة غير مثبّتة، أو مثبّتة في مجلد لا نعرفه: افتح بطاقتها، اضغط زر النقاط (⋯)، ثم «حدّد مجلد اللعبة».",
    "نسخة Game Pass أو متجر مايكروسوفت لا تُدعم (انظر السؤال التالي).",
    "إن لم تكن اللعبة في المكتبة أصلاً فاضغط «اطلب تعريب لعبة». لا يلزمك أي حساب."]],
  ["request", "كيف أطلب تعريب لعبة؟", [
    "اضغط «اطلب تعريب لعبة» واكتب اسمها، ثم «افتح صفحة الطلب»: تفتح صفحة الطلبات في موقعنا والاسم مكتوب، فاضغط زر الإرسال.",
    "في «الأكثر طلباً» أسفل الصفحة ترى ما يطلبه الناس، واضغط «أريدها أيضاً» لتضيف صوتك. نعرّب الأكثر طلباً أولاً."]],
  ["gamepass", "عندي اللعبة من Game Pass أو متجر مايكروسوفت", [
    "ويندوز يحمي ملفات هذه النسخ فلا يمكن تعديلها، وهي تختلف عن نسخة Steam التي صُنع لها التعريب.",
    "لذلك لا نثبّت التعريب عليها كي لا تتلف اللعبة. التعريب يعمل مع نسخة Steam (أو المتجر المكتوب على البطاقة)."]],
  ["reverted", "رجعت اللعبة إلى الإنجليزية (تحدّثت اللعبة أو أعاد Steam الملفات)", [
    "حين يحدّث Steam اللعبة أو تختار «التحقق من سلامة الملفات» قد يعيد ملفات اللعبة الأصلية مكان التعريب.",
    "اضغط «أعد تثبيت التعريب» على بطاقة اللعبة. إن تحدّثت اللعبة فأزل التعريب أولاً ثم ثبّته من جديد.",
    "إن فعّلت «التشغيل مع ويندوز» من الإعدادات نخبرك بتنبيه حين يحدث هذا."]],
  ["antivirus", "نبّهني برنامج الحماية أو اختفى ملف", [
    "بعض برامج الحماية تظن خطأً أن ملفات التعريب خطرة. لا تُطفئ الحماية.",
    "اضغط «افتح أمان Windows» على البطاقة، ثم استرجع الملف من «سجل الحماية»، ثم اضغط «أعد المحاولة»."]],
  ["manual", "التثبيت اليدوي (بدون البرنامج)", [
    "من زر النقاط (⋯) اختر «نزّل الملف فقط»، ثم اضغط «خطوات التثبيت اليدوي».",
    "تظهر لك أربع خطوات مع زرّين: واحد يفتح الملف المنزّل، وآخر يفتح مجلد اللعبة. انسخ محتوى الملف إلى مجلد اللعبة.",
    "التثبيت من داخل البرنامج أفضل: يحفظ نسخة احتياطية وتزيله بضغطة."]],
  ["remove", "كيف أزيل التعريب أو ألعب بالإنجليزية؟", [
    "«أزل التعريب» يرجع ملفات اللعبة الأصلية كما كانت.",
    "«عطّل التعريب» يوقفه دون حذفه، و«فعّل» يعيده. و«العب بالإنجليزية هذه المرة» يعيده وحده بعد إغلاق اللعبة."]],
  ["page", "لماذا يفتح بعض التعريبات المتصفح؟", [
    "هذه التعريبات تُثبَّت بمثبّت خاص أو إضافة داخل اللعبة، والبرنامج لا يشغّل ملفات التعريب المنزّلة أبداً حفاظاً على أمانك.",
    "لذلك نفتح صفحة التعريب وفيها الخطوات."]],
  ["storage", "كم يأخذ البرنامج من مساحة؟", [
    "النسخ الاحتياطية لملفات ألعابك الأصلية تبقى ما دام التعريب مثبّتاً، وتُحذف حين تزيله.",
    "من «مساحة التخزين» أسفل الصفحة ترى كل شيء وتنظّف ما لا يلزم بضغطة."]],
  ["running", "قال البرنامج إن اللعبة أو Steam يعمل", [
    "أغلق اللعبة تماماً (وتأكد أنها ليست مصغّرة قرب الساعة)، ثم اضغط «أعد المحاولة».",
    "يمكن أن يبقى Steam مفتوحاً، لكن انتظر حتى ينتهي من تحديث اللعبة أو تنزيلها."]],
  ["space", "قال البرنامج إن المساحة لا تكفي", [
    "نحتاج مساحة للملف المنزّل وللنسخة الاحتياطية من ملفات اللعبة الأصلية.",
    "احذف ما لا يلزم من القرص الذي عليه اللعبة، أو نظّف من «مساحة التخزين» أسفل الصفحة، ثم أعد المحاولة."]],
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
    "حين يُضاف تعريبها نخبرك في أعلى الصفحة، وبتنبيه من ويندوز إن فعّلت «التشغيل مع ويندوز»."]],
  ["rate", "كيف أقيّم تعريباً؟ وماذا تعني النجوم؟", [
    "في تعريب مثبّت عندك افتح «⋯» أو «التفاصيل» واختر «قيّم هذا التعريب». تفتح صفحة في المتصفح: اختر النجوم والسبب ثم «أرسل التقييم».",
    "التقييم مجهول: لا يُرسل إلا اسم اللعبة ونسخة التعريب والنجوم والسبب. تظهر الأرقام حين يقيّم التعريبَ ثلاثة على الأقل، وهي تقريبية."]],
  ["report-line", "رأيت سطراً مترجماً خطأً في اللعبة: كيف أبلّغ عنه؟", [
    "في تعريب مثبّت عندك افتح «التفاصيل» واختر «بلّغ عن سطر خاطئ». اكتب كلمات رأيتها في السطر، ثم اختر السطر والسبب واضغط «تابع إلى صفحة البلاغ».",
    "تفتح صفحة في المتصفح: اضغط فيها «أرسل البلاغ». يُرسل رقم السطر والسبب فقط، ونص السطر يبقى على جهازك. يظهر الزر في التعريبات الحديثة فقط."]],
  ["transfer", "اشتريت حاسوباً جديداً: كيف أنقل تعريباتي؟", [
    "اضغط «انقل تعريباتي إلى جهاز آخر» أسفل الصفحة ثم «احفظ قائمة تعريباتي»، وانقل الملف إلى الجهاز الجديد.",
    "هناك ثبّت المكتبة وألعابك، ثم افتح القائمة: نثبّت كل التعريبات الجاهزة بضغطة."]],
  ["keys", "اختصارات لوحة المفاتيح", [
    "/ : انتقل إلى البحث.  ؟ : افتح المساعدة.  Esc : أغلق النافذة أو التنبيه أو امسح البحث.",
    "في قائمة النقاط (⋯) تنقّل بالسهمين."]],
  ["stuck", "لم أجد حلاً", [
    "اضغط «أنشئ ملف تشخيص» أسفل الصفحة وأرسله لنا مع وصف المشكلة. لا يحوي اسمك ولا ملفاتك الشخصية."]],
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

/* keyboard: «/» the search, «؟» the help (never while typing or with a window open) */
document.addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.altKey || e.metaKey || $("dlg").open) return;
  const t = e.target;
  if (t && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName))) return;
  if (e.key === "/") { e.preventDefault(); $("q").focus(); }
  else if (e.key === "?" || e.key === "؟") { e.preventDefault(); helpDialog("keys"); }
});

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
async function appUpdate(lib) {
  const r = await runJob("/api/app-update", {id: APP_JOB, name_ar: "مكتبة عرّبها"});
  if (!r || r._bad || !r.app_update) return;
  const runs = !!r.can_run;
  const v = await dialog("التحديث جاهز", [
    el("p", {text: "نزّلنا الإصدار " + lib.version + " وتحققنا من أنه الملف الصحيح (بصمته تطابق الفهرس)."}),
    el("p", {text: runs ? "اضغط «ثبّت الآن»: نغلق المكتبة ونفتح المثبّت، فاضغط فيه «التالي» حتى ينتهي. تعريباتك المثبّتة تبقى كما هي."
      : "اضغط «افتح المجلد»، ثم أغلق المكتبة وافتح الملف المنزّل واضغط فيه «التالي» حتى ينتهي. تعريباتك المثبّتة تبقى كما هي."})],
    [{text: "لاحقاً", value: false}, {text: runs ? "ثبّت الآن" : "افتح المجلد", value: true, cls: "primary"}], {focus: "primary"});
  if (!v) return;
  const x = await api("/api/app-update-run", {});
  if (!x.ok) { okOrToast(x); return; }
  if (x.started) {
    document.body.replaceChildren(el("main", {class: "closed"}, el("h1", {class: "brand", text: "يُثبَّت التحديث الآن"}),
      el("p", {text: "أغلقنا المكتبة. أكمل خطوات المثبّت، ثم افتح مكتبة عرّبها من قائمة ابدأ."})));
    setTimeout(() => window.close(), 1200);
  } else toast("فتحنا المجلد. الملف اسمه " + x.file + ".");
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
$("storage").addEventListener("click", storageDialog);

/* ---------------------------------------------------------------- before / after gallery */
function shotSrc(g, n, side) { return "/api/shot/" + encodeURIComponent(g.id) + "/" + n + "/" + side + "?t=" + encodeURIComponent(TOKEN); }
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
async function requestGame(prefill) {
  const inp = el("input", {type: "text", id: "req-name", maxlength: "120", value: prefill || "", autocomplete: "off"});
  const v = await dialog("اطلب تعريب لعبة", [
    el("p", {text: "اكتب اسم اللعبة التي تريد تعريبها. نجمع الطلبات ونعرّب الأكثر طلباً أولاً."}),
    el("label", {for: "req-name", text: "اسم اللعبة"}), inp,
    el("p", {class: "small soft", text: "«افتح صفحة الطلب» يفتح صفحة الطلبات في موقعنا واسم اللعبة مكتوب؛ اضغط فيها زر الإرسال. لا يلزمك أي حساب."}),
    el("button", {type: "button", class: "linkish", text: "اعرض الألعاب الأكثر طلباً", onclick: () => popularDialog()})],
    [{text: "إلغاء", value: null}, {text: "انسخ نص الطلب", value: "copy"}, {text: "افتح صفحة الطلب", value: "open", cls: "primary"}], {focus: "first"});
  if (!v) return;
  const name = inp.value.trim();
  if (name.length < 2) { toast("اكتب اسم اللعبة أولاً.", true); return; }
  if (v === "open") { okOrToast(await api("/api/request-game", {name, open: true})); return; }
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
      $("dlg").close(); $("q").value = x.name; $("qclear").hidden = false; load(); }}));
    else {
      li.append(el("button", {type: "button", class: "ghost", text: "أريدها أيضاً", "aria-label": "أريد تعريب " + x.name + " أيضاً",
        onclick: () => api("/api/request-game", {name: x.name, open: true}).then((y) => { okOrToast(y);
          if (y.ok) toast("فتحنا صفحة الطلب واسم اللعبة مكتوب. اضغط فيها زر الإرسال."); })}));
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

/* ---------------------------------------------------------------- «قريباً» (the catalog's announced translations) */
async function upcomingDialog() {
  const r = await api("/api/upcoming", {});
  if (!r.upcoming) { okOrToast(r); return; }
  const body = [el("p", {text: "تعريبات نعمل عليها الآن. اضغط «أخبرني حين تجهز» ونخبرك حين تُنشر."})];
  if (!r.upcoming.length) body.push(el("p", {class: "soft", text: "لا توجد تعريبات معلنة الآن."}));
  const ul = el("ul", {class: "store-list"});
  for (const x of r.upcoming) {
    const info = el("div", {}, el("strong", {text: x.name_ar}), el("small", {class: "soft", dir: "auto", text: x.name_en}));
    if (x.owned) info.append(el("small", {class: "soft", text: "اللعبة على حاسوبك"}));
    if (x.expected) info.append(el("small", {class: "soft"}, document.createTextNode("الموعد المتوقع: "), el("bdi", {dir: "ltr", text: x.expected})));
    if (x.note_ar) info.append(el("small", {class: "soft", text: x.note_ar}));
    const b = el("button", {type: "button", class: "ghost follow", "aria-label": "أخبرني حين يجهز تعريب " + x.name_ar});
    const show = (v) => { b.setAttribute("aria-pressed", String(v)); b.replaceChildren(icon(v ? "ok" : "bell"),
      document.createTextNode(v ? " سنخبرك" : " أخبرني حين تجهز")); };
    show(!!x.followed);
    b.addEventListener("click", async () => {
      const v = b.getAttribute("aria-pressed") !== "true";
      const y = await api("/api/follow", {upcoming: x.id, on: v});
      if (!y.ok) { okOrToast(y); return; }
      show(v);
      toast(v ? "سنخبرك حين يُنشر تعريب " + x.name_ar + "." : "ألغينا المتابعة.");
    });
    ul.append(el("li", {}, info, b));
  }
  if (r.upcoming.length) body.push(ul);
  dialog("قريباً", body, [{text: "إغلاق", value: true, cls: "primary"}]);
}
$("upcoming").addEventListener("click", () => upcomingDialog());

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

