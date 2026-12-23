// The first entry after a break (the owner, 22.12.2026): the list of manuscripts as it was the last
// time is shown at once while the servers wake, and the present one takes its place. And it must not
// show anyone what they may not see: gone on signing out, and when the session is no longer valid.
// Against the mock engine on MOCK (slowed down) and the site on BASE, at 1440 and 390. The site must
// run with MAATIK_REQUIRE_PASSWORD=1, as it does on Modal: only a signed-in person's list is kept.
//   node scripts/e2e/kept.test.mjs [folder for screenshots]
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
  const ctx = await b.newContext({ viewport: { width, height }, deviceScaleFactor: SHOTS ? 2 : 1 });
  const errors = [];
  const open = async () => { const p = await ctx.newPage(); p.setDefaultTimeout(15000); p.on("pageerror", (e) => errors.push(e.message)); return p; };
  let page = await open();
  await slow(0);
  await page.goto(`${BASE}/login`);
  await page.fill("input[name=username]", "owner");
  await page.fill("input[name=password]", "secret-password-1");
  await page.getByRole("button", { name: "כניסה" }).click();
  await page.locator("#mslist").waitFor();
  const kept = () => page.evaluate(async () => { const c = await caches.match("/"); return c ? (await c.text()).includes("mslist") : false; });
  const until = async (want) => { for (let i = 0; i < 50 && (await kept()) !== want; i++) await page.waitForTimeout(100); return (await kept()) === want; };
  await page.evaluate(() => navigator.serviceWorker.ready.then(() => new Promise((ok) => setTimeout(ok, 500))));
  await page.goto(`${BASE}/`);
  check(await until(true), `${label}: the list is kept for the next time`);

  // The next entry, five minutes later by the clock, with the servers asleep.
  const entry = async () => {
    await page.close();
    page = await open();
    await page.addInitScript(() => { const now = Date.now.bind(Date); Date.now = () => now() + 300_000; });
    const t = Date.now();
    await page.goto(`${BASE}/`, { waitUntil: "commit" });
    await page.locator("#mslist").waitFor();
    return Date.now() - t;
  };
  await slow(6);
  const ms = await entry();
  check(ms < 2500, `${label}: the list came after ${ms} ms, with the engine taking 6 s`);
  let note = page.getByText("זו הרשימה מהפעם הקודמת");
  check(await note.waitFor({ timeout: 4000 }).then(() => true, () => false), `${label}: it says that this is the list from the last time`);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/kept-${label}.png` });
  const top = () => page.locator("#mslist").evaluate((e) => Math.round(e.getBoundingClientRect().top));
  const before = await top();
  check(!(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)), `${label}: no sideways scrolling`);
  await note.waitFor({ state: "detached", timeout: 20000 });
  check(await page.locator("#mslist").isVisible(), `${label}: then the present list took its place, and the note went`);
  check((await top()) === before, `${label}: the list did not move`);

  // Again and again: the present list once arrived and was not shown in 7 of 59 entries (useNudge).
  let stayed = 0;
  for (let i = 0; i < 4; i++) {
    await slow(2.4);
    await entry();
    note = page.getByText("זו הרשימה מהפעם הקודמת");
    await note.waitFor({ timeout: 4000 }).catch(() => {});
    if (!(await note.waitFor({ state: "detached", timeout: 6000 }).then(() => true, () => false))) stayed++;
    await slow(0);
  }
  check(stayed === 0, `${label}: the old list stayed in ${stayed} of 4 more entries`);

  // The session is no longer valid: the login page, and the copy goes.
  await slow(0);
  const cookies = await ctx.cookies();
  await ctx.clearCookies();
  await entry().catch(() => {});
  await page.locator("input[name=password]").waitFor();
  check(await until(false), `${label}: without a session there is the login page, and no copy is left`);

  // Signing out.
  await ctx.addCookies(cookies);
  await page.goto(`${BASE}/`);
  check(await until(true), `${label}: signed in again, kept again`);
  await page.goto(`${BASE}/more`);
  await page.getByRole("button", { name: "יציאה" }).click();
  await page.locator("input[name=password]").waitFor();
  check(!(await kept()), `${label}: signing out deletes the copy`);
  check(errors.length === 0, `${label}: no script errors ${errors.join(" | ")}`);
  await b.close();
}

await run(1440, 900, "1440");
await run(390, 844, "390");
if (failed) { console.log(`${failed} failed`); process.exit(1); }
console.log("all passed");
