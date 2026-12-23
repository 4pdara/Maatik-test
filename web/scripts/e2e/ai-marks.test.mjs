// The AI check's marks in the editor (the owner, 22.12.2026: "צריך שיהיה הזרחה של המילים האלו"):
// a doubt not decided yet in amber, an offer not decided yet dashed, a correction that went in with a
// soft highlight whose hover says what was there and why, a crossed-out word with a strike, and the
// words nobody touched plain. Against the mock engine run with MOCK_REVIEW=1, at 1440 and 390, with
// screenshots in SHOTS (default /tmp/ai-marks). Exits 1 on the first failure.
//   MOCK_REVIEW=1 python scripts/e2e/mock_engine.py &  node scripts/e2e/ai-marks.test.mjs   (without MOCK_SUSPECT)
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = process.env.BASE || "http://127.0.0.1:3100";
const SHOTS = process.env.SHOTS || "/tmp/ai-marks";
mkdirSync(SHOTS, { recursive: true });
let failed = 0;
// The synthetic page's screenshots also go to the log as JPEG base64 (synthetic text only, never a
// real manuscript), so they can be looked at where the artifact cannot be downloaded.
async function logShot(page, name) {
  const buf = await page.screenshot({ type: "jpeg", quality: 55, fullPage: false });
  console.log(`SHOT-BEGIN ${name}`);
  console.log(buf.toString("base64"));
  console.log(`SHOT-END ${name}`);
}
function check(ok, what) {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) failed++;
}

const L3 = "l_000000000002"; // "לומר כל נדרי ..." (an offer, a doubt, a split taken)
const L4 = "l_000000000003"; // "וסלחת לעוננו ולחטאתנו" (a crossed-out word taken, the AI's own doubt)
const L2 = "l_000000000001"; // approved: a code check's doubt (צריך) and a code check's change taken (לב"ה)

async function run(width, height, label) {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width, height } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(`${BASE}/login`);
  await page.fill("input[name=username]", "owner");
  await page.fill("input[name=password]", "secret-password-1");
  await page.getByRole("button", { name: "כניסה" }).click();
  await page.waitForURL(`${BASE}/`);
  await page.evaluate(() => { localStorage.setItem("maatik-mode", "side"); localStorage.setItem("maatik-side-view", "lines"); });
  await page.goto(`${BASE}/m/demo/p/1`, { waitUntil: "networkidle" });
  await page.locator("textarea").first().waitFor({ timeout: 15000 });
  await page.waitForTimeout(800);

  const row = (id) => page.locator(`[data-id="${id}"]`).first();
  // The editor opens on the first line not approved (line 3 here), shown as the field: open line 1
  // first, so lines 3 and 4 show as text in the list.
  await row("l_000000000000").locator("button").first().click();
  await page.waitForTimeout(500);
  // what the page holds, for a failure's log
  const seen = await page.evaluate(() => ({ rows: document.querySelectorAll("[data-id]").length,
    aiq: document.querySelectorAll(".doubt-aiq").length, ai: document.querySelectorAll(".doubt-ai").length,
    applied: document.querySelectorAll(".ai-applied").length, erased: document.querySelectorAll(".tmark-erased").length,
    title: document.title, h1: document.querySelector("h1")?.textContent ?? "" }));
  console.log(`${label}: ${JSON.stringify(seen)}`);
  // Line 3 in the list: the doubt amber, the offer dashed, the split that went in highlighted.
  const r3 = row(L3);
  await r3.scrollIntoViewIfNeeded().catch(() => {});
  // 23.12.2026: each source in its own shape, with a hover that says who marked it.
  const doubt = r3.locator(".doubt-code");
  const dt = await doubt.first().getAttribute("title").catch(() => null);
  check(await doubt.count() > 0 && (await doubt.first().innerText()).includes("יאמרו"), `${label}: the AI's offer a code check held back is double-lined (יאמרו)`);
  check(!!dt && dt.includes("בדיקת קוד עצרה") && dt.includes("יאמר"), `${label}: its hover says a code check held the AI back (${dt})`);
  // 23.12.2026: the AI's offers went in by themselves (שנדרו -> שנדרי, blue frame); on an approved
  // line an offer stays an offer, dashed, with what the AI reads there above the word.
  const auto = r3.locator(".ai-applied", { hasText: "שנדרי" });
  const autoTitle = await auto.first().getAttribute("title").catch(() => null);
  check(await auto.count() > 0 && !!autoTitle && autoTitle.includes("שנדרו"), `${label}: the AI's offer went in by itself, framed, its hover says what was there (${autoTitle})`);
  const offer = row(L2).locator(".doubt-ai");
  check(await offer.count() > 0 && (await offer.first().innerText()).includes("רמזה"), `${label}: on an approved line the AI's offer waits, dashed (רמזה)`);
  const above = await row(L2).locator("rt.ai-to").allInnerTexts().catch(() => []);
  check(above.includes("רמז"), `${label}: what the AI reads there shows above the word (${above.join(", ")})`);
  const took = r3.locator(".ai-applied", { hasText: "ואחר כך" });
  const title = await took.first().getAttribute("title").catch(() => null);
  check(await took.count() > 0 && (await took.first().innerText()).includes("ואחר כך"), `${label}: the correction that went in is highlighted (ואחר כך)`);
  check(!!title && title.includes("ואחרכך") && title.includes("רווח ברור"), `${label}: its hover says what was there and why (${title})`);
  // Words nobody touched: no mark around them.
  const plain = await r3.evaluate((el) => {
    const marked = [...el.querySelectorAll(".doubt-aiq, .doubt-ai, .doubt-code, .ai-applied, .code-applied, .doubt-word, .doubt-high")].map((x) => x.textContent).join(" ");
    const words = marked.split(/\s+/);
    return !words.includes("נדרי") && !words.includes("לומר");
  });
  check(plain, `${label}: words nobody touched stay plain`);
  // Line 4: the crossed-out word stays in the text, struck, and highlighted as the AI's change.
  const r4 = row(L4);
  const struck = r4.locator(".tmark-erased");
  check(await struck.count() > 0 && (await struck.first().innerText()).includes("לעוננו"), `${label}: the crossed-out word stays with a strike (לעוננו)`);
  check(await r4.locator(".ai-applied").count() > 0, `${label}: the strike is shown as the AI's change`);
  const aiq = r4.locator(".doubt-aiq");
  const aqt = await aiq.first().getAttribute("title").catch(() => null);
  check(await aiq.count() > 0 && (await aiq.first().innerText()).includes("ולחטאתנו") && !!aqt && aqt.includes("ספק של ה-AI"),
        `${label}: the AI's own doubt is amber and dashed, its hover says so (${aqt})`);
  // Line 2, approved: what the AI check still offers there shows too, and a code check's change.
  const r2 = row(L2);
  const cd = r2.locator(".doubt-code");
  check(await cd.count() > 0 && (await cd.first().innerText()).includes("צריך"), `${label}: on an approved line, a code check's doubt shows (צריך)`);
  const ca = r2.locator(".code-applied");
  const cat = await ca.first().getAttribute("title").catch(() => null);
  check(await ca.count() > 0 && !!cat && cat.includes("בדיקת קוד שינתה") && cat.includes("לבה"), `${label}: a code check's change is highlighted, its hover says so (${cat})`);
  // The key above the list: each kind on the page with who marked it.
  const key = await page.locator('[aria-label="מקרא הסימונים"]').first().innerText({ timeout: 4000 }).catch(() => "");
  check(["הצעה של ה-AI", "ספק של ה-AI", "ספק של בדיקת קוד", "ה-AI שינה", "בדיקת קוד שינתה"].every((t) => key.includes(t)), `${label}: the key names every source (${key.replace(/\s+/g, " ")})`);
  await page.screenshot({ path: `${SHOTS}/list-${label}.png`, fullPage: false });
  await logShot(page, `list-${label}`);
  // The switch for the engine's own marks (23.12.2026, "להוסיף מתג"): off hides them, the AI's and
  // the code checks' stay; kept after a reload; on again shows them.
  const engineWord = () => row(L3).locator(".doubt-word");
  check(await engineWord().count() > 0 && (await engineWord().first().innerText()).includes("ולהתיר"), `${label}: the engine's own doubt shows (ולהתיר)`);
  const sw = page.getByRole("switch", { name: "סימוני המנוע" }).first();
  check(await sw.getAttribute("aria-checked").catch(() => null) === "true", `${label}: the engine's marks switch is there, on`);
  await sw.click();
  await page.waitForTimeout(300);
  check(await engineWord().count() === 0 && await row(L3).locator(".ai-applied").count() > 0 && await row(L3).locator(".doubt-code").count() > 0,
        `${label}: switched off, the engine's mark is gone and the AI's and the code check's stay`);
  await page.screenshot({ path: `${SHOTS}/engine-off-${label}.png`, fullPage: false });
  await page.reload({ waitUntil: "networkidle" });
  await page.locator("textarea").first().waitFor({ timeout: 15000 });
  await row("l_000000000000").locator("button").first().click();
  await page.waitForTimeout(500);
  check(await engineWord().count() === 0, `${label}: still off after a reload`);
  await page.getByRole("switch", { name: "סימוני המנוע" }).first().click();
  await page.waitForTimeout(300);
  check(await engineWord().count() > 0, `${label}: switched on again, the engine's mark is back`);


  // The line in the field: the same marks behind the text, and under it what the AI changed.
  await r3.locator("button").first().click();
  await page.waitForTimeout(500);
  const under = page.locator('[aria-label="מה בדיקת ה-AI ובדיקות הקוד שינו בשורה"]').first();
  const underText = await under.innerText({ timeout: 4000 }).catch(() => "");
  check(underText.includes("ואחר כך") && underText.includes("ואחרכך"), `${label}: under the field, what the AI changed and what was there`);
  check(await page.locator(".fmark-code").count() > 0, `${label}: the code check's doubt is double-lined in the field too`);
  check(await page.locator(".fmark-applied").count() > 0, `${label}: the change that went in is highlighted in the field too`);
  await page.screenshot({ path: `${SHOTS}/field-${label}.png`, fullPage: false });
  await logShot(page, `field-${label}`);

  // At the word in the field (23.12.2026): under the field, the code check's doubt with what it reads
  // there; a tap on a doubtful word opens a box to take or turn it down; a tap on a word the AI
  // changed opens a box to take it back, and the change can be undone there.
  const strip = page.locator('[aria-label="ספקות ותיקונים שה-AI מציע לשורה"]').first();
  check((await strip.innerText({ timeout: 4000 }).catch(() => "")).includes("יאמר"), `${label}: under the field, what the code check reads at the doubtful word (יאמר)`);
  const tapAt = async (word) => {
    const mk = page.locator("[data-mk]", { hasText: word }).first();
    const bb = await mk.boundingBox();
    if (!bb) return false;
    await page.mouse.click(bb.x + bb.width / 2, bb.y + bb.height / 2);
    await page.waitForTimeout(300);
    return true;
  };
  await tapAt("יאמרו");
  const pop1 = page.getByRole("dialog", { name: "תיקון של ה-AI למילה" });
  check(await pop1.count() > 0 && (await pop1.first().innerText()).includes("החלף"), `${label}: a tap on the doubtful word opens a box to take it (החלף, דחה)`);
  await tapAt("שנדרי");
  const pop2 = page.getByRole("dialog", { name: "שינוי של ה-AI במילה" });
  const pop2Text = await pop2.first().innerText({ timeout: 3000 }).catch(() => "");
  check(pop2Text.includes("שנדרו") && pop2Text.includes("בטל"), `${label}: a tap on the AI's change opens a box with what was there and undo`);
  check(await page.getByRole("button", { name: /בטל את כל 2 השינויים של ה-AI בשורה/ }).count() > 0, `${label}: undo every AI change of the line is offered`);
  if (label === "390") {
    // Running the check (23.12.2026: "הוא לא מכניס את התיקונים של ה-AI לתוך השורות"): the offer it
    // puts into a line is in the editor's text at once, framed, without a reload.
    await page.evaluate(() => { localStorage.setItem("maatik-side-view", "lines"); });
    const openCheck = page.getByRole("button", { name: /בדיקת AI/ }).filter({ visible: true }).first();
    await openCheck.click();
    const dlg = page.getByRole("dialog").filter({ hasText: "בדיקת" }).first();
    await dlg.getByRole("button", { name: /^(בדוק|הרץ|בדיקה חדשה|בדוק שוב|בדוק את העמוד)/ }).first().click().catch(() => {});
    await page.waitForTimeout(4500);
    const dlgText = await dlg.innerText().catch(() => "");
    check(dlgText.includes("נכנסו לשורות"), `${label}: after the check, it says the AI's corrections went into the lines`);
    await page.keyboard.press("Escape");
    await page.waitForTimeout(500);
    const rowText = await row(L4).innerText().catch(() => "");
    check(rowText.includes("וסלחתה"), `${label}: the AI's correction is in the line at once, no reload (וסלחתה)`);
    check(await row(L4).locator(".ai-applied", { hasText: "וסלחתה" }).count() > 0, `${label}: and framed as the AI's change`);
    await row(L3).locator("button").first().click().catch(() => {});
    await page.waitForTimeout(500);
    await tapAt("שנדרי");
    // the last run: undo for real (the mock's state is shared by both runs)
    await pop2.getByRole("button", { name: "בטל" }).click();
    await page.waitForTimeout(1500);
    const v = await page.locator("textarea").first().inputValue();
    check(v.includes("שנדרו") && !v.includes("שנדרי"), `${label}: undone, the line reads as before (שנדרו)`);
  }

  // The experiment page: what is still wrong after a run, by class and kind (23.12.2026).
  await page.goto(`${BASE}/experiments?set=calib&slug=demo`, { waitUntil: "networkidle" });
  const left = page.getByRole("heading", { name: "מה נשאר שגוי אחרי כל הרצה" });
  check(await left.count() > 0, `${label}: the experiment page shows what is still wrong after each run`);
  const body = await page.locator("main").innerText().catch(() => "");
  check(body.includes("מוסתרת: אף אחד לא סימן") && body.includes("אות שהתחלפה"), `${label}: with its classes and kinds, per line too`);
  await page.screenshot({ path: `${SHOTS}/experiments-${label}.png`, fullPage: false });

  check(errors.length === 0, `${label}: no script errors${errors.length ? ": " + errors[0] : ""}`);
  await b.close();
}

await run(1440, 900, "1440");
await run(390, 844, "390");
if (failed) {
  console.log(`${failed} check(s) failed`);
  process.exit(1);
}
console.log("all AI-mark checks passed");
