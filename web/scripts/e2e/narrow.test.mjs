// A computer window narrower than 1280 (the Windows app on a scaled screen, a window not full
// width): the computer's design, the same as at 1440: the toolbox, "עמוד מול עמוד | שורה מול שורה",
// line facing line with its column of reading suggestions; no old "שורה | הדף והסריקה" switch and
// no old "כלי העמוד" menu (the owner, 23.12.2026). At 768, 1024, 1100, 1279 and 1440, with a JPEG of each view
// in the log (synthetic page only).
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");
const BASE = process.env.BASE || "http://127.0.0.1:3100";
let failed = 0;
const check = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failed++; };
async function shot(page, name) {
  const buf = await page.screenshot({ type: "jpeg", quality: 50 });
  console.log(`SHOT-BEGIN ${name}`); console.log(buf.toString("base64")); console.log(`SHOT-END ${name}`);
}
// A guard in the code too: no width threshold for the computer's design may come back (the owner,
// 23.12.2026: "שיזכור את זה שלא ישבר עוד פעם").
import { readFileSync } from "node:fs";
const src = (f) => readFileSync(new URL(`../../src/${f}`, import.meta.url), "utf8");
for (const f of ["components/Toolbox.tsx", "app/globals.css", "components/Editor.tsx"]) {
  const t = src(f);
  check(!/min-width:\s*1280px/.test(t), `${f}: no 1280 px threshold for the computer's design`);
}
check(!/StripScan|PageText|switchMode/.test(src("components/Editor.tsx")), "Editor.tsx: no old one-line mode");
for (const width of [768, 1024, 1100, 1279, 1440]) {
  const b = await chromium.launch();
  const page = await (await b.newContext({ viewport: { width, height: 820 } })).newPage();
  await page.goto(`${BASE}/login`);
  await page.fill("input[name=username]", "owner");
  await page.fill("input[name=password]", "secret-password-1");
  await page.getByRole("button", { name: "כניסה" }).click();
  await page.waitForURL(`${BASE}/`);
  await page.evaluate(() => { localStorage.setItem("maatik-mode", "strip"); localStorage.setItem("maatik-side-view", "lines"); });
  await page.goto(`${BASE}/m/demo/p/1`, { waitUntil: "networkidle" });
  await page.locator("textarea").first().waitFor({ timeout: 15000 });
  await page.waitForTimeout(800);
  const vis = (loc) => loc.filter({ visible: true }).count();
  check(await vis(page.getByRole("button", { name: "שורה", exact: true })) === 0 && await vis(page.getByRole("button", { name: "הדף והסריקה", exact: true })) === 0,
        `${width}: no old "שורה | הדף והסריקה" switch`);
  check(await vis(page.getByRole("button", { name: "שורה מול שורה" })) > 0, `${width}: the views "עמוד מול עמוד | שורה מול שורה" are there`);
  check(await vis(page.getByRole("toolbar", { name: "כלים" })) > 0, `${width}: the computer's toolbox is there`);
  check(await vis(page.getByRole("button", { name: "כלי העמוד" })) === 0, `${width}: no old "כלי העמוד" menu`);
  check(await vis(page.getByRole("region", { name: "הצעות קריאה לשורה" })) > 0, `${width}: line facing line has its column of reading suggestions`);
  await shot(page, `lines-${width}`);
  await page.getByRole("button", { name: "עמוד מול עמוד" }).filter({ visible: true }).first().click();
  await page.waitForTimeout(800);
  check(await vis(page.getByRole("toolbar", { name: "כלים" })) > 0, `${width}: page facing page keeps the toolbox`);
  await shot(page, `page-${width}`);
  await b.close();
}
process.exit(failed ? 1 : 0);
