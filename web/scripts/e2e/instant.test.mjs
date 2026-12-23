// "Every click opens at once" (the owner, 22.12.2026): screens and pages beside the one on the
// screen are brought ahead. After things settle, every answer is held back by 2 seconds and the
// click must show the screen without waiting; and what is shown early must never cost a correction:
//   - a page changed elsewhere meanwhile is replaced by its new text;
//   - an edit made on a page is there on coming back, and is saved once, on the right revision;
//   - unsaved changes kept in the browser are not thrown away because of an older copy.
// The pages' texts are kept here (each page its own), over the mock engine and the site on BASE.
//   node scripts/e2e/instant.test.mjs
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = process.env.BASE || "http://127.0.0.1:3100";
let failed = 0;
function check(ok, what) {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) failed++;
}

async function run(width, height, label) {
  const b = await chromium.launch();
  const page = await (await b.newContext({ viewport: { width, height } })).newPage();
  page.setDefaultTimeout(12000);
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  let hold = 0;
  const store = {}, puts = [];
  const t0 = Date.now();
  await page.route("**/*", async (route) => {
    const req = route.request(), url = new URL(req.url());
    if (url.pathname.startsWith("/_next/static")) return route.continue();
    if (hold) await new Promise((ok) => setTimeout(ok, hold));
    const m = url.pathname.match(/^\/api\/engine\/v1\/manuscripts\/demo\/pages\/(\d+)$/);
    if (!m) return route.continue().catch(() => {});
    const n = m[1];
    if (!store[n]) {
      const p = await (await route.fetch({ method: "GET", postData: undefined })).json();
      p.revision = 3; p.doubt = undefined;
      p.lines.forEach((l, i) => { l.text = `עמוד ${n} שורה ${i + 1}`; l.status = "pending"; });
      store[n] = p;
    }
    if (req.method() === "PUT") {
      const body = JSON.parse(req.postData());
      const ok = body.revision === store[n].revision;
      puts.push({ n, ok });
      if (!ok) return route.fulfill({ status: 409, json: { detail: "conflict" } });
      store[n] = { ...body, revision: body.revision + 1 };
      return route.fulfill({ json: { revision: store[n].revision } });
    }
    return route.fulfill({ json: store[n] }).catch(() => {});
  });
  const has = (t) => page.waitForFunction((t) => document.body.innerText.includes(t) || [...document.querySelectorAll("textarea")].some((x) => x.value.includes(t)), t, { polling: 20 });
  // Until nothing was asked or answered for a second and a half.
  const open = new Set(); let last = Date.now();
  page.on("request", (r) => { open.add(r); last = Date.now(); });
  for (const ev of ["requestfinished", "requestfailed"]) page.on(ev, (r) => { open.delete(r); last = Date.now(); });
  // What a full load of a page cut off is never reported as finished.
  const load = (path) => { open.clear(); return page.goto(`${BASE}${path}`); };
  // A picture cut off by leaving its page may never be reported either: nothing here takes 2.6 s.
  const asked = new Map(); page.on("request", (r) => asked.set(r, Date.now()));
  const busy = () => [...open].some((r) => Date.now() - asked.get(r) < 2600) || Date.now() - last < 1500;
  const settle = async () => { await page.waitForTimeout(300); for (let i = 0; i < 60 && busy(); i++) await page.waitForTimeout(100); };
  const quick = async (what, link, shown) => {
    await settle();
    hold = 2000;
    const t = Date.now();
    await link.evaluate((e) => e.click());  // no pointer over it first: only what was brought ahead counts
    await shown();
    const ms = Date.now() - t;
    check(ms < 700, `${label}: ${what} opened after ${ms} ms, with every answer held back 2 s`);
    hold = 0;
  };
  const to = (n) => page.locator(`a[href="/m/demo/p/${n}"]`).first();

  await page.goto(`${BASE}/login`);
  await page.fill("input[name=username]", "owner");
  await page.fill("input[name=password]", "secret-password-1");
  await page.getByRole("button", { name: "כניסה" }).click();
  await page.locator("#mslist").waitFor();
  await load("/m/demo/p/1");
  await has("עמוד 1 שורה 1");
  await quick("the next page", to(2), () => has("עמוד 2 שורה 1"));
  await quick("the page after it", to(3), () => has("עמוד 3 שורה 1"));

  // Changed elsewhere after it was brought ahead: the new text replaces the early one.
  await settle();
  store[2] = { ...store[2], revision: 9, lines: store[2].lines.map((l) => ({ ...l, text: `${l.text} חדש` })) };
  await to(2).evaluate((e) => e.click());
  await has("עמוד 2 שורה 1 חדש");
  check(true, `${label}: a page changed elsewhere shows its new text`);

  // An edit on it, then away before anything else, and back.
  await settle();
  const field = page.locator("textarea").first();
  await field.fill("תיקון שלי בעמוד שתיים");
  await page.waitForTimeout(1500);
  check(store[2].lines.some((l) => l.text === "תיקון שלי בעמוד שתיים") && puts.every((p) => p.ok), `${label}: the edit was saved with no conflict`);
  await quick("the page before", to(1), () => has("עמוד 1 שורה 1"));
  await quick("the edited page again", to(2), () => has("תיקון שלי בעמוד שתיים"));
  await field.fill("תיקון שני");
  await page.waitForTimeout(1500);
  check(store[2].lines.some((l) => l.text === "תיקון שני") && puts.length === 2 && puts.every((p) => p.ok), `${label}: a second edit was saved too (${JSON.stringify(puts)})`);

  // Unsaved changes in the browser belong to the engine's present revision, not to a kept copy.
  await to(3).evaluate((e) => e.click());
  await has("עמוד 3 שורה 1");
  await settle();
  store[2] = { ...store[2], revision: 20 };
  await page.evaluate((lines) => localStorage.setItem("maatik-draft-demo-2", JSON.stringify({ revision: 20, lines })),
    store[2].lines.map((l, i) => (i ? l : { ...l, text: "טיוטה שלא נשמרה" })));
  await to(2).evaluate((e) => e.click());
  await has("טיוטה שלא נשמרה");
  await page.waitForTimeout(1500);
  check(store[2].lines[0].text === "טיוטה שלא נשמרה" && store[2].revision === 21, `${label}: unsaved changes were brought back and saved`);

  const list = page.getByRole("link", { name: /המשך הגהה/ }).first();
  await quick("back to the manuscript", page.locator('a[href="/m/demo"]').first(), () => list.waitFor({ state: "attached" }));
  await quick("back to the list", page.locator('a[href="/"]').first(), () => page.locator("#mslist").waitFor());

  // The bar's screens: the statistics and "more".
  await quick("the statistics", page.locator('nav a[href="/stats"]:visible').first(), () => page.getByRole("heading", { name: "סטטיסטיקה" }).and(page.locator("main:not([aria-busy]) h1")).waitFor());
  await quick("more", page.locator('nav a[href="/more"]:visible').first(), () => page.locator('main form[action="/api/logout"]').waitFor());

  // The screen the tab was opened on is kept too: the list, a manuscript, and back.
  await load("/");
  await settle();
  await page.locator('#mslist a[href="/m/demo"]').first().evaluate((e) => e.click());
  await list.waitFor({ state: "attached" });
  await quick("back to the list the tab was opened on", page.locator('a[href="/"]').first(), () => page.locator("#mslist").waitFor());
  console.log(`     ${label}: ${Math.round((Date.now() - t0) / 1000)} s`);
  check(errors.length === 0, `${label}: no script errors ${errors.join(" | ")}`);
  await b.close();
}

await Promise.all([run(1440, 900, "1440"), run(390, 844, "390")]);
if (failed) { console.log(`${failed} failed`); process.exit(1); }
console.log("all passed");
