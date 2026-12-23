// The logo is where it should be (the owner, 23.12.2026), and every icon file reaches someone who is not
// signed in: the browser asks for them without the session. On a site that asks for a password.
//   node scripts/e2e/icons.test.mjs [folder for pictures]
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");
const BASE = process.env.BASE || "http://127.0.0.1:3101", OUT = process.argv[2];
let failed = 0;
function check(ok, what) { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failed++; }

const html = await (await fetch(`${BASE}/login`)).text();
const tag = (re) => html.match(re)?.[1]?.replaceAll("&amp;", "&");
const at = (u) => { const x = new URL(u, BASE); return BASE + x.pathname + x.search; };
const list = [
  ["the tab", tag(/<link rel="icon" href="([^"]+)"[^>]*type="image\/svg/), "image/svg"], ["old browsers", "/favicon.ico", "image/"],
  ["iPhone", tag(/<link rel="apple-touch-icon" href="([^"]+)"/), "image/png"], ["a shared link", tag(/property="og:image" content="([^"]+)"/), "image/png"],
  ["the site's name and icons", tag(/<link rel="manifest" href="([^"]+)"/), "application/manifest+json"],
];
for (const [what, url, type] of list) {
  const r = url ? await fetch(at(url), { redirect: "manual" }) : null;
  check(r?.status === 200 && r.headers.get("content-type").startsWith(type), `${what}: ${url} ${r?.status} ${r?.headers.get("content-type")}`);
}
const manifest = await (await fetch(at(list[4][1]))).json();
for (const i of manifest.icons) { const r = await fetch(at(i.src), { redirect: "manual" }); check(r.status === 200 && r.headers.get("content-type") === "image/png", `installed on the desktop: ${i.src} ${r.status}`); }

const b = await chromium.launch();
for (const [width, height] of [[1440, 900], [390, 844], [820, 1180]]) {
  const touch = width === 820;
  const p = await (await b.newContext({ viewport: { width, height }, deviceScaleFactor: 2, hasTouch: touch, isMobile: touch })).newPage();
  const logos = () => p.locator('svg[viewBox="0 0 1024 1024"]:visible').count();
  await p.goto(`${BASE}/login`); await p.fill("input[name=username]", "owner");
  check(await logos() === 1, `at ${width}: one logo on the login screen`);
  if (OUT) await p.screenshot({ path: `${OUT}/login-${width}.png` });
  await p.fill("input[name=password]", "secret-password-1"); await p.getByRole("button", { name: "כניסה" }).click(); await p.locator("#mslist").waitFor();
  check(await logos() === 1, `at ${width}: one logo on the home screen`);
  check(await p.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `at ${width}: nothing wider than the screen`);
  if (OUT) await p.screenshot({ path: `${OUT}/home-${width}.png` });
}
await b.close();
console.log(failed ? `${failed} FAILED` : "all passed");
process.exit(failed ? 1 : 0);
