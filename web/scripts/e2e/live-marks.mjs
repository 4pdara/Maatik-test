// The test site's real reviewed page (MOCK_REAL, from .github/scripts/live_marks.py) in this
// commit's editor, at 1440 and 390: how many marks of each source show, in the list and on the
// scan. Prints numbers only (the log is public), no text and no screenshots. Exits 1 when the
// page has changes that went in and none is highlighted.
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = process.env.BASE || "http://127.0.0.1:3100";
const page0 = JSON.parse(readFileSync(`${process.env.MOCK_REAL || process.env.RUNNER_TEMP + "/live"}/page.json`, "utf8"));
const fixes = page0.lines.reduce((n, l) => n + (l.ai_fixes ?? []).filter((f) => f.to && !String(f.kind).startsWith("signature")).length, 0);
let failed = 0;

async function run(width, height, label) {
  const b = await chromium.launch();
  const page = await (await b.newContext({ viewport: { width, height } })).newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e).slice(0, 120)));
  await page.goto(`${BASE}/login`);
  await page.fill("input[name=username]", "owner");
  await page.fill("input[name=password]", "secret-password-1");
  await page.getByRole("button", { name: "כניסה" }).click();
  await page.waitForURL(`${BASE}/`);
  const count = () => page.evaluate(() => {
    const n = (s) => document.querySelectorAll(s).length;
    const key = document.querySelector('[aria-label="מקרא הסימונים"]')?.textContent ?? "";
    return { rows: n("[data-id]"), ai_applied: n(".ai-applied"), code_applied: n(".code-applied"), ai_offer: n(".doubt-ai"),
             ai_doubt: n(".doubt-aiq"), code_doubt: n(".doubt-code"), engine_check: n(".doubt-word"), engine_high: n(".doubt-high"),
             field_applied: n(".fmark-applied, .fmark-codeapplied"), scan_applied: n(".wbox-applied, .wbox-codeapplied"),
             key_labels: ["הצעה של ה-AI", "ספק של ה-AI", "ספק של בדיקת קוד", "ה-AI שינה", "בדיקת קוד שינתה", "המנוע: כנראה שגוי", "המנוע: כדאי לבדוק"].filter((t) => key.includes(t)).length };
  });
  // The list of lines beside the scan (the layout that shows every line's text).
  await page.evaluate(() => { localStorage.setItem("maatik-mode", "side"); localStorage.setItem("maatik-side-view", "lines"); });
  await page.goto(`${BASE}/m/demo/p/1`, { waitUntil: "networkidle" });
  await page.locator("textarea").first().waitFor({ timeout: 15000 });
  await page.waitForTimeout(1200);
  const list = await count();
  // The whole scan beside it, with the active line's marks on the scan.
  await page.evaluate(() => { localStorage.setItem("maatik-side-view", "page"); });
  await page.reload({ waitUntil: "networkidle" });
  await page.waitForTimeout(1200);
  const scan = await count();
  console.log(JSON.stringify({ label, fixes_on_page: fixes, list, scan, script_errors: errors.length }));
  if (fixes > 0 && list.ai_applied + list.code_applied + list.field_applied === 0) { console.log(`FAIL ${label}: no change highlighted`); failed++; }
  if (errors.length) { console.log(`FAIL ${label}: script errors`); failed++; }
  await b.close();
}

await run(1440, 900, "1440");
await run(390, 844, "390");
process.exit(failed ? 1 : 0);
