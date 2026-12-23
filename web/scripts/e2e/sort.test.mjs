// Sorting the manuscripts list (the owner, 23.12.2026): last update (the default), added newest
// and oldest, name, most and least proofread, most lines left to proofread; a search by name and a
// filter by state, which are not kept. The order is kept on the device (a cookie) and the
// server draws that order on the next visit; the look (cards, rows, list) stays as chosen. At 390,
// 1100 and 1440, with no sideways scrolling, and a screenshot of each width when SHOTS is set.
//   node scripts/e2e/sort.test.mjs
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
const { chromium } = createRequire(import.meta.url)("playwright");
const BASE = process.env.BASE || "http://127.0.0.1:3100";
const SHOTS = process.env.SHOTS;
if (SHOTS) mkdirSync(SHOTS, { recursive: true });
let failed = 0;
const check = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failed++; };

// The mock's four manuscripts (mock_engine.py): demo changed last, cal fully proofread, scr added
// last, bas with no times and no lines.
const WANT = {
  "updated": ["demo", "cal", "scr", "bas"],
  "created-new": ["scr", "demo", "cal", "bas"],
  "created-old": ["cal", "demo", "scr", "bas"],
  "name": ["bas", "demo", "cal", "scr"],
  "done-most": ["cal", "demo", "bas", "scr"],
  "done-least": ["demo", "cal", "bas", "scr"],
  "left-most": ["demo", "cal", "bas", "scr"],
};

for (const [width, height] of [[390, 844], [1100, 820], [1440, 900]]) {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width, height } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(`${BASE}/login`);
  await page.fill("input[name=username]", "owner");
  await page.fill("input[name=password]", "secret-password-1");
  await page.getByRole("button", { name: "כניסה" }).click();
  await page.locator("#mslist").waitFor();
  const order = () => page.locator("#mslist > li").evaluateAll((ls) => ls.map((l) => l.dataset.slug));
  const same = (a, w) => JSON.stringify(a) === JSON.stringify(w);
  const select = page.getByRole("combobox", { name: "סדר הרשימה" });
  check(await select.isVisible(), `${width}: the sort choice is there`);
  check(await select.inputValue() === "updated", `${width}: last update is the default`);
  check(same(await order(), WANT.updated), `${width}: default order ${await order()}`);
  for (const [v, want] of Object.entries(WANT)) {
    await select.selectOption(v);
    await page.waitForTimeout(150);
    const got = await order();
    check(same(got, want), `${width}: ${v} -> ${got}`);
  }
  // The state filter and the search by name (the owner, 23.12.2026). The sort is now left-most.
  const state = page.getByRole("combobox", { name: "סינון לפי מצב" });
  const search = page.getByRole("searchbox", { name: "חיפוש כתב יד לפי שם" });
  const count = () => page.locator("#mslist-count").innerText();
  check(await state.locator('option[value="progress"]').innerText() === "בהגהה (1)", `${width}: each state says how many it has`);
  await state.selectOption("progress");
  check(same(await order(), ["demo"]), `${width}: in progress -> ${await order()}`);
  check((await count()).includes("1") && (await count()).includes("מתוך"), `${width}: the count says 1 of 4 (${await count()})`);
  await state.selectOption("done");
  check(same(await order(), ["cal"]), `${width}: proofread -> ${await order()}`);
  await state.selectOption("unread");
  const none = page.getByText("אין כתב יד שמתאים");
  check(await none.isVisible() && !(await page.locator("#mslist").isVisible()), `${width}: no manuscript in that state says so`);
  await page.getByRole("button", { name: "הצגת כל כתבי היד" }).click();
  check(await state.inputValue() === "all" && (await order()).length === 4, `${width}: "show all" brings all four back`);
  await search.fill("כתב");
  check(same(await order(), ["demo", "scr"]), `${width}: search "כתב" -> ${await order()}`);
  await search.fill("מְכוּיָל");
  check(same(await order(), ["cal"]), `${width}: search with vowel points finds the name -> ${await order()}`);
  await state.selectOption("progress");
  check(await none.isVisible(), `${width}: search and state together can leave none`);
  await state.selectOption("all");
  await search.fill("zzz");
  check(await none.isVisible(), `${width}: a search that finds nothing says so`);
  await page.getByRole("button", { name: "ניקוי החיפוש" }).click();
  check(await search.inputValue() === "" && (await order()).length === 4, `${width}: the clear button empties the search`);
  check(!(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)), `${width}: no sideways scrolling with the search bar`);
  await search.fill("כתב");
  await state.selectOption("progress");

  // Kept: the server draws the chosen order on the next visit, before any script runs.
  await select.selectOption("name");
  await page.locator('button[aria-label="שורות בלי תמונה"]').click();
  const html = await (await page.request.get(`${BASE}/`)).text();
  const served = [...html.matchAll(/data-slug="([a-z]+)"/g)].map((m) => m[1]);
  check(same(served, WANT.name), `${width}: the server draws the kept order ${served}`);
  await page.reload();
  await page.locator("#mslist").waitFor();
  check(await select.inputValue() === "name" && same(await order(), WANT.name), `${width}: after reload still by name`);
  check(await page.locator("#mslist").getAttribute("data-view") === "list", `${width}: the look stayed "list"`);
  check(await search.inputValue() === "" && await state.inputValue() === "all", `${width}: the search and the state are not kept`);
  await select.selectOption("done-most");
  await page.waitForTimeout(150);
  check(await page.locator("#mslist").getAttribute("data-view") === "list", `${width}: sorting kept the look`);
  // Each card still opens its manuscript and has its menu.
  check(await page.locator('#mslist > li:first-child a.mscard-link').getAttribute("href") === "/m/cal", `${width}: the first card links to its manuscript`);
  check(await page.locator("#mslist .mscard-kebab").count() === 4, `${width}: every card keeps its menu`);
  check(!(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)), `${width}: no sideways scrolling`);
  await page.locator('button[aria-label="כרטיסים"]').click();
  await select.selectOption("updated");
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/sort-${width}.png`, fullPage: true });
  // A JPEG in the log too, for a reader who cannot download the artifact (synthetic list only).
  const jpeg = await page.screenshot({ type: "jpeg", quality: 55 });
  console.log(`SHOT-BEGIN sort-${width}`); console.log(jpeg.toString("base64")); console.log(`SHOT-END sort-${width}`);
  check(errors.length === 0, `${width}: no script errors ${errors.join(" | ")}`);
  await b.close();
}
process.exit(failed ? 1 : 0);
