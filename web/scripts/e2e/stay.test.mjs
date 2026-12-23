// The owner's conditions (23.12.2026: "every entry to the statistics takes a few seconds"): the site's
// answers take 0.6 s on the way, the engine answers one request at a time, 0.35 s each, and each
// screen is looked at for a while, so that opening the next one asks for a fresh copy. That must
// not make the router forget the screens it keeps (lib/kept-screens.ts): every click opens at once,
// and what is shown is then brought up to date. Against the mock engine on MOCK and the site on BASE.
//   node scripts/e2e/stay.test.mjs
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = process.env.BASE || "http://127.0.0.1:3100";
const MOCK = process.env.MOCK || "http://127.0.0.1:8765";
const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));
let failed = 0;
function check(ok, what) {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) failed++;
}

const b = await chromium.launch();
const page = await (await b.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
const errors = [], refreshed = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("request", (r) => { if (r.headers().rsc && (r.headers()["next-router-state-tree"] ?? "").includes("refetch")) refreshed.push(new URL(r.url()).pathname); });
await page.clock.install();
await page.route((u) => !u.pathname.startsWith("/_next/static"), async (r) => { await wait(600); await r.continue().catch(() => {}); });
await page.goto(`${BASE}/login`);
await page.fill("input[name=username]", "owner");
await page.fill("input[name=password]", "secret-password-1");
await page.getByRole("button", { name: "כניסה" }).click();
await page.locator("#mslist").waitFor();
await fetch(`${MOCK}/mock/queue/0.35`);
await wait(4000);

// [how long the clock says the screen was looked at, and how long it really was]
for (const [stay, real] of [[0, 1500], [70, 1500], [70, 3000], [20, 1000], [400, 400]]) {
  for (const href of ["/stats", "/", "/stats", "/more"]) {
    await wait(real);
    if (stay) await page.clock.fastForward(stay * 1000);
    await wait(100);
    const t = Date.now();
    await page.locator(`nav a[href="${href}"]:visible`).first().evaluate((e) => e.click());
    await page.waitForFunction((p) => location.pathname === p && document.querySelector("main") && !document.querySelector("main[aria-busy]"), href, { polling: 20, timeout: 15000 });
    const ms = Date.now() - t;
    check(ms < 400, `${href} opened after ${ms} ms (${stay} s on the screen before, ${real} ms to get ready)`);
  }
}
check(["/", "/stats"].every((p) => refreshed.includes(p)), "the screens that were old were asked for again");
check(errors.length === 0, `no script errors ${errors.join(" | ")}`);
await fetch(`${MOCK}/mock/queue/0`);
await b.close();
if (failed) { console.log(`${failed} failed`); process.exit(1); }
console.log("all passed");
