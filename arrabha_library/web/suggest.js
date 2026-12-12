/* مكتبة عرّبها: «اقترح تصحيحاً لهذا السطر» and «اقتراحاتي» (suggest.py has the rules and the contract). The player finds
   the line (the installed translation's own index, as «بلّغ عن سطر خاطئ»; free text for an older translation), types
   the Arabic he thinks is right and, if he likes, one reason from a fixed list; the program checks it (placeholders,
   numbers, plain text, length: /api/suggest_check, never only here), shows exactly what will leave the PC, then opens
   the site's report page with the suggestion (or the prefilled GitHub issue / a text to copy). Loaded after cards.js. */
"use strict";

const SUGGEST_WHY = [["meaning", "خطأ في المعنى"], ["grammar", "إملاء أو نحو"], ["gender", "مذكر/مؤنث"],
  ["english", "كلمة بقيت بالإنجليزية"], ["context", "لا يناسب المكان"], ["other", "غير ذلك"]];
const SUGGEST_MAX = 300;
/* a game line on screen: right to left, its tags and placeholders isolated left to right («<b>» stays «<b>») */
const SG_TOKEN = /(<\/?[A-Za-z#][^<>\n]*>|\{[^{}\n]*\}|\[\/?[A-Za-z_][^\]\n]*\]|%[-+#0-9.$]*[A-Za-z%]|\\[A-Za-z]{1,3}(?:\[[^\]\n]*\])?|\$\{?\w+\}?\$?)/;
function arLine(text, cls) {
  const b = el("bdi", {dir: "rtl", lang: "ar", class: cls || null});
  String(text || "").split(SG_TOKEN).forEach((part, i) => {
    if (!part) return;
    b.append(i % 2 ? el("bdi", {dir: "ltr", class: "sg-tok", text: part}) : document.createTextNode(part));
  });
  return b;
}
function isoText(text) {                  // a sentence of ours that names tokens: each token isolated
  const s = el("span");
  String(text || "").split(SG_TOKEN).forEach((part, i) => { if (part) s.append(i % 2 ? el("bdi", {dir: "ltr", text: part}) : document.createTextNode(part)); });
  return s;
}
/* a long window on a small screen opens at its title, not scrolled down to the focused button */
function topOfDialog() { $("dlg").scrollTop = 0; $("dlg-body").scrollTop = 0; }
const SUGGEST_PUBLIC = "اقتراحك نص عام: يُنشر كما كتبته ويقرؤه صانع التعريب وغيره. لا تكتب فيه اسمك أو أي شيء عنك.";

/* the editor: the current Arabic (or, free text, a box for the line as he sees it), his text, the reason, the live check */
function suggestEditor(g, st, onCheck) {
  const free = st.mode === "free";
  const seen = free ? el("textarea", {id: "sg-seen", dir: "rtl", lang: "ar", rows: "2", maxlength: "800", spellcheck: "false",
    "aria-describedby": "sg-seen-help"}) : null;
  if (seen) seen.value = st.cur || "";
  const text = el("textarea", {id: "sg-text", dir: "rtl", lang: "ar", rows: "3", maxlength: "1200", spellcheck: "false",
    "aria-describedby": "sg-count sg-check", "aria-keyshortcuts": "Control+Enter"});
  text.value = st.text || "";
  const count = el("p", {class: "small soft sg-count", id: "sg-count", "aria-live": "off"});
  const why = el("select", {id: "sg-why"}, el("option", {value: "", text: "لم أختر سبباً"}),
    ...SUGGEST_WHY.map(([c, t]) => el("option", {value: c, text: t})));
  why.value = st.why || "";
  const check = el("div", {class: "sg-check", id: "sg-check", role: "status", "aria-live": "polite"});
  const box = el("div", {class: "sg-edit"},
    free ? el("label", {for: "sg-seen", text: "السطر كما تراه في اللعبة"}) : el("p", {class: "sg-lbl", text: "الترجمة الحالية"}),
    free ? seen : el("p", {class: "sg-cur", id: "sg-cur"}, arLine(st.cur)),
    free ? el("p", {class: "small soft", id: "sg-seen-help", text: "انسخه حرفاً بحرف، مع الرموز والأرقام كما تظهر."}) : null,
    el("label", {for: "sg-text", text: "تصحيحك"}), text, count,
    el("label", {for: "sg-why", text: "السبب (اختياري)"}), why, check);
  let timer = null, seq = 0;
  const counted = () => {
    const n = [...text.value].length;
    count.textContent = "";
    count.append(el("bdi", {dir: "ltr", text: n + " / " + SUGGEST_MAX}), document.createTextNode(" حرف"));
    count.classList.toggle("over", n > SUGGEST_MAX);
  };
  const run = async () => {
    const my = ++seq;
    st.text = text.value; st.why = why.value;
    if (seen) st.cur = seen.value;
    if (!st.text.trim() || (free && !st.cur.trim()) || (!free && !st.line)) { check.replaceChildren(); onCheck(null); return; }
    const r = await api("/api/suggest_check", {id: g.id, line: free ? "" : st.line, base: st.base, current: free ? st.cur : "",
      text: st.text, why: st.why, reason: st.reason || ""});
    if (my !== seq) return;
    if (!r.ok) { check.replaceChildren(el("p", {class: "sg-bad", text: r.message_ar || "تعذّر فحص اقتراحك."})); onCheck(null); return; }
    if (r.problems.length) {
      check.replaceChildren(el("div", {class: "note w"}, el("strong", {text: "قبل أن نرسله:"}),
        el("ul", {class: "why-list"}, ...r.problems.map((p) => el("li", {}, isoText(p))))));
    } else {
      check.replaceChildren(el("p", {class: "sg-ok"}, icon("ok"), el("span", {text: "اجتاز اقتراحك الفحص: الرموز والأرقام كما في السطر."})));
    }
    onCheck(r);
  };
  const soon = () => { counted(); onCheck(null); clearTimeout(timer); timer = setTimeout(run, 300); };   // never a stale «ready»
  text.addEventListener("input", soon);
  why.addEventListener("change", soon);
  if (seen) seen.addEventListener("input", soon);
  counted();
  return {node: box, text, run};
}

/* the search part (a line of the installed index), the same search as «بلّغ عن سطر خاطئ» */
function suggestSearch(g, st, onPick) {
  const q = el("input", {type: "search", id: "sg-q", maxlength: "200", autocomplete: "off", "aria-describedby": "sg-status"});
  q.value = st.q || "";
  const list = el("div", {class: "rl-list", id: "sg-list", role: "radiogroup", "aria-label": "الأسطر التي وجدناها"});
  const status = el("p", {class: "small soft", id: "sg-status", role: "status", "aria-live": "polite",
    text: "اكتب كلمتين على الأقل من السطر كما ظهر في اللعبة."});
  let timer = null, seq = 0, found = [];
  const run = async () => {
    const my = ++seq, text = q.value.trim();
    st.q = text;
    if (text.length < 2) { list.replaceChildren(); status.textContent = "اكتب كلمتين على الأقل من السطر كما ظهر في اللعبة."; return; }
    const r = await api("/api/lines", {id: g.id, q: text});
    if (my !== seq) return;
    if (!r.ok) { list.replaceChildren(); status.textContent = r.message_ar || "تعذّر البحث."; return; }
    found = r.lines;
    list.replaceChildren(...found.map((x, i) => el("div", {}, el("label", {},
      el("input", {type: "radio", name: "sg-line", value: String(i), id: "sg-l" + i}),
      arLine(x.ar, "rl-ar"),
      x.en ? el("bdi", {dir: "ltr", class: "small soft rl-en", text: x.en}) : null))));
    status.textContent = found.length ? (r.more ? "أول " + found.length + " سطراً. اكتب كلمات أكثر لتضييق البحث." : "اختر السطر الذي رأيته.")
      : "لم نجد سطراً بهذه الكلمات. جرّب كلمات أخرى من السطر نفسه.";
  };
  q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 250); });
  list.addEventListener("change", (e) => { const x = found[+e.target.value]; if (x) onPick(x); });
  if (q.value) run();
  return [el("label", {for: "sg-q", text: "ابحث في أسطر التعريب المثبّت عندك"}), q, status, list];
}

/* one window: find the line, write the correction; answers the last good check (or null) */
async function suggestEditDialog(g, st) {
  const free = st.mode === "free";
  let last = null;
  const go = () => $("dlg-actions").querySelector(".primary");
  const why = el("p", {class: "why", id: "sg-go-why"});
  const ready = (r) => {
    last = r && r.problems && !r.problems.length ? r : null;
    const b = go();
    if (b) { b.disabled = !last; b.setAttribute("aria-describedby", "sg-go-why"); }
    why.textContent = last ? "" : !free && !st.line ? "اختر السطر أولاً." : "اكتب تصحيحاً يجتاز الفحص أولاً.";
  };
  const ed = suggestEditor(g, st, ready);
  const editWrap = el("div", {class: "sg-editwrap"}, ed.node);
  const parts = [el("p", {text: free
    ? "هذا التعريب لا يحمل قائمة أسطره، فاكتب السطر كما تراه في اللعبة ثم تصحيحك. نتحقق أن الرموز والأرقام بقيت كما هي."
    : "ابحث عن السطر الذي رأيته في اللعبة، ثم اكتب الترجمة التي تراها صحيحة. نتحقق أن الرموز والأرقام بقيت كما هي."})];
  let pickedBox = null, searchBox = null;
  const showSearch = (focus) => {
    searchBox.hidden = false; pickedBox.hidden = true; editWrap.hidden = !st.line;
    searchBox.replaceChildren(...suggestSearch(g, st, (x) => {
      const changed = st.line !== x.l || st.base !== x.b;
      st.line = x.l; st.base = x.b; st.cur = x.ar;
      if (changed || !ed.text.value) ed.text.value = x.ar;      // he edits the line, he does not retype it
      $("sg-cur").replaceChildren(arLine(x.ar));
      editWrap.hidden = false;
      ed.run();
    }));
    if (focus) $("sg-q").focus();
  };
  const showPicked = () => {
    pickedBox.replaceChildren(el("button", {type: "button", class: "linkish", id: "sg-other", text: "اختر سطراً آخر", onclick: () => {
      st.line = ""; st.base = ""; ready(null); showSearch(true); }}));
    pickedBox.hidden = false; searchBox.hidden = true; editWrap.hidden = false;
  };
  if (!free) {
    pickedBox = el("div", {class: "sg-picked"});
    searchBox = el("div", {class: "sg-search"});
    parts.push(searchBox, pickedBox, editWrap);
  } else parts.push(editWrap);
  parts.push(el("p", {class: "small soft", text: SUGGEST_PUBLIC}), why);
  ed.text.addEventListener("keydown", (e) => {
    if ((e.code === "Enter" || e.code === "NumpadEnter") && (e.ctrlKey || e.metaKey) && last) { e.preventDefault(); go()?.click(); }
  });
  const p = dialog((free ? "اقترح تصحيحاً: «" : "اقترح تصحيحاً لسطر: «") + g.name_ar + "»", parts,
    [{text: "إلغاء", value: null}, {text: "عاين قبل الإرسال", value: "preview", cls: "primary"}],
    {focus: "none"});
  $("dlg").classList.add("wide");
  ready(null);
  requestAnimationFrame(topOfDialog);
  if (!free && !st.line) showSearch(true);
  else {
    if (!free) showPicked();
    (free && !st.cur ? $("sg-seen") : ed.text).focus();
    if (st.text) ed.run();
  }
  return (await p) === "preview" ? last : null;
}

/* what leaves the PC, before it does */
async function suggestPreview(g, c) {
  const free = c.kind === "free";
  const offline = !!(S && S.catalog && S.catalog.origin === "cache");
  const dl = el("dl", {class: "kv sg-sends"});
  for (const [k, v] of c.sends) dl.append(el("dt", {text: k}), el("dd", {}, /^[\x20-\x7e]*$/.test(v) ? el("bdi", {dir: "ltr", text: v}) : arLine(v)));
  const body = [
    el("div", {class: "sg-pair"},
      el("div", {class: "sg-was"}, el("p", {class: "sg-lbl", text: free ? "كما تراه الآن" : "الترجمة الحالية"}),
        el("p", {}, arLine(c.current))),
      el("div", {class: "sg-new"}, el("p", {class: "sg-lbl", text: "اقتراحك"}), el("p", {}, arLine(c.clean)))),
    c.stripped ? el("p", {class: "small soft", text: "حذفنا من اقتراحك رموزاً خفية لا تظهر على الشاشة (مثل علامات اتجاه النص)."}) : null,
    el("h3", {text: "ما يُرسل بالضبط"}), dl,
    el("p", {class: "small soft", text: free
      ? "لا يُرسل شيء آخر عن جهازك. «افتح بلاغاً على GitHub» يفتح المتصفح لأنه يحتاج حساب GitHub الخاص بك ولا خادم للبرنامج يستقبله، والبلاغ هناك عام يظهر باسم حسابك. «انسخ النص» تلصقه حيث تراسلنا."
      : "لا يُرسل شيء آخر: لا اسمك ولا مسارات حاسوبك ولا نص السطر الحالي. «تابع» يفتح المتصفح على صفحة فيها اقتراحك، فتضغط «أرسل». لماذا المتصفح؟ لأن الاقتراحات تصل موقعنا من هناك، ولا خادم للبرنامج يستقبلها."}),
    el("p", {class: "small soft", text: SUGGEST_PUBLIC}),
    offline ? el("div", {class: "note w"}, el("p", {text: "يبدو أن الإنترنت مقطوع الآن. احفظه، وتجده في «اقتراحاتي» لترسله حين يعود."})) : null,
    el("p", {class: "small soft", text: "بقي لك اليوم " + c.left_today + " من 10 اقتراحات."})];
  const later = {text: "احفظه لأرسله لاحقاً", value: "later", cls: offline ? "primary" : "plain"};
  const buttons = free
    ? [{text: "رجوع وتعديل", value: "back"}, later, c.github_ok ? {text: "افتح بلاغاً على GitHub في المتصفح", value: "github"} : null,
       {text: "انسخ النص", value: "copy", cls: offline ? "plain" : "primary"}].filter(Boolean)
    : [{text: "رجوع وتعديل", value: "back"}, later, {text: "تابع إلى صفحة الإرسال في المتصفح", value: "go", cls: offline ? "plain" : "primary"}];
  const p = dialog("راجع اقتراحك قبل الإرسال", body.filter(Boolean), buttons, {focus: "primary"});
  $("dlg").classList.add("wide");
  topOfDialog();
  return p;
}

/* the whole flow; st: {mode: "line"|"free", line, base, cur, text, why, reason} (a report can hand its line over) */
async function suggestFlow(g, st) {
  st = Object.assign({mode: g.can_suggest ? "line" : "free", line: "", base: "", cur: "", text: "", why: "", reason: "", q: ""}, st || {});
  let c = null;
  if (st.text && (st.line || st.mode === "free")) {           // handed over with a text: check first, edit only when needed
    const r = await api("/api/suggest_check", {id: g.id, line: st.line, base: st.base, current: st.mode === "free" ? st.cur : "",
      text: st.text, why: st.why, reason: st.reason});
    if (!r.ok) { okOrToast(r); return; }
    if (!r.problems.length) c = r;
  }
  for (;;) {
    if (!c) c = await suggestEditDialog(g, st);
    if (!c) return;
    const v = await suggestPreview(g, c);
    if (v === "back") { c = null; continue; }
    if (!v) return;
    const r = await api("/api/suggest", {id: g.id, line: c.kind === "line" ? c.line : "", base: c.base || "", current: c.kind === "free" ? c.current : "",
      text: st.text, why: c.why, reason: c.reason || "", later: v === "later", via: v === "github" ? "github" : "copy"});
    if (!r.ok) { okOrToast(r); return; }
    const mine = {text: "اقتراحاتي", run: () => mySuggestions(g.id)};
    if (v === "later") toast("حفظنا اقتراحك. أرسله من «اقتراحاتي» حين يعود الإنترنت.", false, mine);
    else if (r.text) {
      try { await navigator.clipboard.writeText(r.text); toast("نسخنا نص اقتراحك. الصقه حيث تراسلنا.", false, mine); }
      catch (e) { toast("تعذّر النسخ تلقائياً. افتح «اقتراحاتي» وانسخه من هناك.", true, mine); }
    } else toast(c.kind === "line" ? "فتحنا صفحة الإرسال في المتصفح وفيها اقتراحك. راجعه ثم اضغط «أرسل البلاغ». شكراً لمساعدتك!"
      : "فتحنا صفحة البلاغ على GitHub وفيها اقتراحك. اضغط فيها «Submit». شكراً لمساعدتك!", false, mine);
    load({quiet: true});
    return;
  }
}

/* «اقتراحاتي»: what this PC sent and what became of it (from the installed translation; the site tells us nothing) */
const SG_FATE = {
  queued: ["w", "لم يُرسل بعد"], opened: ["r", "فُتحت صفحة الإرسال"], copied: ["r", "نُسخ لترسله بنفسك"],
  applied: ["k", "طُبّق في النسخة "], changed: ["r", "تغيّر السطر في النسخة "], unchanged: ["w", "لم يتغيّر في النسخة "],
  gone: ["w", "لم يعد السطر في النسخة "]};
async function mySuggestions(gid) {
  const r = await api("/api/suggestions", {id: gid || ""});
  if (!r.ok) { okOrToast(r); return; }
  const body = [el("p", {text: "ما اقترحته من هذا الحاسوب. بعد كل تحديث للتعريب نقارن السطر باقتراحك لنعرف ما جرى له."}),
    el("p", {class: "small soft", text: "لا نعرف هل ضغطت «أرسل» في المتصفح: «فُتحت صفحة الإرسال» يعني أننا فتحناها لك. القائمة على جهازك فقط. بقي لك اليوم "
      + r.left_today + " من " + r.day_cap + "."}),
    el("p", {class: "small", "data-note": "browser", text: "«أرسل الآن» و«افتح صفحة الإرسال مرة أخرى» يفتحان المتصفح، لأن الإرسال يتم من صفحتنا في الموقع ولا خادم للبرنامج يستقبله."})];
  if (!r.items.length) body.push(el("p", {class: "soft", text: gid ? "لم تقترح تصحيحاً لهذه اللعبة بعد." : "لم تقترح أي تصحيح بعد. افتح تعريباً مثبّتاً واختر «اقترح تصحيحاً»."}));
  else {
    const ul = el("ul", {class: "sg-mine", "aria-label": "اقتراحاتي"});
    for (const x of r.items) {
      const [k, t] = SG_FATE[x.fate] || SG_FATE.opened;
      const acts = el("div", {class: "acts"});
      const game = S && S.games.find((y) => y.id === x.id);
      if (game && (x.state === "queued" || x.fate === "opened")) {     // kept for later: «أرسل الآن» whatever its fate
        acts.append(el("button", {type: "button", class: x.state === "queued" ? "tonal" : "plain", "data-n": String(x.n),
          text: x.state === "queued" ? "أرسل الآن" : "افتح صفحة الإرسال مرة أخرى", onclick: async () => {
            const a = await api("/api/suggestion_send", {id: x.id, n: x.n});
            if (!a.ok) { okOrToast(a); return; }
            toast("فتحنا صفحة الإرسال في المتصفح. اضغط فيها «أرسل».");
            mySuggestions(gid);
          }}));
      }
      acts.append(el("button", {type: "button", class: "ghost", text: "احذفه من القائمة", "aria-label": "احذف اقتراحك لـ «" + x.name_ar + "» من القائمة",
        onclick: async () => { await api("/api/suggestion_forget", {n: x.n}); mySuggestions(gid); load({quiet: true}); }}));
      ul.append(el("li", {class: "sg-item"},
        el("div", {class: "sg-head"}, el("strong", {text: x.name_ar}),
          el("span", {class: "pill " + k, text: t + (x.version || "")})),
        el("p", {class: "sg-row"}, el("span", {class: "sg-lbl", text: x.kind === "line" ? "كان: " : "كما رأيته: "}), arLine(x.ar0)),
        el("p", {class: "sg-row"}, el("span", {class: "sg-lbl", text: "اقتراحك: "}), arLine(x.s)),
        el("p", {class: "small soft"}, el("bdi", {dir: "ltr", text: x.t}), document.createTextNode(" · نسخة التعريب "),
          el("bdi", {dir: "ltr", text: x.v || "؟"}), x.why_ar ? document.createTextNode(" · " + x.why_ar) : null),
        acts));
    }
    body.push(ul);
  }
  const p = dialog(gid && S && S.games.find((y) => y.id === gid) ? "اقتراحاتي: «" + S.games.find((y) => y.id === gid).name_ar + "»" : "اقتراحاتي",
    body, [{text: "إغلاق", value: true, cls: "primary"}]);
  $("dlg").classList.add("wide");
  return p;
}
$("mysuggest").addEventListener("click", () => mySuggestions(""));
