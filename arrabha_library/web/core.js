/* مكتبة عرّبها: the page, core: helpers, icons, the API (and the connection), toasts, the one dialog, the small menus and
   the program's habits (no browser right-click, F5 / Ctrl+R load the data again, no zoom). Script order in index.html:
   core.js, screens.js, cards.js, suggest.js, app.js (each uses the ones before it; app.js starts the page). Text only through
   textContent (catalog data is remote data), links only after a check, style only through the CSSOM (the CSP). */
"use strict";

const $ = (id) => document.getElementById(id);
const STEP_AR = {download: "تنزيل", verify: "تحقق", backup: "نسخة احتياطية", install: "تثبيت"};
const STEPS = ["download", "verify", "backup", "install"];
/* the program's own line icons (24 x 24, stroke): fixed strings only */
const ICON = {
  ok: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  warn: '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17.5v.01"/>',
  bad: '<circle cx="12" cy="12" r="9"/><path d="M15 9l-6 6M9 9l6 6"/>',
  idle: '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>',
  down: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
  bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5h4"/>',
  home: '<path d="M4 11l8-6.5 8 6.5"/><path d="M6 9.5V19h12V9.5"/><path d="M10 19v-5h4v5"/>',
  shelf: '<path d="M4 20h16"/><rect x="5" y="5" width="3.5" height="13" rx=".6"/><rect x="10" y="7" width="3.5" height="11" rx=".6"/><path d="M16 8.5l3.2-.9 2.6 9.8-3.2.9z"/>',
  up: '<circle cx="12" cy="12" r="9"/><path d="M12 16.5V8M8.5 11.5 12 8l3.5 3.5"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.2 2"/>',
  lang: '<circle cx="12" cy="12" r="9"/><path d="M3.5 12h17M12 3c2.6 2.6 3.8 5.6 3.8 9s-1.2 6.4-3.8 9c-2.6-2.6-3.8-5.6-3.8-9S9.4 5.6 12 3z"/>',
  spark: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 16v4M17 18h4"/>',
  ask: '<path d="M4 5h16v11H9l-5 4z"/><path d="M12 8v5M9.5 10.5h5"/>',
  alert: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.5v.01"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.2 0 0 1 5 0c0 1.8-2.5 2-2.5 3.8M12 16.8v.01"/>',
  file: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
  keys: '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M7 10h.01M11 10h.01M15 10h.01M8 14h8"/>',
  dots: '<path d="M6 12h.01M12 12h.01M18 12h.01" stroke-width="3"/>',
  flame: '<path d="M12 21c-3.9 0-6.5-2.6-6.5-6.2 0-3.3 2.6-5.1 3.6-8.3 1.9 1.3 2.6 3.2 2.6 4.6 1-.8 1.6-2 1.7-3.4 2.6 1.9 5.1 4.3 5.1 7.4 0 3.4-2.6 5.9-6.5 5.9z"/>',
  pen: '<path d="M4 20l1-4.5L15.5 5a2.1 2.1 0 0 1 3 3L8 18.5z"/><path d="M13.5 7l3 3M4 20h6"/>',
  heart: '<path d="M12 20s-7.5-4.6-7.5-10A4.2 4.2 0 0 1 12 7.4 4.2 4.2 0 0 1 19.5 10c0 5.4-7.5 10-7.5 10z"/>',
  power: '<path d="M12 3v8"/><path d="M6.6 6.8a7.5 7.5 0 1 0 10.8 0"/>',
  gear: '<circle cx="12" cy="12" r="3.2"/><path d="M12 2.8v2.6M12 18.6v2.6M2.8 12h2.6M18.6 12h2.6M5.5 5.5l1.8 1.8M16.7 16.7l1.8 1.8M5.5 18.5l1.8-1.8M16.7 7.3l1.8-1.8"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  sort: '<path d="M7 4v16M3.5 16.5 7 20l3.5-3.5"/><path d="M13 6h8M13 11h6M13 16h4"/>',
  rows: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  covers: '<rect x="3.5" y="4" width="7.5" height="7" rx="1"/><rect x="13" y="4" width="7.5" height="7" rx="1"/><rect x="3.5" y="13" width="7.5" height="7" rx="1"/><rect x="13" y="13" width="7.5" height="7" rx="1"/>',
  back: '<path d="M9 6l6 6-6 6"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14.3-4.6L4 8.5"/><path d="M4 4v4.5h4.5"/><path d="M4 13a8 8 0 0 0 14.3 4.6L20 15.5"/><path d="M20 20v-4.5h-4.5"/>',
  play: '<path d="M8 5.5v13l10.5-6.5z"/>',
  folder: '<path d="M3.5 6.5h6l2 2h9v10h-17z"/>',
  trash: '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.8v.01"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  wifi: '<path d="M2.5 9a14 14 0 0 1 19 0M5.5 12.5a9.5 9.5 0 0 1 13 0M8.6 16a5 5 0 0 1 6.8 0M12 19.5v.01"/>',
  compare: '<path d="M9 7l-5 5 5 5M15 7l5 5-5 5"/>',
  gamepad: '<path d="M7 7h10a4 4 0 0 1 4 4.2l-.6 4.6a2.3 2.3 0 0 1-4 1.1L14.6 15H9.4l-1.8 1.9a2.3 2.3 0 0 1-4-1.1L3 11.2A4 4 0 0 1 7 7z"/><path d="M8 10v3M6.5 11.5h3M15.5 11h.01M17.5 12.5h.01"/>',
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
  s.setAttribute("focusable", "false");
  s.innerHTML = ICON[name] || "";            // fixed strings above only
  return s;
}
function ico(name) { return el("span", {class: "ni", "aria-hidden": "true"}, icon(name)); }
function fillIcons(root) {
  for (const n of (root || document).querySelectorAll("[data-icon]:empty")) { n.setAttribute("aria-hidden", "true"); n.append(icon(n.dataset.icon)); }
}
fillIcons();
function mb(n) { return (n / 1048576).toFixed(n < 10485760 ? 1 : 0) + " ميغابايت"; }
function size(n) {                       // small files too: never «0.0 ميغابايت»
  if (n >= 1048576) return mb(n);
  return n >= 1024 ? Math.round(n / 1024) + " كيلوبايت" : "أقل من 1 كيلوبايت";
}
function safeHttps(u) {
  try { const x = new URL(u); return x.protocol === "https:" ? x.href : ""; } catch (e) { return ""; }
}

/* ---------------------------------------------------------------- the API and the connection to the program */
let connOk = true;
async function api(path, body) {
  const headers = {"X-Arrabha-Token": TOKEN};
  const opt = body === undefined ? {headers} : {method: "POST", headers: Object.assign(headers, {"Content-Type": "application/json"}), body: JSON.stringify(body)};
  let r;
  try { r = await fetch(path, opt); } catch (e) {
    connLost();
    return {ok: false, offline: true, message_ar: "انقطع الاتصال بالبرنامج. نعيد المحاولة وحدنا، أو أغلقه وافتحه من جديد."};
  }
  if (!connOk) connBack();
  try { return await r.json(); } catch (e) { return {ok: false, message_ar: "ردّ غير متوقع من البرنامج. حاول مرة أخرى."}; }
}
/* «انقطع الاتصال»: one calm strip over the work area; it retries by itself and goes away in silence */
let connTimer = null;
function connLost() {
  if (!connOk) return;
  connOk = false;
  const c = $("conn");
  c.replaceChildren(el("div", {class: "conn-in"}, icon("wifi"),
    el("span", {class: "conn-t", text: "انقطع الاتصال بالبرنامج. نعيد المحاولة وحدنا كل بضع ثوانٍ؛ لم يتغيّر شيء في ألعابك."}),
    el("button", {type: "button", id: "conn-retry", text: "أعد المحاولة الآن", onclick: () => connTry(true)})));
  c.hidden = false;
  const sb = $("sb-conn"); sb.className = "sb-conn lost"; sb.lastElementChild.textContent = "نعيد الاتصال…";
  clearInterval(connTimer);
  connTimer = setInterval(() => connTry(false), 4000);
}
async function connTry(byHand) {
  const b = $("conn-retry");
  if (b) b.disabled = true;
  try {
    const r = await fetch("/api/heartbeat", {method: "POST", headers: {"X-Arrabha-Token": TOKEN, "Content-Type": "application/json"}, body: "{}"});
    if (r.ok) { connBack(); return; }
  } catch (e) { /* still away */ }
  if (b) b.disabled = false;
  if (byHand) toast("ما زال البرنامج لا يردّ. نستمر في المحاولة؛ وإن طال الأمر فافتحه من قائمة ابدأ.", true);
}
function connBack() {
  if (connOk) return;
  connOk = true;
  clearInterval(connTimer);
  $("conn").hidden = true; $("conn").replaceChildren();
  const sb = $("sb-conn"); sb.className = "sb-conn ok"; sb.lastElementChild.textContent = "متصل";
  if (typeof load === "function") load({quiet: true});      // silent: the list catches up, nothing pops up
}

/* ---------------------------------------------------------------- toasts + dialog */
/* the ONE live region for results: #toasts (bottom centre, above the status bar) */
function toast(text, bad, action) {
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

/* focus keys survive re-renders: the game id + the action (data-act) */
function focusKey(n) {
  if (!n || !n.closest) return null;
  const c = n.closest("[data-id]");
  return {id: c ? c.dataset.id : null, act: n.dataset ? n.dataset.act || null : null, elId: n.id || null, panel: !!n.closest("#detail")};
}
function restoreFocus(k) {
  if (!k) return false;
  let n = null;
  if (k.elId) n = document.getElementById(k.elId);
  if (!n && k.id) {
    const scope = k.panel ? $("detail") : $("lbody");
    const cs = scope.querySelectorAll(`[data-id="${CSS.escape(k.id)}"]`);
    for (const c of cs) {
      n = (k.act && c.querySelector(`[data-act="${CSS.escape(k.act)}"]:not([disabled])`)) || c.querySelector('[data-act="open"]')
        || c.querySelector("button:not([disabled])");
      if (n) break;
    }
  }
  if (n && n.isConnected && !n.closest("[hidden]")) { n.focus(); return true; }
  return false;
}

let lastFocus = null;
let dlgResolve = null;      // the promise of the dialog on screen: answered null when another dialog replaces it
function dialog(title, body, buttons, opts = {}) {
  const d = $("dlg");
  closeMenus();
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
      a.append(el("button", {type: "button", class: x.cls || "plain", text: x.text, onclick: () => { answer(x.value); d.close(); }}));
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

/* ---------------------------------------------------------------- the small menus (one pattern for all of them)
   A button with aria-haspopup="menu" opens its role="menu" box; arrows move, Home / End, Esc closes and gives the focus
   back, Tab closes. The right-click menu (#ctx) uses the same keys. */
let menuOpener = null;
function closeMenus(except) {
  for (const m of document.querySelectorAll(".menu:not([hidden])")) {
    if (m === except) continue;
    m.hidden = true;
    const b = document.querySelector(`[aria-controls="${CSS.escape(m.id)}"]`);
    if (b) b.setAttribute("aria-expanded", "false");
  }
}
function menuItems(m) { return [...m.querySelectorAll('[role^="menuitem"]:not([hidden])')]; }
function openMenu(btn, m, focusLast) {
  closeMenus(m);
  m.hidden = false;
  m.style.removeProperty("max-height");                    // never past the window: a long menu scrolls inside
  const r = m.getBoundingClientRect(), up = !!m.closest(".menuwrap.up");
  const room = Math.floor(up ? r.bottom - 8 : innerHeight - r.top - 36);
  if (r.height > room) m.style.setProperty("max-height", Math.max(160, room) + "px");
  btn.setAttribute("aria-expanded", "true");
  menuOpener = btn;
  const items = menuItems(m);
  (focusLast ? items[items.length - 1] : (m.querySelector('[aria-checked="true"]') || items[0]))?.focus();
}
function wireMenu(btn, m) {
  btn.addEventListener("click", (e) => {
    e.stopPropagation();
    if (m.hidden) openMenu(btn, m); else closeMenus();
  });
  btn.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); openMenu(btn, m, e.key === "ArrowUp"); }
  });
}
document.addEventListener("keydown", (e) => {
  const m = e.target.closest && e.target.closest(".menu");
  if (!m) return;
  const items = menuItems(m), i = items.indexOf(document.activeElement);
  const back = () => { const o = m.id === "ctx" ? ctxReturn : document.querySelector(`[aria-controls="${CSS.escape(m.id)}"]`); closeMenus(); m.hidden = true; o?.focus(); };
  if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); back(); }
  else if (e.key === "ArrowDown") { e.preventDefault(); items[(i + 1) % items.length]?.focus(); }
  else if (e.key === "ArrowUp") { e.preventDefault(); items[(i - 1 + items.length) % items.length]?.focus(); }
  else if (e.key === "Home") { e.preventDefault(); items[0]?.focus(); }
  else if (e.key === "End") { e.preventDefault(); items[items.length - 1]?.focus(); }
  else if (e.key === "Tab") { closeMenus(); m.hidden = true; }
});
document.addEventListener("click", (e) => {
  if (!e.target.closest(".menu")) { closeMenus(); $("ctx").hidden = true; }
});
/* a menu item: closes the menu first, then runs (a dialog it opens gives the focus back to the opener) */
function menuButton(it, role) {
  if (it.disabled) {
    return el("button", {type: "button", role: role || "menuitem", "aria-disabled": "true", class: "off",
      onclick: () => { closeMenus(); $("ctx").hidden = true; toast(it.text + ": " + it.disabled + ".", true); }},
      el("span", {text: it.text}), el("small", {text: it.disabled}));
  }
  return el("button", {type: "button", role: role || "menuitem", class: it.danger ? "danger-item" : null, "data-act": it.act || null,
    "aria-keyshortcuts": it.keys || null,
    onclick: () => { const o = menuOpener; closeMenus(); $("ctx").hidden = true; if (o && o.isConnected) o.focus(); it.run(); }},
    it.icon ? ico(it.icon) : null, el("span", {text: it.text}), it.kbd ? el("span", {class: "mk", text: it.kbd}) : null);
}

/* ---------------------------------------------------------------- a program, not a web page (owner 2026-12-11)
   * the browser's right-click menu («رجوع»، «إعادة تحميل»، «فحص») never opens on the program's surface; it still
     opens inside a text box and on text the user selected (copying a path or an error keeps working). A game in the
     list has the program's own menu instead (cards.js);
   * F5 / Ctrl+R / Ctrl+Shift+R / Ctrl+F5 load the program's data again (the catalog included) instead of the page;
   * Ctrl + plus / minus / 0 and Ctrl + wheel do nothing (the size of the text is a setting).
   Keys match e.code, not e.key: the Arabic keyboard layout changes e.key. */
function editable(t) {
  if (!t || t.nodeType !== 1) return false;
  if (t.isContentEditable || t.nodeName === "TEXTAREA") return true;
  return t.nodeName === "INPUT" && /^(text|search|url|email|tel|number|password)$/i.test(t.getAttribute("type") || "text");
}
function onSelectedText(e) {
  const s = getSelection();
  if (!s || s.isCollapsed || !String(s).trim()) return false;
  for (let i = 0; i < s.rangeCount; i++) if (s.getRangeAt(i).intersectsNode(e.target)) return true;
  return false;
}
document.addEventListener("contextmenu", (e) => {
  if (editable(e.target) || onSelectedText(e)) return;
  e.preventDefault();
});
const ZOOM_CODES = new Set(["Equal", "Minus", "Digit0", "NumpadAdd", "NumpadSubtract", "Numpad0"]);
document.addEventListener("keydown", (e) => {
  const ctrl = e.ctrlKey || e.metaKey;
  if (e.code === "F5" || e.key === "F5" || (ctrl && !e.altKey && e.code === "KeyR")) {
    e.preventDefault();
    if (!e.repeat && !$("dlg").open && typeof refreshCatalog === "function") refreshCatalog();
    return;
  }
  if (ctrl && !e.altKey && ZOOM_CODES.has(e.code)) e.preventDefault();
}, true);
const noZoom = (e) => { if (e.ctrlKey || e.metaKey) e.preventDefault(); };
document.addEventListener("wheel", noZoom, {passive: false, capture: true});
addEventListener("wheel", noZoom, {passive: false});
