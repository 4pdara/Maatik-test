// Editor tests (the owner, 16.12.2026: "automatic tests for the editor: approving a line, saving,
// undo"). Against the mock engine (web/scripts/e2e/mock_engine.py) and the site on BASE, at
// 1440 and 390. Exits 1 on the first failure, printing what broke.
//   node scripts/e2e/editor.test.mjs            (BASE defaults to http://127.0.0.1:3100)
import { createRequire } from "node:module";
// require, not import: it also finds a globally installed playwright (NODE_PATH).
const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = process.env.BASE || "http://127.0.0.1:3100";
let failed = 0;
function check(ok, what) {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) failed++;
}

async function login(page) {
  await page.goto(`${BASE}/login`);
  await page.fill("input[name=username]", "owner");
  await page.fill("input[name=password]", "secret-password-1");
  await page.getByRole("button", { name: "כניסה" }).click();
  await page.waitForURL(`${BASE}/`);
}

const field = (page) => page.locator("textarea").first();
const saved = (page) => page.waitForFunction(() => document.body.innerText.includes("נשמר") && !document.body.innerText.includes("שומר…"), null, { timeout: 15000 });

async function run(width, height, label) {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width, height }, hasTouch: width < 640 });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await login(page);
  await page.evaluate(() => { localStorage.setItem("maatik-mode", "side"); localStorage.setItem("maatik-side-view", "page"); });
  await page.goto(`${BASE}/m/demo/p/1`, { waitUntil: "networkidle" });
  await field(page).waitFor({ timeout: 15000 });

  // 1. Saving: a change in the line's text is saved and is there after a reload.
  const mark = ` בדיקה${Date.now() % 100000}`;
  const before = await field(page).inputValue();
  await field(page).click();
  await page.keyboard.press("End");
  await page.keyboard.type(mark);
  await saved(page).catch(() => {});
  await page.waitForTimeout(800);
  await page.reload({ waitUntil: "networkidle" });
  await field(page).waitFor({ timeout: 15000 });
  const all = await page.locator("body").innerText();
  check(all.includes(mark.trim()), `${label}: an edit is saved and still there after a reload`);

  // 2. Undo: Ctrl+Z takes the last change back.
  const now = await field(page).inputValue();
  await field(page).click();
  await page.keyboard.press("End");
  await page.keyboard.type(" XYZ");
  await page.waitForTimeout(300);
  await page.locator("body").click({ position: { x: 5, y: 5 } }).catch(() => {});
  await page.keyboard.press("Control+z");
  await page.waitForTimeout(500);
  const afterUndo = await field(page).inputValue();
  check(!afterUndo.includes("XYZ"), `${label}: Ctrl+Z takes the last change back`);
  void now; void before;

  // 3. Approving: "approve and go on" approves the line, moves to the next, and it stays approved.
  const approvedRows = () => page.evaluate(() => [...document.querySelectorAll("[data-id]")]
    .filter((r) => r.querySelector('[class*="approved-bg"], .done') || /approved-bg/.test(r.className)).length);
  const approvedBefore = await approvedRows();
  const btn = page.getByRole("button", { name: /אשר והמשך/ }).first();
  await btn.click();
  await saved(page).catch(() => {});
  await page.waitForTimeout(800);
  await page.reload({ waitUntil: "networkidle" });
  await field(page).waitFor({ timeout: 15000 });
  const approvedAfter = await approvedRows();
  check(approvedAfter === approvedBefore + 1, `${label}: approving a line is saved (approved rows before ${approvedBefore}, after ${approvedAfter})`);

  // 4. Erased words and holes (Moti, 16.12.2026): Alt+5 marks the selected word as erased, the
  //    mark is saved and is there after a reload; Alt+6 between words marks a hole with nothing
  //    readable; Alt+5 again on the word takes its mark off.
  const firstWord = () => field(page).evaluate((el) => {
    const m = el.value.match(/\S+/);
    if (!m) return null;
    el.focus(); el.setSelectionRange(m.index, m.index + m[0].length);
    return m[0];
  });
  const word = await firstWord();
  if (!word) check(false, `${label}: the line has a word to mark`);
  else {
    await page.keyboard.press("Alt+5");
    await page.waitForTimeout(300);
    check(await page.locator("div.relative:has(#line-field) .tmark-erased").count() === 1, `${label}: Alt+5 marks the selected word as erased`);
    await field(page).evaluate((el) => { const i = el.value.indexOf(" "); el.focus(); if (i > 0) el.setSelectionRange(i + 1, i + 1); });
    await page.keyboard.press("Alt+6");
    await page.waitForTimeout(300);
    check(await page.locator(".tmark-hole.tmark-point").count() > 0, `${label}: Alt+6 between words marks a hole`);
    await saved(page).catch(() => {});
    await page.waitForTimeout(800);
    await page.reload({ waitUntil: "networkidle" });
    await field(page).waitFor({ timeout: 15000 });
    check(await page.locator(".tmark-erased").count() > 0 && await page.locator(".tmark-hole").count() > 0,
          `${label}: the erased word and the hole are saved and still there after a reload`);
    await firstWord();
    await page.keyboard.press("Alt+5");
    await page.waitForTimeout(300);
    check(await page.locator("div.relative:has(#line-field) .tmark-erased").count() === 0,
          `${label}: Alt+5 again on the word takes the erased mark off`);
    await field(page).evaluate((el) => { const i = el.value.indexOf(" "); el.focus(); if (i > 0) el.setSelectionRange(i + 1, i + 1); });
    await page.keyboard.press("Alt+6");
    await saved(page).catch(() => {});
  }

  // 5. A word between the lines kept with a line (the engine's wrap.left_out): its row shows the
  //    line it belongs to; attached to another line, it comes right after that line, and stays.
  const WORD = "l_00000000000b";
  const rowIds = () => page.evaluate(() => [...document.querySelectorAll("[data-id]")].map((r) => r.getAttribute("data-id")));
  const wordText = await page.locator(`[data-id="${WORD}"]`).innerText();
  const was = Number((wordText.match(/לשורה\s*(\d+)/) || [])[1] || 0);
  check(was > 0, `${label}: a word between the lines shows the line it belongs to (${wordText.slice(0, 40).replace(/\n/g, " ")})`);
  await page.locator(`[data-id="${WORD}"] button`).first().click();
  // Another line (the choice lists every line but the word's own row). A line after the word
  // moves up by one when the word leaves its place, so the word then lands in that line's number.
  const own = (await rowIds()).indexOf(WORD) + 1;
  const pick = [1, 2, 3, 4].find((n) => n !== was && n !== own) ?? 0;
  const to = pick < own ? pick : pick - 1;
  try {
    await page.getByLabel("שייכת לשורה").filter({ visible: true }).first().selectOption(String(pick), { timeout: 8000 });
  } catch (e) {
    check(false, `${label}: the choice of the line a word between the lines belongs to is there (${String(e).slice(0, 80)})`);
  }
  await saved(page).catch(() => {});
  await page.waitForTimeout(800);
  await page.reload({ waitUntil: "networkidle" });
  await field(page).waitFor({ timeout: 15000 });
  const ids = await rowIds();
  const at = ids.indexOf(WORD);
  const nowText = at >= 0 ? await page.locator(`[data-id="${WORD}"]`).innerText() : "";
  // Its row shows "לשורה N", or, if it is the line being edited, the choice shows N.
  const chosen = await page.locator(`[data-id="${WORD}"] select`).first().inputValue({ timeout: 1000 }).catch(() => "");
  check(at === to && (new RegExp(`לשורה\\s*${to}`).test(nowText) || chosen === String(to)),
        `${label}: attached to line ${to}, the word comes right after it and keeps it after a reload (row ${at + 1})`);

  // 6. A phone (the owner, 19.12.2026): one way to see the page, as on a computer. Even with the
  //    old line view remembered, the editor opens "the page and the scan"; the actions sheet has no
  //    "line | the page and the scan" switch; "page facing page | line facing line" is there; in
  //    line facing line the line being edited zooms with two fingers and back with its button.
  if (label === "390") {
    await page.evaluate(() => { localStorage.setItem("maatik-mode", "strip"); localStorage.setItem("maatik-side-view", "lines"); });
    await page.reload({ waitUntil: "networkidle" });
    await field(page).waitFor({ timeout: 15000 });
    const sheet = page.getByRole("dialog");
    const menu = async () => { await page.getByRole("button", { name: "פעולות" }).click(); await page.waitForTimeout(400); };
    const pressed = (name) => sheet.getByRole("button", { name, exact: true }).getAttribute("aria-pressed", { timeout: 5000 }).catch(() => null);
    // The switch is in the ⋮ of the top bar, always in sight, and nowhere else (the owner, 23.12.2026).
    check(await page.getByRole("button", { name: "עמוד מול עמוד", exact: true }).filter({ visible: true }).count() === 0, `${label}: the view switch is not above the lines`);
    await menu();
    check(await pressed("שורה מול שורה") === "true" && await pressed("עמוד מול עמוד") === "false", `${label}: the ⋮ has "page facing page | line facing line", and the remembered line view is on`);
    check(await sheet.getByRole("button", { name: "הדף והסריקה", exact: true }).count() === 0 && await sheet.getByRole("button", { name: "שורה", exact: true }).count() === 0,
          `${label}: the actions sheet has no "line | the page and the scan" switch`);
    // Page facing page: the scan above and the transcription below, on one screen that does not scroll.
    await sheet.getByRole("button", { name: "עמוד מול עמוד", exact: true }).click();
    await page.waitForTimeout(700);
    check(await sheet.count() === 0, `${label}: choosing a view closes the sheet`);
    const halves = () => page.evaluate(() => {
      const scan = document.querySelector('section[aria-label="הסריקה"] [dir="ltr"]'), list = document.querySelector('section[aria-label="התעתוק"] [data-id]').parentElement;
      const a = scan.getBoundingClientRect(), b = list.getBoundingClientRect(), tools = document.querySelector(".tbelt").getBoundingClientRect();
      return { scan: a.height, list: b.height, apart: a.bottom <= b.top, clear: b.bottom <= tools.top + 1, still: document.documentElement.scrollHeight <= innerHeight + 1, pic: scan.querySelector("img").naturalWidth > 0, at: [scan.scrollTop, list.scrollTop] };
    });
    const h = await halves();
    check(h.scan > 180 && h.list > 180 && h.pic, `${label}: page facing page shows the scan (${Math.round(h.scan)}px) and the transcription (${Math.round(h.list)}px) together`);
    check(h.apart && h.clear && h.still, `${label}: neither covers the other, the tools cover neither, and the screen itself does not scroll`);
    for (let i = 0; i < 8; i++) await page.getByRole("button", { name: "הגדל", exact: true }).filter({ visible: true }).click();
    await page.waitForTimeout(900);
    const list = page.locator('section[aria-label="התעתוק"] [data-id]').first().locator("..");
    const move = async (to) => { await list.dispatchEvent("pointerdown"); await list.evaluate((e, y) => e.scrollTo(0, y), to); await page.waitForTimeout(500); return (await halves()).at[0]; };
    const last = await move(99999), first = await move(0);
    check(last > first + 20, `${label}: scrolling the transcription takes the scan with it (${Math.round(last)} at the end, ${Math.round(first)} at the start)`);
    await page.getByRole("button", { name: "צייר שורה", exact: true }).filter({ visible: true }).click();
    await page.waitForTimeout(500);
    check(await page.evaluate(() => document.querySelector('section[aria-label="הסריקה"] [dir="ltr"]').clientHeight) > h.scan * 1.4, `${label}: while drawing a line the scan has the whole screen`);
    await page.getByRole("button", { name: "ביטול", exact: true }).filter({ visible: true }).first().click();
    await menu();
    await sheet.getByRole("button", { name: "שורה מול שורה", exact: true }).click();
    await page.waitForTimeout(500);
    await menu();
    await sheet.getByRole("button", { name: "סגור" }).click();
    await page.waitForTimeout(300);
    const zoomBox = page.locator("[data-zoom]").first();
    check(await zoomBox.count() === 1 && await zoomBox.getAttribute("data-zoom") === "1", `${label}: the line being edited is in a box that zooms`);
    const canvasW = () => zoomBox.locator("canvas").evaluate((c) => c.getBoundingClientRect().width).catch(() => 0);
    const w1 = await canvasW();
    // Two fingers moving apart (touch events, as a phone sends them).
    await zoomBox.evaluate(async (el) => {
      const r = el.getBoundingClientRect(), cy = r.top + r.height / 2, cx = r.left + r.width / 2;
      const t = (id, x) => new Touch({ identifier: id, target: el, clientX: x, clientY: cy });
      const send = (type, a, b) => el.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches: b === null ? [] : [t(1, a), t(2, b)], changedTouches: [t(1, a), t(2, b ?? a)] }));
      send("touchstart", cx - 20, cx + 20);
      for (let d = 25; d <= 60; d += 5) { send("touchmove", cx - d, cx + d); await new Promise((ok) => setTimeout(ok, 30)); }
      send("touchend", cx, null);
    });
    await page.waitForTimeout(500);
    const z = Number(await zoomBox.getAttribute("data-zoom"));
    const w2 = await canvasW();
    check(z > 2 && w2 > w1 * 1.8, `${label}: two fingers apart zoom the line (zoom ${z}, width ${Math.round(w1)} -> ${Math.round(w2)})`);
    const reset = page.getByRole("button", { name: /^\d+%$/ }).filter({ visible: true }).first();
    await reset.click().catch(() => {});
    await page.waitForTimeout(400);
    check(await zoomBox.getAttribute("data-zoom") === "1", `${label}: the zoom button takes the line back to its size`);
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `${label}: no sideways scrolling of the page`);
  }

  check(errors.length === 0, `${label}: no script errors${errors.length ? ": " + errors[0] : ""}`);
  await b.close();
}

await run(1440, 900, "1440");
await run(390, 844, "390");
if (failed) {
  console.log(`${failed} check(s) failed`);
  process.exit(1);
}
console.log("all editor checks passed");
