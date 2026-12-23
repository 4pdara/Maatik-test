// Screenshots of the editor and the AI review table at 1440 and 390, against mock_engine.py.
import { chromium } from "playwright";
import { mkdirSync, writeFileSync } from "node:fs";

const out = process.argv[2] || "shots-out";
mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
const log = [];
for (const width of [1440, 390]) {
  const ctx = await browser.newContext({ viewport: { width, height: width > 500 ? 900 : 844 }, locale: "he-IL" });
  const page = await ctx.newPage();
  page.on("console", (m) => { if (m.type() === "error") log.push(`${width} console: ${m.text()}`); });
  page.on("pageerror", (e) => log.push(`${width} pageerror: ${e.message}`));
  await page.goto("http://127.0.0.1:3000/m/demo/p/1", { waitUntil: "load", timeout: 60000 });
  await page.waitForTimeout(5000);
  await page.screenshot({ path: `${out}/editor-${width}.png`, fullPage: true });
  // The line with an AI mark: focus its field so its marks box shows.
  const field = page.locator("textarea, [contenteditable=true]").first();
  if (await field.count()) { await field.click(); await page.waitForTimeout(800);
    await page.screenshot({ path: `${out}/editor-line-${width}.png`, fullPage: true }); }
  // An erased word and a hole in the paper, marked in the field (Alt+5 / Alt+6).
  if (await field.count()) {
    await field.evaluate((el) => { const m = el.value.match(/\S+/); el.focus(); if (m) el.setSelectionRange(m.index, m.index + m[0].length); });
    await page.keyboard.press("Alt+5"); await page.waitForTimeout(300);
    await field.evaluate((el) => { const i = el.value.lastIndexOf(" "); el.focus(); if (i > 0) el.setSelectionRange(i, i); });
    await page.keyboard.press("Alt+6"); await page.waitForTimeout(1500);
    await page.screenshot({ path: `${out}/editor-marks-${width}.png`, fullPage: true });
    log.push(`${width} marks: erased ${await page.locator(".tmark-erased").count()}, hole ${await page.locator(".tmark-hole").count()}`);
  }
  // The word between the lines (kept with line 2): its row, and its line's tools with the choice of line.
  //    On a phone the editor opens on one line, so this is taken on its own page in the page view
  //    (the list of lines), the way a proofreader picks it there; the rest of the shots stay as they were.
  {
    const p2 = await ctx.newPage();
    await p2.goto("http://127.0.0.1:3000/m/demo/p/1", { waitUntil: "load", timeout: 60000 });
    await p2.evaluate(() => { localStorage.setItem("maatik-mode", "side"); localStorage.setItem("maatik-side-view", "page"); });
    await p2.reload({ waitUntil: "load" }); await p2.waitForTimeout(4000);
    const word = p2.locator('[data-id="lb"] button').first();
    if (await word.count()) { await word.click().catch(() => {}); await p2.waitForTimeout(800);
      await p2.locator('[data-id="lb"]').scrollIntoViewIfNeeded().catch(() => {});
      await p2.screenshot({ path: `${out}/between-${width}.png`, fullPage: true });
      log.push(`${width} between: choice shown ${await p2.getByLabel("שייכת לשורה").filter({ visible: true }).count()}`);
    } else log.push(`${width} between: no row for the word`);
    await p2.close();
  }
  const name = "בדיקת AI לעמוד: טבלת תיקונים";
  let opened = false;
  for (const b of await page.getByRole("button", { name: /בדיקת AI\s*לעמוד/ }).all()) {
    if (await b.isVisible()) { await b.click(); opened = true; break; }
  }
  if (!opened) {
    for (const t of await page.getByText(name).all()) if (await t.isVisible()) { await t.click(); opened = true; break; }
  }
  if (!opened) {  // behind a menu on a phone
    for (const b of await page.getByRole("button", { name: /עוד|תפריט|כלים/ }).all()) {
      if (!(await b.isVisible())) continue;
      await b.click(); await page.waitForTimeout(400);
      for (const t of await page.getByText(name).all()) if (await t.isVisible()) { await t.click(); opened = true; break; }
      if (opened) break;
    }
  }
  log.push(`${width} review opened: ${opened}`);
  await page.waitForTimeout(2000);
  await page.screenshot({ path: `${out}/review-${width}.png`, fullPage: true });
  await ctx.close();
}
// Line facing line on a computer, with an active line: its text under its writing and its
// reading suggestions (dictionary and AI in one list) beside it (Moti Ovadia, 15.12.2026).
{
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "he-IL" });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => log.push(`facing pageerror: ${e.message}`));
  await page.addInitScript(() => { localStorage.setItem("maatik-mode", "side"); localStorage.setItem("maatik-side-view", "lines"); });
  await page.goto("http://127.0.0.1:3000/m/demo/p/1", { waitUntil: "load", timeout: 60000 });
  await page.waitForTimeout(5000);
  for (const no of [2, 5, 6]) {
    const row = page.locator(".face-row").nth(no - 1);
    if (!(await row.count())) { log.push(`facing: no row ${no}`); continue; }
    await row.click(); await page.waitForTimeout(1200);
    const side = page.locator(".face-side");
    log.push(`facing line ${no}: side shown ${await side.isVisible()}, suggestions ${await page.locator(".sug-chip:not(.sug-key)").count()} (ai ${await page.locator(".sug-ai:not(.sug-key)").count()})`);
    const on = page.locator(".face-row.on");
    const sb = await on.locator(".face-scan").boundingBox(), fb = await on.locator("textarea").first().boundingBox(), xb = await side.boundingBox();
    if (sb && fb && xb) log.push(`facing line ${no}: field under scan ${fb.y >= sb.y + sb.height - 1}, side left of scan ${xb.x + xb.width <= sb.x + 1}`);
    await page.screenshot({ path: `${out}/facing-line${no}-1440.png`, fullPage: false });
  }
  await ctx.close();
}
// A phone (the owner, 19.12.2026): one switch (page facing page | line facing line) as on a
// computer, the old line view remembered opens as line facing line, the actions sheet without the
// old switch, the line being edited folded and zoomed by two fingers, and page facing page.
{
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: "he-IL", hasTouch: true });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => log.push(`phone pageerror: ${e.message}`));
  await page.addInitScript(() => { if (!sessionStorage.getItem("shot-set")) { sessionStorage.setItem("shot-set", "1"); localStorage.setItem("maatik-mode", "strip"); localStorage.setItem("maatik-side-view", "lines"); } });
  await page.goto("http://127.0.0.1:3000/m/demo/p/1", { waitUntil: "load", timeout: 60000 });
  await page.waitForTimeout(5000);
  const row = page.locator(".face-row").nth(1);
  if (await row.count()) { await row.click(); await page.waitForTimeout(1200); }
  const zb = page.locator("[data-zoom]").first();
  log.push(`phone lines: zoom box ${await zb.count()}, canvas ${JSON.stringify(await zb.locator("canvas").boundingBox().catch(() => null))}`);
  await page.screenshot({ path: `${out}/phone-lines-390.png`, fullPage: false });
  await zb.evaluate(async (el) => {
    const r = el.getBoundingClientRect(), cy = r.top + r.height / 2, cx = r.left + r.width / 2;
    const t = (id, x) => new Touch({ identifier: id, target: el, clientX: x, clientY: cy });
    const send = (type, a, b) => el.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches: b === null ? [] : [t(1, a), t(2, b)], changedTouches: [t(1, a), t(2, b ?? a)] }));
    send("touchstart", cx - 20, cx + 20);
    for (let d = 25; d <= 50; d += 5) { send("touchmove", cx - d, cx + d); await new Promise((ok) => setTimeout(ok, 30)); }
    send("touchend", cx, null);
  }).catch((e) => log.push(`phone pinch: ${e.message}`));
  await page.waitForTimeout(800);
  log.push(`phone lines zoomed: ${await zb.getAttribute("data-zoom")}`);
  await page.screenshot({ path: `${out}/phone-lines-zoom-390.png`, fullPage: false });
  await page.getByRole("button", { name: "פעולות" }).click().catch(() => {});
  await page.waitForTimeout(600);
  await page.screenshot({ path: `${out}/phone-sheet-390.png`, fullPage: false });
  log.push(`phone sheet: old switch ${await page.getByRole("dialog").getByRole("button", { name: "הדף והסריקה", exact: true }).count()}`);
  await page.getByRole("dialog").getByRole("button", { name: "סגור" }).click().catch(() => {});
  await page.waitForTimeout(400);
  await page.getByRole("button", { name: "עמוד מול עמוד", exact: true }).filter({ visible: true }).first().click().catch((e) => log.push(`phone page: ${e.message}`));
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${out}/phone-page-390.png`, fullPage: false });
  log.push(`phone page: sideways ${await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)}`);
  await ctx.close();
}
await browser.close();
writeFileSync(`${out}/log.txt`, log.join("\n") + "\n");
console.log(log.join("\n"));
