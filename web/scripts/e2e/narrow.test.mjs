// A computer window narrower than 1280 (a laptop with a scaled screen, a window not full width):
// the editor shows the design of today, the two views "עמוד מול עמוד | שורה מול שורה", and not the
// old "שורה | הדף והסריקה" switch (the owner, 23.12.2026: "זה חזר לעיצוב ישן"). At 1100 and 1279.
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");
const BASE = process.env.BASE || "http://127.0.0.1:3100";
let failed = 0;
const check = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failed++; };
for (const width of [1100, 1279]) {
  const b = await chromium.launch();
  const page = await (await b.newContext({ viewport: { width, height: 800 } })).newPage();
  await page.goto(`${BASE}/login`);
  await page.fill("input[name=username]", "owner");
  await page.fill("input[name=password]", "secret-password-1");
  await page.getByRole("button", { name: "כניסה" }).click();
  await page.waitForURL(`${BASE}/`);
  await page.evaluate(() => { localStorage.setItem("maatik-mode", "strip"); });
  await page.goto(`${BASE}/m/demo/p/1`, { waitUntil: "networkidle" });
  await page.locator("textarea").first().waitFor({ timeout: 15000 });
  await page.waitForTimeout(800);
  const old = await page.getByRole("group", { name: "תצוגה", exact: true }).locator("button:visible", { hasText: /^שורה$/ }).count();
  const views = await page.getByRole("button", { name: "שורה מול שורה" }).filter({ visible: true }).count();
  check(old === 0, `${width}: no old "שורה | הדף והסריקה" switch`);
  check(views > 0, `${width}: the views "עמוד מול עמוד | שורה מול שורה" are there`);
  await b.close();
}
process.exit(failed ? 1 : 0);
