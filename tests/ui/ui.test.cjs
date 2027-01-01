/* The page in a real browser, on the demo's fake data only (tools/demo_server.py): the flows that broke before, and the
   program's frame of 2026-12-11 (side bar pages, rows / covers, the details panel, menus, keyboard, narrow window).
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

/* the program's frame (2026-12-11): pages in the side bar, a list (rows or covers), the chosen game's details panel */
async function page(p, name) {
  await p.click(name === "settings" ? "#settings" : `[data-page="${name}"]`);
  await p.waitForFunction((n) => PAGE === n, name, {timeout: 8000});
  await p.waitForTimeout(150);
}
async function openGame(p, id) {
  if (!(await p.locator(`#lbody .card[data-id="${id}"]`).count())) await page(p, "all");
  await p.locator(`#lbody .card[data-id="${id}"] [data-act="open"]`).first().click();
  await waitFor(p, () => !document.getElementById("detail").hidden && document.getElementById("dbody").childElementCount > 0, "details of " + id);
  await p.waitForTimeout(250);                             // the panel's short entrance (off under reduced motion)
}
async function closeGame(p) {
  if (!(await p.locator("#detail").isHidden())) { await p.click("#dclose"); await p.waitForTimeout(100); }
}
async function menu(p, opener, item) {
  await p.click(opener);
  await p.locator(item).first().click();
}
const panelText = (p) => p.locator("#dbody").textContent();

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
  async "a program's frame: the window never scrolls, only its panes; pages from the side bar"(p) {
    const fit = await p.evaluate(() => document.scrollingElement.scrollHeight <= innerHeight + 1);
    assert.ok(fit, "the page itself does not scroll");
    assert.strictEqual(await p.textContent("#page-h"), "ألعابي");
    for (const [name, h] of [["all", "كل التعريبات"], ["updates", "لها تحديث"], ["news", "ما الجديد"], ["mine", "ألعابي"]]) {
      await page(p, name);
      assert.strictEqual(await p.textContent("#page-h"), h);
      assert.strictEqual(await p.getAttribute(`[data-page="${name}"]`, "aria-current"), "page");
    }
    const groups = await p.locator("#lbody h2.gh").allTextContents();
    assert.ok(groups.some((t) => /جاهزة للتثبيت/.test(t)) && groups.some((t) => /مثبّتة/.test(t)), JSON.stringify(groups));
    const row = p.locator('#lbody .card[data-id="click-the-button"]');
    assert.strictEqual(await row.locator("button").count(), 2, "a row: open + ONE main button");
    assert.strictEqual(await row.locator('.go[data-act="play"]').count(), 1, "installed: «العب» is the row's button");
  },
  async "every game in one place: the teams' games beside ours, their facts and makers in the same panel"(p) {
    await page(p, "all"); await p.waitForSelector('[data-id="team--sekiro"]');
    for (const v of ["rows", "covers"]) {
      await p.click("#view-" + v); await p.waitForTimeout(300);
      assert.strictEqual(await p.locator('#lbody [data-id^="team--"]').count(), 2, v);
      assert.ok(await p.locator('#lbody .card:not([data-id^="team--"])').count() > 2, "ours are there too");
    }
    await p.click('[data-id="team--hades-ii"] [data-act="open"]'); await p.waitForSelector(".tmlist");
    assert.match(await p.textContent("#detail"), /Hades II[^]*المنصة[^]*الناشر[^]*فريق المثال[^]*دليل المثال/);
    assert.strictEqual(await p.locator(".tmlist button").count(), 2, "one button for each maker");
    for (const scheme of ["light", "dark"]) { await p.emulateMedia({colorScheme: scheme}); await p.waitForTimeout(200); assert.deepStrictEqual(await axeCheck(p, "a team game " + scheme), []); }
    await p.emulateMedia({colorScheme: "light"});
    if (process.env.SHOT) { await p.waitForTimeout(500); await p.screenshot({path: process.env.SHOT}); }
    await p.click("#dclose"); await p.fill("#q", "sekiro"); await p.waitForTimeout(900);
    assert.strictEqual(await p.locator('#lbody .card').count(), 1, "one search for all");
    await p.click("#qclear"); await p.click("#view-rows"); await p.waitForTimeout(400);
  },
  async "a dialog opened from another dialog keeps its text and buttons (the stale close event)"(p) {
    await menu(p, "#problem", "#help");
    await waitFor(p, () => document.getElementById("dlg").open, "help");
    await p.locator("#dlg-body button", {hasText: "مساحة التخزين"}).click();
    await waitFor(p, () => document.querySelector("#dlg-body .store-list"), "storage from help");
    await p.waitForTimeout(300);
    const s = await dlgState(p);
    assert.ok(s.open && s.body > 0 && s.buttons.length > 0, JSON.stringify(s));
    await p.click("#dlg-x"); await p.waitForTimeout(200);
    assert.ok(!(await dlgState(p)).open, "× closes it");
  },
  async "install goes through the pre-install check"(p) {
    await page(p, "mine");
    await p.locator('#lbody .card[data-id="cat-mail-co"] .go[data-act="install"]').click();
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
  async "after the install the big green «العب» comes first, the rest under «المزيد»"(p) {
    await openGame(p, "click-the-button");
    const first = p.locator("#detail .dacts > button").first();
    assert.strictEqual(await first.getAttribute("data-act"), "play");
    assert.ok(/play/.test(await first.getAttribute("class")), "green");
    await p.click('#detail [data-act="more"]');
    const items = await p.locator("#detail .menu [role=menuitem]").allTextContents();
    for (const t of ["افحص التعريب", "عطّل التعريب", "العب بالإنجليزية هذه المرة", "أزل التعريب", "افتح مجلد اللعبة", "قيّم هذا التعريب"]) {
      assert.ok(items.some((x) => x.includes(t)), t + " in " + JSON.stringify(items));
    }
    await p.keyboard.press("Escape");
    assert.strictEqual(await p.evaluate(() => document.activeElement.dataset.act), "more", "Esc gives the focus back");
    await closeGame(p);
  },
  async "before / after: a divider to drag, by pointer and by keyboard"(p) {
    await openGame(p, "cat-mail-co");
    const knob = p.locator('#detail .cview [role="slider"]');
    assert.strictEqual(await knob.getAttribute("aria-valuenow"), "50");
    assert.match(await knob.getAttribute("aria-valuetext"), /قبل التعريب 50%/);
    await knob.focus();
    await p.keyboard.press("ArrowLeft");
    assert.strictEqual(await knob.getAttribute("aria-valuenow"), "52", "left: more of «قبل» (right to left)");
    await p.keyboard.press("End");
    assert.strictEqual(await knob.getAttribute("aria-valuenow"), "100", "End: the maximum, «قبل» only");
    await p.keyboard.press("Home");
    assert.strictEqual(await knob.getAttribute("aria-valuenow"), "0", "Home: the minimum, «بعد» only");
    const box = await p.locator("#detail .cview").boundingBox();
    await p.mouse.click(box.x + box.width * 0.25, box.y + box.height / 2);
    assert.strictEqual(await knob.getAttribute("aria-valuenow"), "75", "a click on the left quarter");
    assert.strictEqual(await p.locator("#detail button", {hasText: "صور قبل التعريب وبعده"}).count(), 0, "the old link is gone");
    await p.locator('#detail [data-act="gallery"]').click();
    await waitFor(p, () => document.getElementById("dlg").open, "the gallery");
    await p.click("#dlg-x"); await p.waitForTimeout(150);
    await closeGame(p);
  },
  async "help: every question opens, and the window closes"(p) {
    await menu(p, "#problem", "#help");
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
    await page(p, "settings");
    await p.click("#storage");
    await waitFor(p, () => document.getElementById("dlg").open && document.querySelector(".store-list"), "storage dialog");
    const rows = await p.locator("#dlg-body .store-list li").allTextContents();
    assert.ok(rows.some((t) => /النسخة الاحتياطية/.test(t) && /تبقى/.test(t)), JSON.stringify(rows));
    await p.click("#dlg-x"); await p.waitForTimeout(200);
  },
  async "most requested: the list, «معرّبة الآن» for a game in the library"(p) {
    await menu(p, "#morebtn", "#popular");
    await waitFor(p, () => document.getElementById("dlg").open && document.querySelector("#dlg-body .store-list"), "popular dialog");
    const rows = await p.locator("#dlg-body .store-list li").allTextContents();
    assert.ok(/Silksong/.test(rows[0]) && /أريدها أيضاً/.test(rows[0]), JSON.stringify(rows));
    assert.ok(rows.some((t) => /Cat Mail Co\./.test(t) && /معرّبة الآن/.test(t)), JSON.stringify(rows));
    await p.click("#dlg-x"); await p.waitForTimeout(200);
  },
  async "thanks to the translators lists who made what"(p) {
    await menu(p, "#morebtn", "#thanks");
    await waitFor(p, () => document.getElementById("dlg").open, "thanks dialog");
    assert.match(await p.textContent("#dlg-body"), /فريق عرّبها[\s\S]*شركة بريد القطط/);
    await p.click("#dlg-x"); await p.waitForTimeout(200);
  },
  async "sort and filter: the menu next to the search, chips with counts, an empty result offers «اعرض الكل»"(p) {
    await page(p, "all");
    await menu(p, "#sortbtn", '[data-act="sort-by-az"]');
    assert.strictEqual(await p.getAttribute('[data-act="sort-by-az"]', "aria-checked"), "true");
    await menu(p, "#sortbtn", '[data-act="sort-by-all"]');
    await p.locator('#chips [data-show="installed"]').click(); await p.waitForTimeout(150);
    const names = await p.evaluate(() => [...document.querySelectorAll("#lbody .card")].map((c) => c.dataset.id));
    assert.ok(names.length > 0 && names.includes("click-the-button") && !names.includes("prison-architect"), JSON.stringify(names));
    await p.evaluate(() => { SORT.scope = "no-such-scope"; renderList(); });
    await p.locator("#empty button", {hasText: "اعرض الكل"}).click(); await p.waitForTimeout(150);
    assert.strictEqual(await p.getAttribute('#chips [data-show=""]', "aria-pressed"), "true");
    assert.ok(await p.locator("#lbody .card").count() > 3);
  },
  async "rows or large covers, remembered"(p) {
    await page(p, "mine");
    await p.click("#view-covers"); await p.waitForTimeout(300);
    assert.ok(await p.locator("#lbody ul.tiles .card.tile").count() > 0, "covers");
    await p.reload(); await p.waitForTimeout(1200);
    assert.ok(await p.locator("#lbody ul.tiles").count() > 0, "still covers after a reload (a setting)");
    assert.strictEqual(await p.getAttribute("#view-covers", "aria-pressed"), "true");
    await p.click("#view-rows"); await p.waitForTimeout(300);
    assert.ok(await p.locator("#lbody ul.lrows").count() > 0);
  },
  async "accessibility (axe-core): every page, the panel, the menus and every window, light and dark"(p) {
    if (!AXE) { console.log("     (axe-core not installed: skipped)"); return; }
    const bad = [];
    for (const scheme of ["light", "dark"]) {
      await p.emulateMedia({colorScheme: scheme}); await p.waitForTimeout(150);
      for (const name of ["mine", "all", "upcoming", "arabic", "news", "settings"]) {
        await page(p, name); await p.waitForTimeout(500);
        bad.push(...await axeCheck(p, name + " " + scheme));
      }
      await page(p, "mine");
      await p.click("#view-covers"); await p.waitForTimeout(300);
      bad.push(...await axeCheck(p, "covers " + scheme));
      await p.click("#view-rows"); await p.waitForTimeout(200);
      for (const id of ["cat-mail-co", "click-the-button", "prison-architect"]) {
        await openGame(p, id);
        bad.push(...await axeCheck(p, "panel " + id + " " + scheme));
      }
      await p.click('#detail [data-act="more"]');
      bad.push(...await axeCheck(p, "panel menu " + scheme));
      await p.keyboard.press("Escape"); await closeGame(p);
      for (const [opener, item] of [["#problem", "#help"], ["#problem", "#keys"], ["#morebtn", "#popular"], ["#morebtn", "#thanks"]]) {
        await menu(p, opener, item); await p.waitForTimeout(400);
        bad.push(...await axeCheck(p, item + " " + scheme));
        await p.click("#dlg-x"); await p.waitForTimeout(150);
      }
      await page(p, "settings"); await p.click("#storage"); await p.waitForTimeout(400);
      bad.push(...await axeCheck(p, "#storage " + scheme));
      await p.click("#dlg-x"); await p.waitForTimeout(150);
    }
    await p.emulateMedia({colorScheme: "light"});
    await page(p, "mine");
    assert.deepStrictEqual(bad, []);
  },
  async "«قيّم هذا التعريب» is asked once after the first «العب» that follows an install: a small toast when the player is back, the usual browser notice first, never again"(p) {
    await openGame(p, "click-the-button");
    await p.locator('#detail [data-act="play"]').first().click();
    await waitFor(p, () => rateAsk !== null, "the prompt waits for the player to come back from the game");
    await p.evaluate(() => dispatchEvent(new Event("focus")));
    assert.strictEqual(await p.locator(".toast", {hasText: "هل أعجبك"}).count(), 0, "not right after the press (Steam takes the focus)");
    await p.evaluate(() => { rateAsk.t -= 60000; dispatchEvent(new Event("focus")); });
    const t = p.locator(".toast", {hasText: "هل أعجبك تعريب «"});
    await waitFor(p, () => [...document.querySelectorAll(".toast")].some((x) => /هل أعجبك/.test(x.textContent)), "the prompt");
    assert.strictEqual(await t.count(), 1);
    assert.strictEqual(await t.locator(".toast-act").textContent(), "قيّم هذا التعريب");
    assert.strictEqual(await t.locator(".toast-x").count(), 1, "it can be closed");
    const bad = await axeCheck(p, "the rating prompt");
    await t.locator(".toast-act").click();
    await waitFor(p, () => document.getElementById("dlg").open, "the browser notice");
    assert.match(await p.textContent("#dlg-body"), /هذه الخطوة تفتح المتصفح/);
    await p.locator("#dlg-actions button", {hasText: "لاحقاً"}).click(); await p.waitForTimeout(200);
    await p.locator('#detail [data-act="play"]').first().click(); await p.waitForTimeout(600);
    assert.strictEqual(await p.evaluate(() => rateAsk), null, "shown once: never asked again for this game");
    await closeGame(p);
    assert.deepStrictEqual(bad, []);
  },
  async "a Game Pass copy is explained in its details"(p) {
    await openGame(p, "sardoinky");
    assert.match(await panelText(p), /Game Pass/);
    await closeGame(p);
  },
  async "ratings in the details, «قيّم هذا التعريب» only on an installed translation"(p) {
    await openGame(p, "click-the-button");
    assert.match(await p.locator("#detail .facts .rating").getAttribute("aria-label"), /4\.3 من 5، من 12 تقييماً/);
    const t = await panelText(p);
    assert.match(t, /تقييم اللاعبين/); assert.match(t, /ممتازة: 8/); assert.match(t, /مجهولة وتقريبية/);
    assert.ok(await p.locator('#detail .dsec .acts [data-act="rate"]').count(), "the button");
    await openGame(p, "prison-architect");
    assert.strictEqual(await p.locator('#detail [data-act="rate"]').count(), 0, "not installed: no rating button");
    assert.strictEqual(await p.locator("#detail .facts .rating").count(), 0, "fewer than 3 ratings: hidden");
    await closeGame(p);
  },
  async "a game with no install route: its details in the app, why, the translator's note on the card and in the details, no website button"(p) {
    await page(p, "all");
    const card = p.locator('#lbody .card[data-id="one-million-coins"]');
    assert.match(await card.locator(".rnote, .tnote").textContent(), /ملاحظة المعرّب: يُثبَّت بمثبّته الخاص/);
    const btn = card.locator("button.go, button.tband").first();
    assert.strictEqual(await btn.getAttribute("data-act"), "open");
    assert.match(await btn.textContent(), /التفاصيل/);
    await btn.click();
    await waitFor(p, () => !document.getElementById("detail").hidden && document.getElementById("dbody").childElementCount > 0, "its details");
    await p.waitForTimeout(250);
    const t = await panelText(p);
    assert.match(t, /لا يمكن تثبيت هذا التعريب من المكتبة بعد/); assert.match(t, /السبب:/); assert.match(t, /ننسخ الرابط ولا نفتح المتصفح/);
    assert.strictEqual(await p.locator('#detail [data-note="translator"]').count(), 1, "the honesty note, its own block");
    assert.match(await p.locator('#detail [data-note="translator"]').textContent(), /يُثبَّت بمثبّته الخاص/);
    assert.strictEqual(await p.locator('#detail [data-act="page"]').count(), 0, "no «open the page» button");
    await p.click('#detail [data-act="more"]');
    const items = await p.locator("#detail .menu [role=menuitem]").allTextContents();
    assert.ok(items.some((x) => /شارك هذا التعريب/.test(x)) && !items.some((x) => /افتح صفحة/.test(x)), JSON.stringify(items));
    await p.keyboard.press("Escape");
    const bad = await axeCheck(p, "a page entry's details");
    await closeGame(p);
    assert.deepStrictEqual(bad, []);
  },
  async "«قيّم هذا التعريب» says before the press that it opens the browser, and why (nothing opens on «لاحقاً»)"(p) {
    await openGame(p, "click-the-button");
    await menu(p, '#detail [data-act="more"]', '#detail .menu [data-act="rate"]');
    await waitFor(p, () => document.getElementById("dlg").open, "the notice");
    assert.match(await p.textContent("#dlg-body"), /هذه الخطوة تفتح المتصفح[\s\S]*لماذا المتصفح/);
    assert.strictEqual(await p.locator("#dlg-body [data-note=browser]").count(), 1);
    const bad = await axeCheck(p, "the browser notice");
    await p.locator("#dlg-actions button", {hasText: "لاحقاً"}).click(); await p.waitForTimeout(200);
    assert.ok(!(await dlgState(p)).open);
    await closeGame(p);
    assert.deepStrictEqual(bad, []);
  },
  async "«بلّغ عن سطر خاطئ»: search the installed translation's own lines, pick one and a reason (nothing sent before the site's page)"(p) {
    await openGame(p, "click-the-button");
    await p.locator('#detail .dsec .acts button[data-act="report-line"]').click();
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
    await openGame(p, "prison-architect");
    assert.strictEqual(await p.locator('#detail [data-act="report-line"]').count(), 0, "not installed: no button");
    await closeGame(p);
  },
  async "a game whose version differs asks for consent in its details before «ثبّت»"(p) {
    await page(p, "mine");
    const go = p.locator('#lbody .card[data-id="prison-architect"] .go');
    assert.strictEqual(await go.getAttribute("data-act"), "open", "the row's button opens the details (the consent is there)");
    await go.click();
    await waitFor(p, () => !document.getElementById("detail").hidden, "details");
    const install = p.locator('#detail .dacts > button[data-act="install"]');
    assert.ok(await install.isDisabled(), "waits for the box");
    await p.locator('#detail input[data-act="confirm"]').check();
    assert.ok(!(await install.isDisabled()), "ticked: ready");
    await p.locator('#detail input[data-act="confirm"]').uncheck();
    await closeGame(p);
  },
  async "download only shows the numbered manual steps"(p) {
    await openGame(p, "prison-architect");
    await p.click('#detail [data-act="more"]');
    await p.locator("#detail .menu button", {hasText: "نزّل الملف فقط"}).click();
    await waitFor(p, () => document.getElementById("dlg").open, "manual steps dialog", 15000);
    assert.strictEqual(await p.locator("#dlg-body .mstep").count(), 4);
    await p.keyboard.press("Escape"); await p.waitForTimeout(200);
    assert.ok(!(await dlgState(p)).open);
    await closeGame(p);
  },
  async "the program's own right-click menu (only what the game allows), never the browser's"(p) {
    await page(p, "mine");
    await p.locator('#lbody .card[data-id="click-the-button"] .rowlink').click({button: "right"});
    await waitFor(p, () => !document.getElementById("ctx").hidden, "the game's menu");
    const items = await p.locator("#ctx [role=menuitem]").allTextContents();
    assert.ok(items.some((t) => /العب/.test(t)) && items.some((t) => /افتح مجلد اللعبة/.test(t)) && items.some((t) => /أزل التعريب/.test(t)), JSON.stringify(items));
    assert.ok(!items.some((t) => /ثبّت التعريب/.test(t)), "installed: no «ثبّت»");
    await p.keyboard.press("Escape");
    assert.ok(await p.locator("#ctx").isHidden());
    await p.locator('#lbody .card[data-id="prison-architect"] .rowlink').click({button: "right"});
    const other = await p.locator("#ctx [role=menuitem]").allTextContents();
    assert.ok(!other.some((t) => /أزل التعريب|العب$/.test(t)), "not installed: nothing to play or remove " + JSON.stringify(other));
    await p.keyboard.press("Escape");
    const prevented = await p.evaluate(() => [".phead", "#q"].map((s) => {
      const e = new MouseEvent("contextmenu", {bubbles: true, cancelable: true});
      document.querySelector(s).dispatchEvent(e);
      return e.defaultPrevented;
    }));
    assert.deepStrictEqual(prevented, [true, false], "the browser's menu: only in a text box");
  },
};

/* the keyboard, the narrow window, the pages that are not a list */
const TESTS_NEW = {
  async "«تحديث البرنامج» in the footer: checks now and says «لديك أحدث إصدار» (no newer release)"(p) {
    assert.strictEqual((await p.locator("#appcheck-t").textContent()).trim(), "تحديث البرنامج");
    await p.locator("#appcheck").click();
    await waitFor(p, () => [...document.querySelectorAll(".toast")].some((t) => /لديك أحدث إصدار/.test(t.textContent)), "latest", 15000);
    await p.evaluate(() => document.querySelectorAll(".toast").forEach((t) => t.remove()));
  },
  async "keyboard (e.code): Ctrl+K and / the search, ? the shortcuts, Ctrl+2 a page, arrows, Enter, Esc, F5, no zoom"(p) {
    await page(p, "mine");
    await p.locator(".phead").click();
    await p.keyboard.press("Control+KeyK");
    assert.equal(await p.evaluate(() => document.activeElement.id), "q");
    await p.keyboard.type("x"); await p.keyboard.press("Escape");          // typing "/" or "?" in the search stays text
    await p.locator(".phead").click();
    await p.keyboard.press("/");
    assert.equal(await p.evaluate(() => document.activeElement.id), "q");
    await p.locator(".phead").click();
    await p.keyboard.press("Shift+Slash");
    await waitFor(p, () => document.getElementById("dlg").open, "shortcuts");
    assert.match((await dlgState(p)).title, /اختصارات/);
    await p.click("#dlg-x"); await p.waitForTimeout(150);
    await p.keyboard.press("Control+Digit2");
    await waitFor(p, () => PAGE === "all", "Ctrl+2: all");
    await p.keyboard.press("Control+Digit1");
    await waitFor(p, () => PAGE === "mine", "Ctrl+1: mine");
    await p.locator('#lbody .card [data-act="open"]').first().focus();
    const a = await p.evaluate(() => document.activeElement.closest(".card").dataset.id);
    await p.keyboard.press("ArrowDown");
    const b = await p.evaluate(() => document.activeElement.closest(".card").dataset.id);
    assert.notStrictEqual(a, b, "ArrowDown: the next game");
    await p.keyboard.press("Enter");
    await waitFor(p, () => !document.getElementById("detail").hidden, "Enter: its details");
    await p.keyboard.press("Escape");
    await waitFor(p, () => document.getElementById("detail").hidden, "Esc: closed");
    await p.evaluate(() => { window.__same = 1; });
    await p.keyboard.press("F5");
    await waitFor(p, () => [...document.querySelectorAll(".toast")].some((t) => /الفهرس/.test(t.textContent)), "F5: the catalog again");
    assert.strictEqual(await p.evaluate(() => window.__same), 1, "F5 did not reload the page");
    const zoom = await p.evaluate(() => ["Equal", "Minus", "Digit0"].map((code) => {
      const e = new KeyboardEvent("keydown", {code, ctrlKey: true, bubbles: true, cancelable: true});
      document.body.dispatchEvent(e);
      return e.defaultPrevented;
    }));
    assert.deepStrictEqual(zoom, [true, true, true], "Ctrl +/-/0: no zoom");
    await p.evaluate(() => document.querySelectorAll(".toast").forEach((t) => t.remove()));
  },
  async "an arrabha:// link opens that game's details (only after the page knows it)"(p) {
    const base = new URL(p.url()).origin + "/#t=" + await p.evaluate(() => TOKEN);
    await p.goto("about:blank");                                    // a new window, as the link opens
    await p.goto(base + "&game=cat-mail-co"); await p.waitForTimeout(1500);
    assert.ok(!(await p.locator("#detail").isHidden()), "details shown");
    assert.strictEqual(await p.textContent("#d-title"), "شركة بريد القطط");
    assert.ok(await p.locator('#detail [data-act="share"]').count(), "share in the details");
    await p.goto("about:blank");
    await p.goto(base + "&game=no-such-game"); await p.waitForTimeout(1500);
    assert.ok(await p.locator("#detail").isHidden(), "an unknown id opens nothing");
    assert.ok(await p.locator(".toast.bad").count(), "and says so");
    await p.evaluate(() => document.querySelectorAll(".toast").forEach((t) => t.remove()));
  },
  async "follow a requested game: a toggle in «الأكثر طلباً», remembered"(p) {
    await menu(p, "#morebtn", "#popular"); await waitFor(p, () => document.getElementById("dlg").open, "popular");
    const b = p.locator("#dlg-body button.follow").first();
    assert.equal(await b.getAttribute("aria-pressed"), "false");
    await b.click(); await p.waitForTimeout(300);
    assert.equal(await b.getAttribute("aria-pressed"), "true");
    await p.click("#dlg-x"); await p.waitForTimeout(200);
    await menu(p, "#morebtn", "#popular"); await waitFor(p, () => document.getElementById("dlg").open, "popular again");
    assert.equal(await p.locator("#dlg-body button.follow").first().getAttribute("aria-pressed"), "true", "remembered");
    await p.locator("#dlg-body button.follow").first().click(); await p.waitForTimeout(300);
    await p.click("#dlg-x"); await p.waitForTimeout(200);
  },
  async "«قريباً»: a shelf, «عندك هذه اللعبة», «أخبرني حين تجهز» remembered"(p) {
    await page(p, "upcoming");
    await waitFor(p, () => document.querySelectorAll("#lbody .tile.up").length === 3, "three announced");
    assert.strictEqual(await p.locator('#lbody .tile.up[data-up="pixel-farm"] .own').count(), 1, "owned");
    assert.strictEqual(await p.locator('#lbody .tile.up[data-up="harbor-lights"] .own').count(), 0);
    const f = p.locator('#lbody .tile.up[data-up="harbor-lights"] button.follow');
    await f.click(); await p.waitForTimeout(300);
    assert.equal(await f.getAttribute("aria-pressed"), "true");
    await page(p, "mine"); await page(p, "upcoming");
    await waitFor(p, () => document.querySelector('#lbody .tile.up[data-up="harbor-lights"] button.follow'), "again");
    assert.equal(await p.getAttribute('#lbody .tile.up[data-up="harbor-lights"] button.follow', "aria-pressed"), "true", "remembered");
    await p.click('#lbody .tile.up[data-up="harbor-lights"] button.follow'); await p.waitForTimeout(300);
  },
  async "«حالة العربية في كل ألعابي»: four states, counts, fills in by itself, ours opens its details"(p) {
    await page(p, "arabic");
    await waitFor(p, () => PAGE === "arabic" && document.querySelector("#lbody .arlist") && !document.querySelector("#lbody .note.r"), "the answers", 15000);
    const counts = await p.evaluate(() => Object.fromEntries([...document.querySelectorAll("#lbody .chips .chip")].map((c) => [c.dataset.filter, Number(c.querySelector(".cn").textContent)])));
    assert.deepStrictEqual([counts.ours > 0, counts.official, counts.none, counts.unknown], [true, 2, 2, 1], JSON.stringify(counts));
    assert.match(await p.textContent("#lbody .explain"), /رقم اللعبة فقط/);
    assert.ok(await p.locator('#lbody .arow [data-act="request"]').count() === 2, "«اطلب تعريبها» for each without Arabic");
    await p.click('#lbody .chips [data-filter="official"]'); await p.waitForTimeout(200);
    assert.strictEqual(await p.locator("#lbody .arow").count(), 2);
    assert.match(await p.locator("#lbody .arow .how").first().textContent(), /خصائص/);
    await p.click('#lbody .chips [data-filter="ours"]'); await p.waitForTimeout(200);
    await p.locator('#lbody .arow [data-act="card"]').first().click();
    await waitFor(p, () => !document.getElementById("detail").hidden, "its details");
    await p.click('[data-page="arabic"]'); await p.click('#lbody .chips [data-filter=""]');
    await closeGame(p);
  },
  async "settings: sections, the honest «حدّث تعريباتي وحدك», a switch that saves"(p) {
    await page(p, "settings");
    const h = await p.locator("#lbody .setsec > h2").allTextContents();
    for (const t of ["عام", "التشغيل مع ويندوز", "تحديث التعريبات", "تحديث البرنامج", "حالة العربية في ألعابي", "الملفات والتخزين"]) assert.ok(h.includes(t), t);
    const help = await p.textContent("#set-autoupdate-help");
    assert.match(help, /بعد دقيقتين/); assert.match(help, /مجرَّب على نسخة لعبتك/); assert.match(help, /محاولة واحدة لكل نسخة/);
    assert.equal(await p.getAttribute("#set-autoupdate", "role"), "switch");
    await p.click("#set-autoupdate"); await p.waitForTimeout(300);
    assert.strictEqual(await p.evaluate(() => S.settings.auto_update), true);
    await p.click("#set-autoupdate"); await p.waitForTimeout(300);
    assert.strictEqual(await p.evaluate(() => S.settings.auto_update), false);
  },
  async "move my translations: save the list, then open it (the plan, nothing installed without a press)"(p) {
    await page(p, "settings");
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
    await page(p, "mine");
  },
  async "a narrow window: icons in the side bar, the details cover the list with «رجوع إلى القائمة»"(p) {
    await p.setViewportSize({width: 820, height: 700}); await p.waitForTimeout(300);
    assert.ok(await p.locator("#nav-mine .lbl").isHidden(), "the side bar shows icons");
    await openGame(p, "click-the-button");
    assert.ok(await p.locator("#main").isHidden(), "the list is covered");
    assert.ok(await p.locator("#backlist").isVisible());
    assert.strictEqual(await p.evaluate(() => document.scrollingElement.scrollWidth <= innerWidth + 1), true, "no sideways scroll");
    await p.click("#backlist");
    assert.ok(await p.locator("#main").isVisible(), "back to the list");
    assert.strictEqual(await p.evaluate(() => document.activeElement.closest(".card")?.dataset.id), "click-the-button", "focus back on the game");
    await p.setViewportSize({width: 1100, height: 850}); await p.waitForTimeout(200);
  },
  async "connection lost: a calm strip, «أعد المحاولة الآن», silent recovery"(p) {
    await p.route("**/api/**", (r) => r.abort());
    await p.evaluate(() => beat());
    await waitFor(p, () => !document.getElementById("conn").hidden, "the strip");
    assert.match(await p.textContent("#conn"), /انقطع الاتصال/);
    assert.match(await p.textContent("#sb-conn"), /نعيد الاتصال/);
    await p.unroute("**/api/**");
    await p.click("#conn-retry");
    await waitFor(p, () => document.getElementById("conn").hidden, "recovered");
    assert.match(await p.textContent("#sb-conn"), /متصل/);
  },
};

/* the automatic update: a failure is shown where the player looks; a running job shows in the side bar */
const TESTS_AUTO = {
  async "«حدّث تعريباتي وحدك»: a failed automatic update needs your look (list, details, settings)"(p) {
    const row = p.locator('#lbody .card[data-id="epic-demo"]');
    assert.match(await row.textContent(), /تعذّر التحديث التلقائي/);
    const group = await p.evaluate(() => document.querySelector('#lbody .card[data-id="epic-demo"]').closest("ul").previousElementSibling.textContent);
    assert.match(group, /تحتاج انتباهك/);
    await openGame(p, "epic-demo");
    assert.match(await panelText(p), /تعذّر التحديث التلقائي إلى النسخة/);
    await closeGame(p);
    await page(p, "settings");
    assert.ok(await p.locator('#set-auto [data-act="auto-open"]').count(), "listed in the settings, with «حدّثه الآن»");
    await page(p, "updates");
    assert.ok(await p.locator('#lbody .card[data-id="epic-demo"]').count(), "and under «لها تحديث»");
  },
};
/* «اقترح تصحيحاً لهذا السطر» and «اقتراحاتي» (1.3.0): a demo whose «اقتراحاتي» already holds four suggestions */
const TESTS_SUGGEST = {
  async "«اقتراحاتي»: each suggestion with its fate from the installed translation; «أرسل الآن» for one kept for later"(p) {
    await menu(p, "#morebtn", "#mysuggest");
    await waitFor(p, () => document.querySelectorAll(".sg-mine .sg-item").length === 4, "four suggestions");
    const pills = (await p.locator(".sg-mine .pill").allTextContents()).map((t) => t.trim());
    assert.deepStrictEqual(pills, ["لم يُرسل بعد", "فُتحت صفحة الإرسال", "تغيّر السطر في النسخة 1.2.0", "طُبّق في النسخة 1.2.0"]);
    assert.deepStrictEqual(await axeCheck(p, "«اقتراحاتي»"), []);
    await p.locator(".sg-mine button", {hasText: "أرسل الآن"}).click();
    await waitFor(p, () => [...document.querySelectorAll(".sg-mine .pill")].filter((x) => x.textContent === "فُتحت صفحة الإرسال").length === 2,
      "the kept one is now opened");
    await p.click("#dlg-x"); await p.waitForTimeout(150);
  },
  async "«اقترح تصحيحاً»: find the line, the placeholders are checked, a preview of exactly what is sent, then the site's page"(p) {
    await openGame(p, "click-the-button");
    await p.locator('#detail .dsec .acts button[data-act="suggest"]').click();
    await waitFor(p, () => !!document.getElementById("sg-q"), "the suggest window");
    assert.ok(await p.locator("#dlg-actions button.primary").isDisabled(), "nothing yet: the button waits");
    await p.fill("#sg-q", "رسائل");
    await waitFor(p, () => document.querySelectorAll("#sg-list input").length === 1, "one line found");
    await p.locator("#sg-list label").first().click();
    await waitFor(p, () => document.getElementById("sg-text") && document.getElementById("sg-text").value.includes("{0}"), "the line to edit");
    await waitFor(p, () => /لم تغيّر/.test(document.getElementById("sg-check").textContent), "unchanged: said so");
    await p.fill("#sg-text", "لديك رسالة جديدة من <b>القطة</b>");
    await waitFor(p, () => /«\{0\}»/.test(document.getElementById("sg-check").textContent), "the missing placeholder is named");
    assert.ok(await p.locator("#dlg-actions button.primary").isDisabled(), "a problem: the button waits");
    await p.fill("#sg-text", "لديك {0} رسالة جديدة من <b>القطة</b>");
    await waitFor(p, () => !!document.querySelector("#sg-check .sg-ok"), "the check passes");
    await p.selectOption("#sg-why", "grammar");
    await waitFor(p, () => !document.querySelector("#dlg-actions button.primary").disabled, "ready");
    await p.waitForTimeout(300);
    assert.deepStrictEqual(await axeCheck(p, "suggest window"), []);
    await p.focus("#sg-text");
    await p.keyboard.press("Control+Enter");                        // e.code: works on the Arabic keyboard too
    await waitFor(p, () => document.getElementById("dlg-title").textContent === "راجع اقتراحك قبل الإرسال", "the preview");
    const sent = (await p.locator(".sg-sends dt").allTextContents()).map((t) => t.trim());
    assert.deepStrictEqual(sent, ["اللعبة", "نسخة التعريب", "رقم السطر", "سبب البلاغ", "سبب الاقتراح", "بصمة قصيرة للسطر الحالي", "تصحيحك"]);
    assert.match(await p.locator(".sg-sends").textContent(), /إملاء أو نحو/);
    await p.waitForTimeout(300);                                    // the window's short entrance
    assert.deepStrictEqual(await axeCheck(p, "suggest preview"), []);
    await p.locator("#dlg-actions button", {hasText: "رجوع وتعديل"}).click();
    await waitFor(p, () => document.getElementById("sg-text") && document.getElementById("sg-text").value === "لديك {0} رسالة جديدة من <b>القطة</b>", "back with the text kept");
    await waitFor(p, () => !document.querySelector("#dlg-actions button.primary").disabled, "ready again");
    await p.click("#dlg-actions button.primary");
    await waitFor(p, () => document.getElementById("dlg-title").textContent === "راجع اقتراحك قبل الإرسال", "the preview again");
    await p.locator("#dlg-actions button", {hasText: "تابع إلى صفحة الإرسال"}).click();
    await waitFor(p, () => /فتحنا صفحة الإرسال/.test(document.getElementById("toasts").textContent), "the toast");
    await waitFor(p, () => /اقتراحاتي لهذه اللعبة \(5\)/.test(document.getElementById("dbody").textContent), "counted in «اقتراحاتي»");
    await closeGame(p);
  },
  async "«بلّغ عن سطر خاطئ» can carry a suggestion: it goes through the same check and preview"(p) {
    await openGame(p, "click-the-button");
    await p.locator('#detail .dsec .acts button[data-act="report-line"]').click();
    await waitFor(p, () => !!document.getElementById("rl-q"), "the report-line window");
    await p.fill("#rl-q", "عملات");
    await waitFor(p, () => document.querySelectorAll("#rl-list input").length === 1, "one line");
    await p.locator("#rl-list label").first().click();
    await p.locator(".rl-reasons label", {hasText: "ترجمة خاطئة"}).click();
    await p.locator(".rl-sg summary").click();
    assert.strictEqual(await p.inputValue("#rl-sg"), "اجمع 3 عملات لتفتح الباب", "the picked line, to edit");
    await p.fill("#rl-sg", "اجمع ٣ قطع ذهبية لتفتح الباب");
    await p.click("#dlg-actions button.primary");
    await waitFor(p, () => document.getElementById("dlg-title").textContent === "راجع اقتراحك قبل الإرسال", "the preview");
    assert.match(await p.locator(".sg-new").textContent(), /اجمع 3 قطع ذهبية/, "Arabic-Indic digits written as 0-9");
    assert.match(await p.locator(".sg-sends").textContent(), /ترجمة خاطئة/, "the report's own reason");
    await p.click("#dlg-x"); await p.waitForTimeout(150);
    await closeGame(p);
  },
};

const TESTS_HOLD = {
  async "a job the app started by itself shows in the side bar and the status bar"(p) {
    await waitFor(p, () => /تحديث تلقائي لتعريباتك/.test(document.getElementById("jobcard").textContent), "the job card", 15000);
    assert.match(await p.textContent("#sb-job"), /تحديث تلقائي لتعريباتك/);
    assert.ok(await p.locator("#installall").isDisabled(), "other jobs wait");
  },
};

const TESTS_BIG = {
  async "a big catalog (1000 games): fast first paint, covers only near the screen, quick search"(p) {
    let covers = 0;
    await p.route("**/api/cover/**", (r) => { covers++; r.fulfill({status: 404, body: ""}); });
    await p.evaluate(() => goPage("all"));
    const t = Date.now();
    await p.reload();
    await p.evaluate(() => { const d = document.getElementById("dlg"); if (d.open) d.close(); goPage("all"); });
    await waitFor(p, () => document.querySelectorAll("#lbody .card").length > 1000, "1000 games", 20000);
    const ms = Date.now() - t;
    await p.waitForTimeout(1000);
    assert.ok(ms < 6000, "first paint took " + ms + " ms");
    assert.ok(covers < 100, covers + " cover requests (lazy loading)");
    const t2 = Date.now();
    await p.fill("#q", "رقم 5");
    await waitFor(p, () => document.querySelectorAll("#lbody .card").length === 111, "search result", 10000);
    assert.ok(Date.now() - t2 < 3000, "search took " + (Date.now() - t2) + " ms");
    console.log("     (first paint " + ms + " ms, " + covers + " covers, search " + (Date.now() - t2) + " ms)");
  },
};

const TESTS2 = {
  async "nothing of the library on this PC: the reasons and what to do"(p) {
    await waitFor(p, () => document.getElementById("nogames"), "no-games screen");
    const t = await p.textContent("#nogames");
    assert.match(t, /Game Pass/); assert.match(t, /ساردوينكي/);
    assert.strictEqual(await p.locator("#lbody .card").count(), 0);
  },
  async "the app's update: the footer says «يوجد إصدار جديد», a badge on the settings, then one press downloads, checks and starts the official installer (no key embedded)"(p) {
    assert.ok(await p.locator("#settings-n").isVisible(), "the settings show there is an update");
    assert.match(await p.locator("#appcheck-t").textContent(), /يوجد إصدار جديد 9\.9\.0/);
    await p.locator("#banners button", {hasText: "ما الجديد فيه"}).click();
    await waitFor(p, () => document.getElementById("dlg").open, "changes");
    await p.click("#dlg-x"); await p.waitForTimeout(200);
    await p.locator("#appcheck").click();               // «تحديث البرنامج»: checks now, offers the update
    await waitFor(p, () => document.getElementById("dlg").open && /تحديث البرنامج/.test(document.getElementById("dlg-title").textContent),
      "check now", 15000);
    assert.ok((await dlgState(p)).buttons.some((b) => /^حدّث الآن/.test(b)), JSON.stringify(await dlgState(p)));
    assert.match(await p.textContent("#dlg"), /ثم نشغّل مثبّته ونغلق المكتبة/);   // the official release: started for the player
    await p.locator("#dlg-actions button", {hasText: "لاحقاً"}).click(); await p.waitForTimeout(200);
    await p.locator('#banners [data-act="appupdate"]').click();   // one press: the demo never really starts the file
    await waitFor(p, () => /يُثبَّت التحديث الآن/.test(document.body.textContent), "started and closed", 15000);
  },
};

/* a throwaway publisher key embedded for the run (tools/demo_server.py --publisher-key): cat-mail-co and the app-update notice
   are signed, the others are not */
const TESTS_SIGNED = {
  async "publisher signatures: «غير موقّع» only on unsigned entries, «موقّع من ناشر عرّبها» and «ما الجديد» in the details, axe clean"(p) {
    await openGame(p, "click-the-button");
    const unsigned = p.locator('#detail .hero [data-sign="unsigned"]');
    assert.strictEqual(await unsigned.count(), 1, "the unsigned entry has the badge");
    assert.strictEqual(await unsigned.textContent(), "غير موقّع");
    assert.match(await unsigned.getAttribute("title"), /لم يُوقَّع هذا التعريب بمفتاح ناشر عرّبها بعد، ويمكنك تثبيته كما من قبل/);
    let t = await panelText(p);
    assert.match(t, /غير موقّع: لم يُوقَّع هذا التعريب/); assert.doesNotMatch(t, /موقّع من ناشر/);
    const bad = await axeCheck(p, "unsigned details");
    await openGame(p, "cat-mail-co");
    assert.strictEqual(await p.locator('#detail .hero [data-sign]').count(), 0, "the signed entry: no badge");
    t = await panelText(p);
    assert.match(t, /موقّع من ناشر عرّبها/); assert.match(t, /ما الجديد في هذه النسخة/); assert.match(t, /خط أوضح في الرسائل/);
    bad.push(...await axeCheck(p, "signed details"));
    await openGame(p, "one-million-coins");
    assert.strictEqual(await p.locator("#detail [data-sign]").count(), 0, "a page entry: no badge");
    await closeGame(p);
    assert.deepStrictEqual(bad, []);
  },
};
const TESTS_SIGNED_UPDATE = {
  async "a publisher-signed app-update notice: one press downloads, checks and starts it (the demo never starts the file)"(p) {
    await p.locator('#banners [data-act="appupdate"]').click();
    await waitFor(p, () => /يُثبَّت التحديث الآن/.test(document.body.textContent), "started and closed", 15000);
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
    + await run(TESTS_AUTO, ["--installed", "click-the-button", "--update-available", "epic-demo", "--auto-failed"])
    + await run(TESTS_SUGGEST, ["--installed", "click-the-button", "--suggestions"])
    + await run(TESTS_HOLD, ["--installed", "click-the-button", "--hold-job"])
    + await run(TESTS_BIG, ["--installed", "", "--many", "1000"])
    + await run(TESTS_SIGNED, ["--installed", "click-the-button", "--publisher-key"])
    + await run(TESTS_SIGNED_UPDATE, ["--installed", "", "--publisher-key", "--app-update"]);
  console.log(failed ? failed + " failed" : "all passed");
  process.exit(failed ? 1 : 0);
})();

