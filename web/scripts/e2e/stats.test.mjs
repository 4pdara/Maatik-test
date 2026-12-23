// The statistics screen (the owner, 23.12.2026: "very crowded, lots of lines and captions"): the period at a
// glance, everything else closed until a click, and nothing lost. Against a mock engine with MOCK_BUSY=1.
//   node scripts/e2e/stats.test.mjs
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");
const BASE = process.env.BASE || "http://127.0.0.1:3102";
let failed = 0;
function check(ok, what) { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failed++; }
const num = (s) => Number(s.replace(/[^0-9]/g, ""));

const b = await chromium.launch();
async function open(user, password, width, height) {
  const p = await (await b.newContext({ viewport: { width, height } })).newPage();
  p.on("pageerror", (e) => check(false, `page error: ${e.message}`));
  await p.goto(`${BASE}/login`);
  if (await p.locator("input[name=username]").count()) {
    await p.fill("input[name=username]", user); await p.fill("input[name=password]", password);
    await p.getByRole("button", { name: "כניסה" }).click(); await p.locator("#mslist").waitFor();
  }
  await p.goto(`${BASE}/stats`); await ready(p);
  return p;
}
const ready = (p) => p.locator("main:not([aria-busy]) h1").waitFor();
const wide = (p) => p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const person = (p, name) => p.locator("section[aria-labelledby=people] details", { hasText: name });

for (const [width, height] of [[1440, 900], [390, 844]]) {
  const p = await open("owner", "secret-password-1", width, height), at = `at ${width}:`;
  const words = await p.locator("main").evaluate((m) => { const all = m.innerText.split(/\s+/).length, hidden = [...m.querySelectorAll(".sr-only")].reduce((n, x) => n + x.innerText.split(/\s+/).length, 0); return all - hidden; });
  check(words < 120, `${at} few words before a click (${words})`);
  check(await p.locator("main details[open]").count() === 0, `${at} the details are closed`);
  const total = num(await p.locator("main dd").first().innerText());
  const rows = await p.locator("section[aria-labelledby=people] summary > :nth-child(2)").allInnerTexts();
  check(rows.length === 3 && rows.reduce((n, x) => n + num(x), 0) === total, `${at} the people add up to the total (${total})`);
  const perDay = await p.locator("main > section table").first().locator("tbody tr td:nth-child(2)").allTextContents();
  check(perDay.reduce((n, x) => n + num(x), 0) === total, `${at} the days add up to the total`);
  check(await p.getByText("בלי פעילות בתקופה: יוסף אברהמי").isVisible(), `${at} who did not work is one line`);
  check(await wide(p) === 0, `${at} nothing wider than the screen`);
  await person(p, "בעל השירות").locator("summary").click();
  check(await person(p, "בעל השירות").getByText("אימוני מודל").isVisible(), `${at} a click on a person opens the trainings`);
  check(await person(p, "בעל השירות").getByText("שורות שתוקנו").isVisible(), `${at} and the corrections`);
  await p.locator("section[aria-labelledby=ai-title] summary").click();
  check(await p.getByText("השאלות האחרונות").isVisible(), `${at} a click on the AI opens the questions`);
  check(await wide(p) === 0, `${at} still nothing wider than the screen`);
  // By the keyboard's click the period is not brought ahead first: its answer came and was not shown (23.12.2026).
  for (const [i, days] of [90, 7, 30, 7, 90, 30, 7].entries()) {
    const link = p.getByRole("link", { name: `${days} ימים`, exact: true }), t = Date.now();
    if (i % 2) await link.click(); else await link.evaluate((a) => a.click());
    const shown = await p.locator(`section[aria-label="${days} הימים האחרונים"]`).waitFor({ timeout: 5000 }).then(() => true, () => false);
    check(shown, `${at} a click on ${days} days shows them (${Date.now() - t} ms)`);
    if (!shown) continue;
    const n = await p.locator("main > section .days").first().locator(".day").count();
    check(n === days || n === days + 1, `${at} ${days} days are ${n} columns`);
    check(await wide(p) === 0, `${at} ${days} days fit the screen`);
  }
  if (width > 1000) {
    await p.locator("main > section .day:has(.day-bar)").first().hover();
    check(await p.locator(".day-tip:visible").count() === 1, `${at} pointing at a day says its numbers`);
  }
}
const e = await open("moti", "secret-password-2", 1440, 900);
check(await e.getByRole("heading", { name: "בינה מלאכותית" }).count() === 0, "an editor sees no cost");
check(await e.getByText("דינה לוי").count() === 0, "an editor sees no one else");
check(await e.getByText("שורות שתוקנו").isVisible(), "an editor alone sees the details without a click");
await b.close();
console.log(failed ? `${failed} FAILED` : "all passed");
process.exit(failed ? 1 : 0);
