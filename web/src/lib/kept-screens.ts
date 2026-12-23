// The screens the router keeps in this tab (brought ahead whole, AheadLink.tsx), so that a click opens
// at once. router.refresh() makes it forget all of them: after a minute on any screen, opening another
// refreshed it, and the click after that waited 1 to 1.6 seconds, more on the live site (measured 23.12.2026;
// the owner: "a few seconds at every entry to the statistics"). So they are put back after a
// refresh, and one that is getting old is replaced only once its new copy is here.
//
// The router has no public way to do this. Read here only: the version of Next is exact in package.json,
// tabs.test.mjs fails if it stops working, and without it clicks wait, nothing else.
import type { FlightRouterState } from "next/dist/server/app-render/types";
import { getCurrentAppRouterState } from "next/dist/client/components/app-router-instance";
import { ACTION_PREFETCH, PrefetchKind } from "next/dist/client/components/router-reducer/router-reducer-types";
import { prefetchReducer } from "next/dist/client/components/router-reducer/reducers/prefetch-reducer";

interface Kept { url: URL; kind: string; prefetchTime: number; data: Promise<{ flightData?: unknown }> }
interface Router { prefetch: (href: string, options: { kind: PrefetchKind }) => void }

function keptMap(): Map<string, Kept> | null {
  try {
    const m = (getCurrentAppRouterState() as { prefetchCache?: unknown } | null)?.prefetchCache;
    return m instanceof Map ? m : null;
  } catch { return null; }
}

// The server sends only what differs from the screen the person is on. A screen asked for while it is
// shown came without its content, and opening it after another one's refresh had to ask again. So
// every copy is asked for as if from no screen at all, and is whole.
const NOWHERE: FlightRouterState = ["", { children: ["nowhere", { children: ["__PAGE__", {}] }] }, null, null, true];

// The router takes a screen as here when its first part is, which is the loading screen. So the end
// of each answer is waited for too: by address, for the copies asked for from "nowhere".
const ended = new Map<string, Promise<unknown>>();
if (typeof window !== "undefined") {
  const plain = window.fetch.bind(window);
  window.fetch = (input, init) => {
    const answer = plain(input, init);
    const tree = new Headers(init?.headers).get("next-router-state-tree");
    if (tree?.includes("nowhere")) {
      const url = new URL(input instanceof Request ? input.url : String(input), location.href);
      url.searchParams.delete("_rsc");
      ended.set(url.pathname + url.search, answer.then((r) => r.clone().arrayBuffer()));
      ended.get(url.pathname + url.search)!.catch(() => {});  // whoever waits for it hears of it
    }
    return answer;
  };
}

function ask(router: Router, href: string): void {
  try {
    const state = getCurrentAppRouterState();
    if (state) {
      prefetchReducer({ ...state, tree: NOWHERE }, { type: ACTION_PREFETCH, url: new URL(href, location.href), kind: PrefetchKind.FULL });
      return;
    }
  } catch { /* the public way */ }
  router.prefetch(href, { kind: PrefetchKind.FULL });
}

function find(map: Map<string, Kept> | null, href: string): [string, Kept] | null {
  const u = new URL(href, location.href);
  for (const [key, e] of map ?? []) if (e.url.pathname === u.pathname && e.url.search === u.search) return [key, e];
  return null;
}

// What was kept before a refresh that is under way, by the router's own map of it.
let before: Map<string, Kept> | null = null;

/** After a refresh the router starts an empty map: put back what it kept. Called before anything else
 *  is asked for, which would take the place of a copy not yet put back. */
function restored(): Map<string, Kept> | null {
  const now = keptMap();
  if (before && now && now !== before) {
    for (const [key, e] of before) if (e.kind === PrefetchKind.FULL && !now.has(key)) now.set(key, e);
    before = null;
  }
  return now;
}

/** Bring this screen ahead, unless it is kept. The router's note about the screen a tab was opened on
 *  ("not brought ahead") goes first: it stood in the way for as long as the tab was open. */
export function bring(router: Router, href: string): void {
  const map = restored(), e = find(map, href);
  if (e && e[1].kind !== PrefetchKind.FULL) map!.delete(e[0]);
  ask(router, href);
}

/** How long ago the kept copy of this screen was asked for; null: none is kept. */
export function keptFor(href: string): number | null {
  const e = find(restored(), href);
  return e && e[1].kind === PrefetchKind.FULL ? Date.now() - e[1].prefetchTime : null;
}

const renewing = new Set<string>();

/** Ask for a new copy; the kept one serves until it is here. */
export function renew(router: Router, href: string): void {
  const map = restored(), old = find(map, href);
  if (!map || !old || old[1].kind !== PrefetchKind.FULL) return bring(router, href);
  if (renewing.has(old[0])) return;
  map.delete(old[0]);
  ask(router, href);
  const fresh = find(map, href);
  if (fresh) map.delete(fresh[0]);
  map.set(...old);
  if (!fresh) return;
  renewing.add(old[0]);
  fresh[1].data
    .then(async (d) => {
      await ended.get(fresh[1].url.pathname + fresh[1].url.search);
      if (typeof d?.flightData !== "string") restored()?.set(...fresh);  // a string: not a screen
    })
    .catch(() => {})  // the one that is kept stays
    .finally(() => renewing.delete(old[0]));
}

/** Call just before router.refresh(): what is kept now is put back when it is done. */
export function keepThroughRefresh(): void {
  before = restored();
  let tries = 0;
  clearInterval(timer);
  timer = setInterval(() => {
    restored();
    if (!before || ++tries > 3000) clearInterval(timer);  // many tries: the person went on, and the refresh was dropped
  }, 20);
}
let timer: ReturnType<typeof setInterval> | undefined;
