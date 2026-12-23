// Speed of the screens (22.12.2026: the home page asked the engine once per manuscript, 76 requests,
// and a click showed nothing until the engine answered). Against the mock engine on MOCK, slowed
// down, and the site on BASE, at 1440 and 390:
//   - the home page asks for the manuscripts once, and for no manuscript's pages;
//   - a click shows the loading screen at once, then the screen itself.
//   node scripts/e2e/loading.test.mjs [folder for screenshots]
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = process.env.BASE || "http://127.0.0.1:3100";
const MOCK = process.env.MOCK || "http://127.0.0.1:8765";
const SHOTS = process.argv[2];
if (SHOTS) mkdirSync(SHOTS, { recursive: true });
let failed = 0;
function check(ok, what) {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) failed++;
}
const slow = (s) => fetch(`${MOCK}/mock/slow/${s}`);

async function run(width, height, label) {
  const b = await chromium.launch();
  const page = await (await b.newContext({ viewport: { width, height }, deviceScaleFactor: SHOTS ? 2 : 1 })).newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const shot = (name) => (SHOTS ? page.screenshot({ path: `${SHOTS}/${name}-${label}.png` }) : null);
  await slow(0);
  await page.goto(`${BASE}/login`);
  await page.fill("input[name=username]", "owner");
  await page.fill("input[name=password]", "secret-password-1");
  await page.getByRole("button", { name: "כניסה" }).click();
  await page.locator("#mslist").waitFor();

  await slow(0);
  await page.goto(`${BASE}/`, { waitUntil: "networkidle" });
  const asked = await (await fetch(`${MOCK}/mock/asked`)).json();
  check(asked.filter((p) => p.startsWith("/v1/manuscripts?")).length === 1, `${label}: the home page asks for the list once`);
  check(!asked.some((p) => /\/pages$/.test(p)), `${label}: and for no manuscript's pages`);
  check(await page.getByText("1 / 16 שורות").isVisible(), `${label}: the card shows the lines approved`);
  await shot("home");

  const click = async (what, link, text, ready, name) => {
    await slow(2);
    const t = Date.now();
    await link.click();
    await page.getByRole("status").filter({ hasText: text }).waitFor({ timeout: 1500 }).catch(() => {});
    const ms = Date.now() - t;
    check(ms < 1000, `${label}: ${what}: the loading screen came after ${ms} ms, with the engine taking 2 s`);
    const wide = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    check(!wide, `${label}: ${what}: no sideways scrolling`);
    await shot(name);
    await ready.waitFor({ timeout: 15000 });
    check(!(await page.locator(".loadline").count()), `${label}: ${what}: the screen itself came`);
  };
  await click("a manuscript", page.locator("#mslist a.mscard-link").first(), "טוען את כתב היד", page.getByRole("link", { name: /המשך הגהה/ }), "loading-manuscript");
  await click("the editor", page.getByRole("link", { name: /המשך הגהה/ }), "טוען את העמוד", page.locator("textarea, input[type=text]").first(), "loading-editor");
  await click("back to the list", page.locator('nav a[href="/"]:visible').first(), "טוען את כתבי היד", page.locator("#mslist"), "loading-home");

  check(errors.length === 0, `${label}: no script errors ${errors.join(" | ")}`);
  await slow(0);
  await b.close();
}

await run(1440, 900, "1440");
await run(390, 844, "390");
if (failed) { console.log(`${failed} failed`); process.exit(1); }
console.log("all passed");
