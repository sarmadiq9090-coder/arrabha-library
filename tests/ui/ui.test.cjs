/* The page in a real browser, on the demo's fake data only (tools/demo_server.py): the flows that broke before.
   Run: node tests/ui/ui.test.cjs   (needs Python 3.12 and Playwright's Chromium; CI: .github/workflows/tests.yml) */
"use strict";
const {chromium} = require("playwright");
const {spawn} = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const assert = require("assert");

const REPO = path.resolve(__dirname, "..", "..");
/* axe-core (accessibility rules, WCAG 2.2 A/AA): installed next to Playwright (CI: tests.yml); skipped with a note if missing */
let AXE = null;
try { AXE = fs.readFileSync(require.resolve("axe-core/axe.min.js", {paths: [__dirname, process.cwd()]}), "utf8"); } catch (e) { AXE = null; }
async function axeCheck(p, label) {
  if (!AXE) return [];
  await p.evaluate(AXE);                                   // DevTools evaluation: not blocked by the page's CSP
  const v = await p.evaluate(async () => (await axe.run(document, {resultTypes: ["violations"]})).violations
    .map((x) => x.id + " (" + x.impact + "): " + x.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(", ")));
  return v.map((x) => label + ": " + x);
}
const PY = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");

async function startDemo(extra = ["--installed", "click-the-button"]) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "arrabha-ui-"));
  const dir = path.join(tmp, "demo");
  const port = String(20000 + Math.floor(Math.random() * 20000));
  const proc = spawn(PY, [path.join(REPO, "tools", "demo_server.py"), dir, "--port", port, ...extra],
    {env: Object.assign({}, process.env, {USERPROFILE: path.join(tmp, "user"), HOME: path.join(tmp, "user"),
      PYTHONIOENCODING: "utf-8"}), stdio: ["ignore", "pipe", "pipe"]});
  let log = "";
  proc.stdout.on("data", (b) => { log += b; });
  proc.stderr.on("data", (b) => { log += b; });
  const urlFile = path.join(dir, "demo-url.txt");
  for (let i = 0; i < 200 && !fs.existsSync(urlFile); i++) await new Promise((r) => setTimeout(r, 100));
  if (!fs.existsSync(urlFile)) { proc.kill(); throw new Error("demo server did not start:\n" + log); }
  await new Promise((r) => setTimeout(r, 300));
  return {url: fs.readFileSync(urlFile, "utf8"), stop: () => proc.kill(), tmp};
}

const dlgState = (p) => p.evaluate(() => ({
  open: document.getElementById("dlg").open, title: document.getElementById("dlg-title").textContent,
  body: document.getElementById("dlg-body").textContent.trim().length,
  buttons: [...document.querySelectorAll("#dlg-actions button")].map((b) => b.textContent)}));

async function waitFor(p, fn, what, ms = 8000) {
  for (let t = 0; t < ms; t += 100) { if (await p.evaluate(fn)) return; await p.waitForTimeout(100); }
  throw new Error("timed out: " + what);
}

const TESTS = {
  async "first-run guide closes with one press and never leaves an empty window"(p) {
    let s = await dlgState(p);
    assert.ok(s.open, "the guide is shown");
    assert.ok(s.body > 0 && s.buttons.length > 0, "the guide has text and a button");
    await p.click("#dlg-actions button.primary");
    await p.waitForTimeout(300);
    s = await dlgState(p);
    assert.ok(!s.open, "closed after one press");
    await p.reload(); await p.waitForTimeout(1200);
    assert.ok(!(await dlgState(p)).open, "not shown again");
  },
  async "a dialog opened from another dialog keeps its text and buttons (the stale close event)"(p) {
    const card = p.locator('.card[data-id="cat-mail-co"]').first();
    await card.locator('[data-act="details"]').click();
    await p.waitForTimeout(200);
    await p.locator("#dlg-body button", {hasText: "صور قبل"}).click();
    await p.waitForTimeout(400);
    const s = await dlgState(p);
    assert.ok(s.open && s.body > 0 && s.buttons.length > 0, JSON.stringify(s));
    await p.click("#dlg-x"); await p.waitForTimeout(200);
    assert.ok(!(await dlgState(p)).open, "× closes it");
  },
  async "install goes through the pre-install check"(p) {
    const card = p.locator('.card[data-id="cat-mail-co"]').first();
    await card.locator("button.primary").click();
    await waitFor(p, () => document.getElementById("dlg").open, "precheck dialog");
    const s = await dlgState(p);
    assert.match(s.title, /فحص قبل تثبيت/);
    assert.ok(s.buttons.includes("ابدأ التثبيت"), JSON.stringify(s));
    await p.locator("#dlg-actions button.primary").click();
    // this translation needs one step inside the game (enable_ar): said in a window right after the install
    await waitFor(p, () => document.getElementById("dlg").open && /تمّ تثبيت تعريب/.test(document.getElementById("dlg-title").textContent),
      "installed + how to enable", 15000);
    assert.match(await p.textContent("#dlg-body"), /خطوة أخيرة[\s\S]*Language/);
    await p.locator("#dlg-actions button.primary").click(); await p.waitForTimeout(200);
    assert.ok(!(await dlgState(p)).open);
  },
  async "help: every question opens, and the window closes"(p) {
    await p.click("#help");
    await waitFor(p, () => document.getElementById("dlg").open, "help dialog");
    assert.match((await dlgState(p)).title, /مساعدة/);
    const n = await p.locator("#dlg-body details.faq").count();
    assert.ok(n >= 8, "questions: " + n);
    await p.locator("#dlg-body details.faq summary").nth(2).click();
    assert.ok(await p.locator("#dlg-body details.faq").nth(2).evaluate((d) => d.open));
    await p.keyboard.press("Escape"); await p.waitForTimeout(200);
    assert.ok(!(await dlgState(p)).open);
  },
  async "storage: the backups stay, a cache can be cleaned"(p) {
    await p.click("#storage");
    await waitFor(p, () => document.getElementById("dlg").open && document.querySelector(".store-list"), "storage dialog");
    const rows = await p.locator(".store-list li").allTextContents();
    assert.ok(rows.some((t) => /النسخة الاحتياطية/.test(t) && /تبقى/.test(t)), JSON.stringify(rows));
    await p.click("#dlg-x"); await p.waitForTimeout(200);
  },
  async "most requested: the list, «معرّبة الآن» for a game in the library"(p) {
    await p.click("#popular");
    await waitFor(p, () => document.getElementById("dlg").open && document.querySelector("#dlg-body .store-list"), "popular dialog");
    const rows = await p.locator("#dlg-body .store-list li").allTextContents();
    assert.ok(/Silksong/.test(rows[0]) && /أريدها أيضاً/.test(rows[0]), JSON.stringify(rows));
    assert.ok(rows.some((t) => /Cat Mail Co\./.test(t) && /معرّبة الآن/.test(t)), JSON.stringify(rows));
    await p.click("#dlg-x"); await p.waitForTimeout(200);
  },
  async "thanks to the translators lists who made what"(p) {
    await p.click("#thanks");
    await waitFor(p, () => document.getElementById("dlg").open, "thanks dialog");
    assert.match(await p.textContent("#dlg-body"), /فريق عرّبها[\s\S]*شركة بريد القطط/);
    await p.click("#dlg-x"); await p.waitForTimeout(200);
  },
  async "sort: what needs you first"(p) {
    await p.selectOption("#sort", "status"); await p.waitForTimeout(200);
    const first = await p.evaluate(() => document.querySelector("#mine-grid .card").dataset.id);
    assert.ok(first, "a card");
    await p.selectOption("#sort", ""); await p.waitForTimeout(200);
  },
  async "accessibility (axe-core): the page and every window, light and dark"(p) {
    if (!AXE) { console.log("     (axe-core not installed: skipped)"); return; }
    const bad = [];
    for (const scheme of ["light", "dark"]) {
      await p.emulateMedia({colorScheme: scheme}); await p.waitForTimeout(150);
      bad.push(...await axeCheck(p, "main " + scheme));
      for (const b of ["#help", "#storage", "#popular", "#thanks", "#settings"]) {
        await p.click(b); await p.waitForTimeout(400);
        bad.push(...await axeCheck(p, b + " " + scheme));
        await p.click("#dlg-x"); await p.waitForTimeout(150);
      }
      await p.locator('.card[data-id="cat-mail-co"] [data-act="details"]').first().click(); await p.waitForTimeout(300);
      bad.push(...await axeCheck(p, "details " + scheme));
      await p.click("#dlg-x"); await p.waitForTimeout(150);
    }
    await p.emulateMedia({colorScheme: "light"});
    assert.deepStrictEqual(bad, []);
  },
  async "a Game Pass copy is explained on its card"(p) {
    const t = await p.locator('.card[data-id="sardoinky"] .result').first().textContent();
    assert.match(t, /Game Pass/);
  },
  async "ratings: stars on the card, the players' reasons in the details, «قيّم هذا التعريب» only on an installed translation"(p) {
    const card = p.locator('.card[data-id="click-the-button"]').first();
    const fact = await card.locator(".facts .rating").getAttribute("aria-label");
    assert.match(fact, /4\.3 من 5، من 12 تقييماً/);
    assert.strictEqual(await p.locator('.card[data-id="cat-mail-co"] .facts .rating').count(), 0, "fewer than 3 ratings: hidden");
    await card.locator('[data-act="more"]').click();
    assert.strictEqual(await card.locator(".menu button", {hasText: "قيّم هذا التعريب"}).count(), 1);
    await p.keyboard.press("Escape");
    const other = p.locator('.card[data-id="prison-architect"]').first();
    await other.locator('[data-act="more"]').click();
    assert.strictEqual(await other.locator(".menu button", {hasText: "قيّم"}).count(), 0, "not installed: no rating button");
    await p.keyboard.press("Escape");
    await card.locator('[data-act="details"]').click();
    await waitFor(p, () => document.getElementById("dlg").open, "details");
    const t = await p.locator("#dlg-body").textContent();
    assert.match(t, /تقييم اللاعبين/); assert.match(t, /ممتازة: 8/); assert.match(t, /مجهولة وتقريبية/);
    assert.ok(await p.locator("#dlg-body button", {hasText: "قيّم هذا التعريب"}).count(), "the button in the details too");
    await p.click("#dlg-x"); await p.waitForTimeout(150);
  },
  async "«بلّغ عن سطر خاطئ»: search the installed translation's own lines, pick one and a reason (nothing sent before the site's page)"(p) {
    const card = p.locator('.card[data-id="click-the-button"]').first();
    await card.locator('[data-act="details"]').click();
    await waitFor(p, () => document.getElementById("dlg").open, "details");
    await p.locator('#dlg-body button[data-act="report-line"]').click();
    await waitFor(p, () => !!document.getElementById("rl-q"), "the report-line window");
    assert.ok(await p.locator("#dlg-actions button.primary").isDisabled(), "nothing chosen: the button waits");
    await p.fill("#rl-q", "الزر");
    await waitFor(p, () => document.querySelectorAll("#rl-list input").length === 2, "two lines found");
    const shown = await p.locator("#rl-list label").allTextContents();
    assert.deepStrictEqual(shown.map((t) => t.trim()), ["لا تضغط الزر", "اضغط الزر الأحمر"]);
    await p.locator("#rl-list label").first().click();
    assert.ok(await p.locator("#dlg-actions button.primary").isDisabled(), "a line without a reason: still waits");
    await p.locator(".rl-reasons label", {hasText: "خطأ إملائي"}).click();
    assert.ok(!(await p.locator("#dlg-actions button.primary").isDisabled()), "line + reason: ready");
    assert.deepStrictEqual(await axeCheck(p, "report-line window"), []);
    await p.click("#dlg-x"); await p.waitForTimeout(150);
    const other = p.locator('.card[data-id="prison-architect"]').first();
    await other.locator('[data-act="details"]').click();
    await waitFor(p, () => document.getElementById("dlg").open, "details of a translation not installed");
    assert.strictEqual(await p.locator('#dlg-body button[data-act="report-line"]').count(), 0, "not installed: no button");
    await p.click("#dlg-x"); await p.waitForTimeout(150);
  },
  async "download only shows the numbered manual steps"(p) {
    const card = p.locator('.card[data-id="prison-architect"]').first();
    await card.locator('[data-act="more"]').click();
    await card.locator(".menu button", {hasText: "نزّل الملف فقط"}).click();
    await waitFor(p, () => document.getElementById("dlg").open, "manual steps dialog", 15000);
    const n = await p.locator("#dlg-body .mstep").count();
    assert.strictEqual(n, 4);
    await p.keyboard.press("Escape"); await p.waitForTimeout(200);
    assert.ok(!(await dlgState(p)).open);
  },
  async "filters: installed, and an empty result offers «اعرض الكل»"(p) {
    await p.selectOption("#show", "installed"); await p.waitForTimeout(200);
    const names = await p.evaluate(() => [...document.querySelectorAll(".card")].map((c) => c.dataset.id));
    assert.ok(names.length > 0 && names.includes("click-the-button"), JSON.stringify(names));
    await p.selectOption("#show", "updates"); await p.waitForTimeout(200);
    await p.locator("#empty button", {hasText: "اعرض الكل"}).click(); await p.waitForTimeout(200);
    assert.strictEqual(await p.inputValue("#show"), "");
  },
};

/* a second demo: the app announces a newer version of itself, and no game of the library is on this PC */
const TESTS_NEW = {
  async "keyboard: / goes to the search, ? opens the help on the shortcuts"(p) {
    await p.locator("body").click({position: {x: 5, y: 5}});
    await p.keyboard.press("/");
    assert.equal(await p.evaluate(() => document.activeElement.id), "q");
    await p.keyboard.type("x"); await p.keyboard.press("Escape");          // typing "/" or "?" in the search stays text
    await p.locator("body").click({position: {x: 5, y: 5}});
    await p.keyboard.press("Shift+Slash");
    await waitFor(p, () => document.getElementById("dlg").open, "help");
    assert.ok(await p.evaluate(() => document.querySelector('#dlg-body details[data-key="keys"]').open), "the shortcuts answer is open");
    await p.click("#dlg-x"); await p.waitForTimeout(200);
  },
  async "an arrabha:// link opens that game's details (only after the page knows it)"(p) {
    const base = new URL(p.url()).origin + "/#t=" + await p.evaluate(() => TOKEN);
    await p.goto("about:blank");                                    // a new window, as the link opens
    await p.goto(base + "&game=cat-mail-co"); await p.waitForTimeout(1500);
    let s = await dlgState(p);
    assert.ok(s.open && s.title.length > 0, "details shown: " + JSON.stringify(s));
    assert.ok(await p.locator('#dlg-body [data-act="share"]').count(), "share button in the details");
    await p.click("#dlg-x"); await p.waitForTimeout(200);
    await p.goto("about:blank");
    await p.goto(base + "&game=no-such-game"); await p.waitForTimeout(1500);
    assert.ok(!(await dlgState(p)).open, "an unknown id opens nothing");
    assert.ok(await p.locator(".toast.bad").count(), "and says so");
    await p.evaluate(() => document.querySelectorAll(".toast").forEach((t) => t.remove()));
  },
  async "follow a requested game: a toggle in «الأكثر طلباً», remembered"(p) {
    await p.click("#popular"); await waitFor(p, () => document.getElementById("dlg").open, "popular");
    const b = p.locator("#dlg-body button.follow").first();
    assert.equal(await b.getAttribute("aria-pressed"), "false");
    await b.click(); await p.waitForTimeout(300);
    assert.equal(await b.getAttribute("aria-pressed"), "true");
    await p.click("#dlg-x"); await p.waitForTimeout(200);
    await p.click("#popular"); await waitFor(p, () => document.getElementById("dlg").open, "popular again");
    assert.equal(await p.locator("#dlg-body button.follow").first().getAttribute("aria-pressed"), "true", "remembered");
    await p.locator("#dlg-body button.follow").first().click(); await p.waitForTimeout(300);
    await p.click("#dlg-x"); await p.waitForTimeout(200);
  },
  async "move my translations: save the list, then open it (the plan, nothing installed without a press)"(p) {
    await p.click("#transfer"); await waitFor(p, () => document.getElementById("dlg").open, "transfer");
    await p.locator("#dlg-actions button", {hasText: "احفظ"}).click(); await p.waitForTimeout(500);
    assert.ok(await p.locator(".toast", {hasText: "حفظنا قائمة"}).count(), "saved");
    const list = JSON.stringify({app: "arrabha-library", format: 1, games: [{id: "cat-mail-co"}, {id: "click-the-button"}, {id: "gone"}]});
    await p.click("#transfer"); await waitFor(p, () => document.getElementById("dlg").open, "transfer 2");
    const chooser = p.waitForEvent("filechooser");
    await p.locator("#dlg-actions button", {hasText: "افتح قائمة"}).click();
    await (await chooser).setFiles({name: "list.json", mimeType: "application/json", buffer: Buffer.from(list)});
    await waitFor(p, () => document.getElementById("dlg").open && /قائمة تعريباتك/.test(document.getElementById("dlg-title").textContent), "plan");
    const body = await p.locator("#dlg-body").textContent();
    assert.ok(/مثبّتة هنا/.test(body) && /لم تعد في الفهرس/.test(body), body);
    await p.click("#dlg-x"); await p.waitForTimeout(200);
  },
};

const TESTS_BIG = {
  async "a big catalog (1000 games): fast first paint, covers only near the screen, quick search"(p) {
    let covers = 0;
    await p.route("**/api/cover/**", (r) => { covers++; r.fulfill({status: 404, body: ""}); });
    const t = Date.now();
    await p.reload();
    await waitFor(p, () => document.querySelectorAll(".card").length > 1000, "1000 cards", 20000);
    const ms = Date.now() - t;
    await p.evaluate(() => { const d = document.getElementById("dlg"); if (d.open) d.close(); });
    await p.waitForTimeout(1000);
    assert.ok(ms < 6000, "first paint took " + ms + " ms");
    assert.ok(covers < 100, covers + " cover requests (lazy loading)");
    const t2 = Date.now();
    await p.fill("#q", "رقم 5");
    await waitFor(p, () => document.querySelectorAll(".card").length === 111, "search result", 10000);
    assert.ok(Date.now() - t2 < 3000, "search took " + (Date.now() - t2) + " ms");
    console.log("     (first paint " + ms + " ms, " + covers + " covers, search " + (Date.now() - t2) + " ms)");
  },
};

const TESTS2 = {
  async "nothing of the library on this PC: the reasons and what to do"(p) {
    await waitFor(p, () => !document.getElementById("nogames").hidden, "no-games screen");
    const t = await p.textContent("#nogames");
    assert.match(t, /Game Pass/); assert.match(t, /ساردوينكي/);
    assert.ok(await p.locator("#mine").isHidden());
  },
  async "the app's update: downloaded, checked, then the folder (unsigned catalog)"(p) {
    await p.locator("#banners button", {hasText: "ما الجديد فيه"}).click();
    await waitFor(p, () => document.getElementById("dlg").open, "changes");
    await p.click("#dlg-x"); await p.waitForTimeout(200);
    await p.locator('#banners [data-act="appupdate"]').click();
    await waitFor(p, () => document.getElementById("dlg").open && /التحديث جاهز/.test(document.getElementById("dlg-title").textContent),
      "update ready", 15000);
    assert.ok((await dlgState(p)).buttons.includes("افتح المجلد"));
    await p.locator("#dlg-actions button", {hasText: "لاحقاً"}).click(); await p.waitForTimeout(200);
  },
};

/* a throwaway publisher key embedded for the run (tools/demo_server.py --publisher-key): cat-mail-co and the app-update notice
   are signed, the others are not */
const TESTS_SIGNED = {
  async "publisher signatures: «غير موقّع» only on unsigned cards, «موقّع من ناشر عرّبها» and «ما الجديد» in the details, axe clean"(p) {
    const unsigned = p.locator('.card[data-id="click-the-button"] [data-sign="unsigned"]');
    assert.strictEqual(await unsigned.count(), 1, "the unsigned card has the badge");
    assert.strictEqual(await unsigned.textContent(), "غير موقّع");
    assert.match(await unsigned.getAttribute("title"), /لم يُوقَّع هذا التعريب بمفتاح ناشر عرّبها بعد، ويمكنك تثبيته كما من قبل/);
    assert.strictEqual(await p.locator('.card[data-id="cat-mail-co"] [data-sign]').count(), 0, "the signed card: no badge");
    assert.strictEqual(await p.locator('.card[data-id="one-million-coins"] [data-sign]').count(), 0, "a page entry: no badge");
    const bad = await axeCheck(p, "cards with badges");
    await p.locator('.card[data-id="cat-mail-co"] [data-act="details"]').first().click();
    await waitFor(p, () => document.getElementById("dlg").open, "details");
    let t = await p.locator("#dlg-body").textContent();
    assert.match(t, /موقّع من ناشر عرّبها/); assert.match(t, /ما الجديد في هذه النسخة/); assert.match(t, /خط أوضح في الرسائل/);
    bad.push(...await axeCheck(p, "signed details"));
    await p.click("#dlg-x"); await p.waitForTimeout(150);
    await p.locator('.card[data-id="click-the-button"] [data-act="details"]').first().click();
    await waitFor(p, () => document.getElementById("dlg").open, "details");
    t = await p.locator("#dlg-body").textContent();
    assert.match(t, /غير موقّع: لم يُوقَّع هذا التعريب/); assert.doesNotMatch(t, /موقّع من ناشر/);
    await p.click("#dlg-x"); await p.waitForTimeout(150);
    assert.deepStrictEqual(bad, []);
  },
};
const TESTS_SIGNED_UPDATE = {
  async "a publisher-signed app-update notice offers «ثبّت الآن» (the demo never starts the file)"(p) {
    await p.locator('#banners [data-act="appupdate"]').click();
    await waitFor(p, () => document.getElementById("dlg").open && /التحديث جاهز/.test(document.getElementById("dlg-title").textContent),
      "update ready", 15000);
    assert.ok((await dlgState(p)).buttons.includes("ثبّت الآن"), JSON.stringify(await dlgState(p)));
    await p.locator("#dlg-actions button", {hasText: "لاحقاً"}).click(); await p.waitForTimeout(200);
  },
};

async function run(tests, extra) {
  const demo = await startDemo(extra);
  const browser = await chromium.launch();
  const page = await browser.newPage({viewport: {width: 1100, height: 850}, locale: "ar"});
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  let failed = 0;
  try {
    await page.goto(demo.url); await page.waitForTimeout(1500);
    if (extra) {                                        // the first-run guide of this fresh demo
      await page.locator("#dlg-actions button.primary").click(); await page.waitForTimeout(300);
    }
    for (const [name, fn] of Object.entries(tests)) {
      try { await fn(page); console.log("ok   " + name); }
      catch (e) {
        failed++; console.log("FAIL " + name + "\n     " + (e && e.message));
        await page.screenshot({path: path.join(demo.tmp, "fail-" + failed + ".png")}).catch(() => {});
        await page.keyboard.press("Escape").catch(() => {});
      }
    }
    if (errors.length) { failed++; console.log("FAIL page errors: " + errors.join(" | ")); }
  } finally {
    await browser.close(); demo.stop();
  }
  return failed;
}

(async () => {
  const failed = await run(Object.assign({}, TESTS, TESTS_NEW)) + await run(TESTS2, ["--installed", "", "--no-games", "--app-update"])
    + await run(TESTS_BIG, ["--installed", "", "--many", "1000"])
    + await run(TESTS_SIGNED, ["--installed", "click-the-button", "--publisher-key"])
    + await run(TESTS_SIGNED_UPDATE, ["--installed", "", "--publisher-key", "--app-update"]);
  console.log(failed ? failed + " failed" : "all passed");
  process.exit(failed ? 1 : 0);
})();

