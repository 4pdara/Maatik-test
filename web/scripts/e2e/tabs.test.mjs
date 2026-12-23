// Going from screen to screen at a person's pace (the owner, 23.12.2026: "the line, every time"):
// each answer of the engine takes 0.6 s, and every screen of the bar and under "more" must open
// without the loading screen, also when only half a second was spent on the one before. And what was
// changed must be asked for again. Against the mock engine on MOCK and the site on BASE.
//   node scripts/e2e/tabs.test.mjs
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = process.env.BASE || "http://127.0.0.1:3100";
const MOCK = process.env.MOCK || "http://127.0.0.1:8765";
let failed = 0;
function check(ok, what) {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) failed++;
}
const slow = (s) => fetch(`${MOCK}/mock/slow/${s}`);
const NAMES = { "/": "the list", "/stats": "the statistics", "/more": "more", "/models": "the models", "/users": "the users", "/dictionary": "the dictionary", "/account": "the account" };

async function run(width, height, label) {
  const b = await chromium.launch();
  const page = await (await b.newContext({ viewport: { width, height } })).newPage();
  page.setDefaultTimeout(12000);
  const errors = [], refreshed = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r) => { if (r.headers().rsc && (r.headers()["next-router-state-tree"] ?? "").includes("refetch")) refreshed.push(new URL(r.url()).pathname); });
  await page.goto(`${BASE}/login`);
  await page.fill("input[name=username]", "owner");
  await page.fill("input[name=password]", "secret-password-1");
  await page.getByRole("button", { name: "כניסה" }).click();
  await page.locator("#mslist").waitFor();
  await page.waitForTimeout(2500);

  const go = async (href, pause) => {
    await page.waitForTimeout(pause);
    const link = page.locator(`${["/", "/stats", "/more"].includes(href) ? "nav " : "a.mrow"}${["/", "/stats", "/more"].includes(href) ? "a" : ""}[href="${href}"]:visible`).first();
    const t = Date.now();
    await link.evaluate((e) => e.click());  // no pointer over it first
    await page.waitForFunction((path) => location.pathname === path && document.querySelector("main") && !document.querySelector("main[aria-busy]"), href, { polling: 10 });
    const ms = Date.now() - t;
    check(ms < 400, `${label}: ${NAMES[href]} opened after ${ms} ms (${pause} ms on the screen before)`);
  };
  await go("/stats", 0);
  // The router is made ready once, on the second screen (AheadReady).
  await page.waitForTimeout(2500);
  await go("/", 0);
  refreshed.length = 0;
  for (const pause of [1500, 500]) for (const h of ["/stats", "/more", "/", "/stats", "/"]) await go(h, pause);
  await go("/more", 500);
  for (const h of ["/models", "/users", "/dictionary", "/account"]) {
    await go(h, h === "/models" ? 1500 : 500);
    await go("/more", 500);
  }
  check(refreshed.length === 0, `${label}: nothing changed, so nothing was asked for again (${refreshed.join(" ")})`);

  // Something is changed: the list is shown at once, and asked for again.
  await page.evaluate(() => fetch("/api/engine/v1/dictionary/none", { method: "POST" }).then((r) => r.text()));
  await page.waitForTimeout(1200);
  await go("/", 0);
  await page.waitForTimeout(1500);
  check(refreshed.join() === "/", `${label}: after a change the list was asked for again (${refreshed.join(" ")})`);
  await go("/stats", 1000);
  check(errors.length === 0, `${label}: no script errors ${errors.join(" | ")}`);
  await b.close();
}

await slow(0.6);
await Promise.all([run(1440, 900, "1440"), run(390, 844, "390")]);
await slow(0);
if (failed) { console.log(`${failed} failed`); process.exit(1); }
console.log("all passed");
