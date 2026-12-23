// The scan's pictures (the owner, 22.12.2026: line facing line and the scan came up slowly on a phone):
// a lighter copy is shown first and the whole scan replaces it. The whole scan is held back here:
//   - the lines' pictures and the page's scan are there without it;
//   - each line's picture shows the same place before and after (the copy is smaller than the scan).
// Against the mock engine and the site on BASE, at 1440 and 390.
//   node scripts/e2e/scan.test.mjs [folder for screenshots]
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = process.env.BASE || "http://127.0.0.1:3100";
const SHOTS = process.argv[2];
if (SHOTS) mkdirSync(SHOTS, { recursive: true });
let failed = 0;
function check(ok, what) {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) failed++;
}

async function run(width, height, label) {
  const b = await chromium.launch();
  const page = await (await b.newContext({ viewport: { width, height }, deviceScaleFactor: 2 })).newPage();
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  let free = () => {}, gate = Promise.resolve();
  const hold = () => { gate = new Promise((ok) => { free = ok; }); };
  const whole = [];
  // A phone that saves data: the whole scan must come all the same, it is what one proofreads from.
  await page.addInitScript(() => Object.defineProperty(navigator, "connection", { value: { saveData: true }, configurable: true }));
  await page.route(/\/pages\/\d+\/image/, async (route) => {
    const u = route.request().url();
    if (!u.includes("size=read")) { whole.push(u); await gate; }
    await route.continue().catch(() => {});
  });
  await page.goto(`${BASE}/login`);
  await page.fill("input[name=username]", "owner");
  await page.fill("input[name=password]", "secret-password-1");
  await page.getByRole("button", { name: "כניסה" }).click();
  await page.locator("#mslist").waitFor();

  // Line facing line.
  await page.evaluate(() => { localStorage.setItem("maatik-side-view", "lines"); localStorage.setItem("maatik-mode", "side"); });
  hold();
  await page.goto(`${BASE}/m/demo/p/3`);
  const lines = page.locator(".face-scan canvas");
  await lines.first().waitFor();
  check(whole.length === 0, `${label}: the lines' pictures came before the whole scan was even asked for`);
  // The picture of each line, made small and grey: where the ink is.
  const ink = () => lines.evaluateAll((all) => all.map((c) => {
    const s = document.createElement("canvas"); s.width = 60; s.height = 12;
    const g = s.getContext("2d"); g.drawImage(c, 0, 0, 60, 12);
    const d = g.getImageData(0, 0, 60, 12).data;
    return { w: c.width, h: c.height, px: Array.from({ length: 720 }, (_, i) => (d[4 * i] + d[4 * i + 1] + d[4 * i + 2]) / 3) };
  }));
  await page.waitForTimeout(600);
  const before = await ink();
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/lines-light-${label}.png` });
  check(before.length > 1 && before.every((l) => Math.max(...l.px) - Math.min(...l.px) > 40), `${label}: every line's picture has writing in it (${before.length} lines)`);
  for (let i = 0; i < 80 && !whole.length; i++) await page.waitForTimeout(100);
  check(whole.length === 1, `${label}: then the whole scan is asked for, once`);
  free();
  await page.waitForTimeout(1200);
  const after = await ink();
  const off = before.map((l, i) => l.px.reduce((a, v, k) => a + Math.abs(v - after[i].px[k]), 0) / l.px.length);
  check(before.every((l, i) => l.w === after[i].w && l.h === after[i].h) && Math.max(...off) < 8, `${label}: with the whole scan each line shows the same place (largest difference ${Math.max(...off).toFixed(1)} of 255)`);

  // The page and the scan.
  await page.evaluate(() => localStorage.setItem("maatik-side-view", "page"));
  hold();
  await page.goto(`${BASE}/m/demo/p/4`);
  const img = page.locator('img[alt="סריקת העמוד"]').first();
  if (await img.waitFor({ timeout: 6000 }).then(() => true, () => false)) {
    await page.waitForFunction(() => { const i = document.querySelector('img[alt="סריקת העמוד"]'); return i.complete && i.naturalWidth > 0; });
    check((await img.getAttribute("src")).includes("size=read"), `${label}: the page's scan is shown from the lighter copy`);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/page-light-${label}.png` });
    const size = async () => { const r = await img.boundingBox(); return `${Math.round(r.width)}x${Math.round(r.height)}`; };
    const was = await size();
    await page.waitForTimeout(3000);
    free();
    await page.waitForFunction(() => !document.querySelector('img[alt="סריקת העמוד"]').src.includes("size=read"));
    check(await size() === was, `${label}: the whole scan takes its place, at the same size (${was})`);
  } else check(false, `${label}: the page's scan is on the screen`);
  check(errors.length === 0, `${label}: no script errors ${errors.join(" | ")}`);
  await b.close();
}

await Promise.all([run(1440, 900, "1440"), run(390, 844, "390")]);
if (failed) { console.log(`${failed} failed`); process.exit(1); }
console.log("all passed");
