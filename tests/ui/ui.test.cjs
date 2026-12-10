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
const PY = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");

async function startDemo() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "arrabha-ui-"));
  const dir = path.join(tmp, "demo");
  const port = String(20000 + Math.floor(Math.random() * 20000));
  const proc = spawn(PY, [path.join(REPO, "tools", "demo_server.py"), dir, "--port", port, "--installed", "click-the-button"],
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
    await waitFor(p, () => [...document.querySelectorAll(".toast p")].some((x) => /تم تثبيت التعريب/.test(x.textContent)), "installed toast", 15000);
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

(async () => {
  const demo = await startDemo();
  const browser = await chromium.launch();
  const page = await browser.newPage({viewport: {width: 1100, height: 850}, locale: "ar"});
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  let failed = 0;
  try {
    await page.goto(demo.url); await page.waitForTimeout(1500);
    for (const [name, fn] of Object.entries(TESTS)) {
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
  console.log(failed ? failed + " failed" : "all passed");
  process.exit(failed ? 1 : 0);
})();
