/* مكتبة عرّبها: the page, core: helpers, the API, toasts and the one dialog. Script order in index.html: core.js, screens.js, cards.js, app.js (each uses the ones before it; app.js starts the page). Text only through textContent (catalog data is remote data), links only after a check. */
"use strict";

const $ = (id) => document.getElementById(id);
const STEP_AR = {download: "تنزيل", verify: "تحقق", backup: "نسخة احتياطية", install: "تثبيت"};
const STEPS = ["download", "verify", "backup", "install"];
const ICON = {
  ok: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  warn: '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17.5v.01"/>',
  bad: '<circle cx="12" cy="12" r="9"/><path d="M15 9l-6 6M9 9l6 6"/>',
  idle: '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>',
  down: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
  bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5h4"/>',
};
/* the session token: given once in the window URL's fragment, kept for this tab only, sent on every /api/* call */
const TOKEN = (() => {
  const h = new URLSearchParams(location.hash.slice(1));
  const t = h.get("t");
  if (t) sessionStorage.setItem("arrabha-token", t);
  return t || sessionStorage.getItem("arrabha-token") || "";
})();
const DEEP = new URLSearchParams(location.hash.slice(1));     // screenshots / deep links: #t=..&confirm-remove=<id>
if (location.hash) history.replaceState(null, "", location.pathname);
addEventListener("hashchange", () => {          // the same tab given a new run's URL: take its token, start over
  const t = new URLSearchParams(location.hash.slice(1)).get("t");
  if (t) { sessionStorage.setItem("arrabha-token", t); location.replace(location.pathname); }
});
let S = null;               // the last /api/state
let guideShown = false;
let guideDone = null;                    // the first-run guide (a deep-linked game waits for it)
let busyId = null;          // the game whose job runs ("" for an all-games job)
let qTimer = null;

function el(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids) if (c) n.append(c);
  return n;
}
function icon(name) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", "ic"); s.setAttribute("aria-hidden", "true");
  s.innerHTML = ICON[name];            // fixed strings above only
  return s;
}
function mb(n) { return (n / 1048576).toFixed(n < 10485760 ? 1 : 0) + " ميغابايت"; }
function size(n) {                       // small files too: never «0.0 ميغابايت»
  if (n >= 1048576) return mb(n);
  return n >= 1024 ? Math.round(n / 1024) + " كيلوبايت" : "أقل من 1 كيلوبايت";
}
function safeHttps(u) {
  try { const x = new URL(u); return x.protocol === "https:" ? x.href : ""; } catch (e) { return ""; }
}

async function api(path, body) {
  const headers = {"X-Arrabha-Token": TOKEN};
  const opt = body === undefined ? {headers} : {method: "POST", headers: Object.assign(headers, {"Content-Type": "application/json"}), body: JSON.stringify(body)};
  let r;
  try { r = await fetch(path, opt); } catch (e) {
    return {ok: false, message_ar: "البرنامج لا يستجيب. أغلقه ثم افتحه من جديد."};
  }
  try { return await r.json(); } catch (e) { return {ok: false, message_ar: "ردّ غير متوقع من البرنامج. حاول مرة أخرى."}; }
}

/* ---------------------------------------------------------------- toasts + dialog */
/* the ONE live region for results: #toasts (top centre, never over the card buttons) */
function toast(text, bad, action) {
  placeToasts();
  const t = el("div", {class: "toast" + (bad ? " bad" : "")}, el("p", {text}));
  if (action) t.append(el("button", {type: "button", class: "toast-act", text: action.text, onclick: () => { t.remove(); action.run(); }}));
  t.append(el("button", {type: "button", class: "toast-x", "aria-label": "أغلق التنبيه", text: "×", onclick: () => t.remove()}));
  $("toasts").append(t);
  let left = action ? 10000 : 8000, timer = null;
  const arm = () => { timer = setTimeout(() => t.remove(), left); };
  t.addEventListener("mouseenter", () => clearTimeout(timer));
  t.addEventListener("focusin", () => clearTimeout(timer));
  t.addEventListener("mouseleave", arm);
  arm();
}
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("dlg").open && $("toasts").lastElementChild) $("toasts").lastElementChild.remove();
});

/* focus keys survive re-renders: the card id + the action (data-act) */
function focusKey(n) {
  if (!n || !n.closest) return null;
  const c = n.closest("[data-id]");
  return {id: c ? c.dataset.id : null, act: n.dataset ? n.dataset.act || null : null, elId: n.id || null};
}
function restoreFocus(k) {
  if (!k) return false;
  let n = null;
  if (k.id) {
    const cs = document.querySelectorAll(`.card[data-id="${CSS.escape(k.id)}"]`);
    for (const c of cs) { n = (k.act && c.querySelector(`[data-act="${CSS.escape(k.act)}"]:not([disabled])`)) || c.querySelector('[data-act="more"]') || c.querySelector("button:not([disabled])"); if (n) break; }
  } else if (k.elId) n = document.getElementById(k.elId);
  if (n && n.isConnected) { n.focus(); return true; }
  return false;
}

let lastFocus = null;
let dlgResolve = null;      // the promise of the dialog on screen: answered null when another dialog replaces it
function dialog(title, body, buttons, opts = {}) {
  const d = $("dlg");
  if (dlgResolve) { const r = dlgResolve; dlgResolve = null; r(null); }
  if (d.open) d.close();
  else lastFocus = focusKey(document.activeElement);
  d.classList.remove("wide");
  $("dlg-title").textContent = title;
  const b = $("dlg-body"); b.replaceChildren(...[].concat(body));
  const a = $("dlg-actions"); a.replaceChildren();
  return new Promise((resolve) => {
    let done = false;
    const answer = (v) => { if (done) return; done = true; if (dlgResolve === answer) dlgResolve = null; resolve(v); };
    dlgResolve = answer;
    for (const x of buttons) {
      a.append(el("button", {type: "button", class: x.cls || "ghost", text: x.text, onclick: () => { answer(x.value); d.close(); }}));
    }
    /* The "close" event is queued: when one dialog leads straight to the next (the guide, a confirm then a
       result), the old dialog's event arrives while the new one is already open. It must not empty or answer
       the new dialog (that left an open window with no text and no buttons, and the page frozen under it). */
    d.onclose = () => {
      if (d.open) return;
      answer(null); b.replaceChildren(); a.replaceChildren(); d.classList.remove("wide"); restoreFocus(lastFocus);
    };
    d.showModal();                 // modal: the rest of the page is inert while it is open
    b.scrollTop = 0; d.scrollTop = 0;
    const want = opts.focus === "primary" ? a.querySelector(".primary")
      : opts.focus === "first" ? b.querySelector("input, select, textarea, button, [tabindex]") : null;
    (want || a.querySelector("button"))?.focus();
  });
}
$("dlg-x").addEventListener("click", () => $("dlg").close());   // every window can be closed, always
function confirmDanger(title, lines, yes) {
  return dialog(title, lines.map((t) => el("p", {text: t})),
    [{text: "إلغاء", value: false}, {text: yes, value: true, cls: "danger primary"}]);
}

