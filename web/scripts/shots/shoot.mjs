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
await browser.close();
writeFileSync(`${out}/log.txt`, log.join("\n") + "\n");
console.log(log.join("\n"));
