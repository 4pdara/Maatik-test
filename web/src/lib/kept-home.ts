// The service worker (served at /sw.js): the first entry after a break shows the list of
// manuscripts as it was the last time, at once, while the servers wake up (the owner, 22.12.2026:
// "the first loading of the home page is still slow"; waking takes 5 to 15 seconds). The page then
// asks for the list as it is now (FreshOnReturn).
//
// It touches only the address "/" and signing out; everything else goes to the network as if it
// were not here. The kept copy is on this device only, and is deleted on signing out, or when the
// server answers "/" with anything but the list of a signed-in person.

import { MAX_AGE_SECONDS } from "./session";

/** On an answer to a signed-in person (set by middleware.ts); without it nothing is kept. */
export const SIGNED_IN = "x-maatik-signed-in";

/** How long the network has before the kept copy is shown: a server that is awake answers sooner. */
const WAIT_MS = 900;

export const WORKER = `
const KEPT = "maatik-home-1";
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil((async () => {
  for (const k of await caches.keys()) if (k.startsWith("maatik-") && k !== KEPT) await caches.delete(k);
  await self.clients.claim();
})()));

// The page and every file it needs, or nothing: an update of the site removes the old files from the server.
async function keep(res) {
  if (res.status >= 500) return;  // the server in trouble says nothing about who is signed in
  if (!res.ok || res.redirected || res.headers.get("${SIGNED_IN}") !== "1") { await caches.delete(KEPT); return; }
  const html = await res.clone().text();
  // The list itself: not "sign in again" (a blocked user), and not an error.
  if (!html.includes('id="mslist"')) { await caches.delete(KEPT); return; }
  const files = [...new Set(html.match(/\\/_next\\/static\\/[^"'\\\\ )>]+\\.(?:js|css|woff2)/g) || [])];
  const cache = await caches.open(KEPT);
  const have = new Set((await cache.keys()).map((r) => new URL(r.url).pathname));
  await Promise.all(files.filter((f) => !have.has(f)).map((f) => cache.add(f)));
  await cache.put("/", res);
  const need = new Set(files);
  for (const r of await cache.keys()) { const p = new URL(r.url).pathname; if (p !== "/" && !need.has(p)) await cache.delete(r); }
}

async function home(e) {
  let kept = await caches.match("/", { cacheName: KEPT });
  // Not longer than a session lasts.
  if (kept && !(Date.now() - Date.parse(kept.headers.get("date")) < ${MAX_AGE_SECONDS * 1000})) kept = undefined;
  const net = fetch(e.request);
  // Whole: the server sends "loading" at once, and the list when the engine answers.
  const whole = net.then(async (r) => { const copy = r.clone(); await r.clone().arrayBuffer(); return { r, copy }; });
  e.waitUntil(whole.then(({ copy }) => keep(copy)).catch(() => {}));
  if (!kept) return net;
  const late = new Promise((ok) => setTimeout(() => ok(null), ${WAIT_MS}));
  return (await Promise.race([whole.then(({ r }) => (r.status >= 500 ? null : r), () => null), late])) || kept;
}

self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (u.origin !== self.location.origin) return;
  if (e.request.method === "POST" && u.pathname === "/api/logout") {
    e.respondWith(caches.delete(KEPT).then(() => fetch(e.request)));
  } else if (e.request.method === "GET" && u.pathname === "/" && !u.search && e.request.mode === "navigate") {
    e.respondWith(home(e));
  } else if (e.request.method === "GET" && u.pathname.startsWith("/_next/static/")) {
    // Files of the kept page that the server may no longer have. Their names change with their content.
    e.respondWith(caches.match(e.request, { cacheName: KEPT, ignoreVary: true }).then((r) => r || fetch(e.request)));
  }
});
`;
