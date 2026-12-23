// Speed of the screens (22.12.2026: the home page asked the engine once per manuscript, 76 requests,
// and a click showed nothing until the engine answered). Against the mock engine on MOCK, slowed
// down, and the site on BASE, at 1440 and 390:
//   - the home page asks for the manuscripts once, and for no manuscript's pages;
//   - a click shows the loading screen at once, then the screen itself;
//   - a request that the engine never answers is asked a second time.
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
    // The loading screen, or the screen itself when it was brought ahead.
    const loading = page.getByRole("status").filter({ hasText: text });
    const first = await Promise.any([loading.waitFor({ timeout: 5000 }).then(() => "the loading screen"), ready.waitFor({ timeout: 5000 }).then(() => "the screen itself")]).catch(() => "nothing");
    const ms = Date.now() - t;
    check(ms < 1000, `${label}: ${what}: ${first} came after ${ms} ms, with the engine taking 2 s`);
    const wide = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    check(!wide, `${label}: ${what}: no sideways scrolling`);
    await shot(name);
    await ready.waitFor({ timeout: 15000 });
    check(!(await page.locator(".loadline").count()), `${label}: ${what}: the screen itself came`);
  };
  await click("a manuscript", page.locator("#mslist a.mscard-link").first(), "טוען את כתב היד", page.getByRole("link", { name: /המשך הגהה/ }), "loading-manuscript");
  await click("the editor", page.getByRole("link", { name: /המשך הגהה/ }), "טוען את העמוד", page.locator("textarea, input[type=text]").first(), "loading-editor");
  // The text and the scan are asked for before what can wait, and the next page's scan is brought ahead.
  // Pages 3 and 4: the browser already keeps the scans of the ones opened above.
  await slow(0);
  await page.goto(`${BASE}/m/demo/p/3`, { waitUntil: "networkidle" });
  await page.waitForTimeout(2500);
  const order = (await (await fetch(`${MOCK}/mock/asked`)).json()).map((p) => p.split("?")[0]);
  const at = (end) => order.findIndex((p) => p.endsWith(end));
  check(at("/pages/3") >= 0 && at("/pages/3/image") >= 0, `${label}: the editor asked for the text and the scan`);
  for (const later of ["/pages/3/writer-guess", "/pages/3/review", "/training"])
    check(at(later) > at("/pages/3") && at(later) > -1, `${label}: ${later} was asked after the text`);
  check(at("/pages/3/writer-guess") > at("/pages/3/image"), `${label}: the writer's guess was asked after the scan`);
  const asksOf = async () => (await (await fetch(`${MOCK}/mock/asked`)).json()).filter((p) => p.endsWith("/pages/3/writer-guess?ask=true")).length;
  check(await asksOf() === 0, `${label}: opening a page does not make a new guess of its writer`);
  check(at("/pages/4/image") > at("/pages/3/image"), `${label}: the light copy of the next page's scan was brought ahead`);
  if (width > 1000) {
    // A request the engine never answers is asked again, by the browser's calls and by a screen.
    const timed = (path) => page.evaluate(async (p) => { const t = performance.now(); const r = await fetch(p); await r.text(); return [r.status, performance.now() - t]; }, path);
    const stuck = async (what, end, path) => {
      await fetch(`${MOCK}/mock/stuck${end}`);
      const [code, ms] = await timed(path);
      check(code === 200 && ms > 4500 && ms < 9000, `${label}: ${what} that was never answered came after ${Math.round(ms)} ms`);
    };
    await stuck("a page's text", "/pages/2", "/api/engine/v1/manuscripts/demo/pages/2");
    await stuck("a screen", "/demo/pages", "/m/demo");
  }
  await click("back to the list", page.locator('nav a[href="/"]:visible').first(), "טוען את כתבי היד", page.locator("#mslist"), "loading-home");

  // A click that meets a screen still on its way ahead: the thin line says that it was heard.
  await slow(0);
  await page.goto(`${BASE}/m/demo/p/3`);
  await page.locator("textarea, input[type=text]").first().waitFor();
  await slow(3);
  const going = page.waitForRequest((r) => r.url().includes("/stats"));
  await going;
  await page.waitForTimeout(200);
  await page.locator('nav a[href="/stats"]:visible').first().click();
  check(await page.locator(".loadline").first().waitFor({ timeout: 700 }).then(() => true, () => false), `${label}: a click on a screen still on its way shows the line`);
  await page.getByText("זמן עבודה").or(page.locator("main:not([aria-busy]) h1")).first().waitFor({ timeout: 15000 });

  check(errors.length === 0, `${label}: no script errors ${errors.join(" | ")}`);
  await slow(0);
  await b.close();
}

await run(1440, 900, "1440");
await run(390, 844, "390");
if (failed) { console.log(`${failed} failed`); process.exit(1); }
console.log("all passed");
