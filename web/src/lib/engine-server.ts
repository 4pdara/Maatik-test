// Server-only access to the engine API on Modal. The token never reaches the browser:
// the browser talks to /api/engine/..., and this module adds the Authorization header.
import "server-only";
import { createHmac } from "node:crypto";

let dispatcherReady: Promise<void> | null = null;

/** Behind an HTTPS proxy (as in the cloud session), route fetch through it. At home there is none. */
function useProxyIfConfigured(): Promise<void> {
  if (!dispatcherReady) {
    dispatcherReady = (async () => {
      if (process.env.HTTPS_PROXY || process.env.https_proxy) {
        const { EnvHttpProxyAgent, setGlobalDispatcher } = await import("undici");
        setGlobalDispatcher(new EnvHttpProxyAgent());
      }
    })();
  }
  return dispatcherReady;
}

function apiToken(): string {
  if (process.env.MAATIK_API_TOKEN) return process.env.MAATIK_API_TOKEN;
  const secret = process.env.MODAL_TOKEN_SECRET;
  if (!secret) throw new Error("חסר MODAL_TOKEN_SECRET או MAATIK_API_TOKEN בקובץ web/.env.local");
  // Same derivation as engine/maatik_engine/auth.py.
  return createHmac("sha256", secret).update("maatik-test-engine-api-v1").digest("hex");
}

export function engineBase(): string {
  const url = process.env.MAATIK_ENGINE_URL;
  if (!url) throw new Error("חסר MAATIK_ENGINE_URL בקובץ web/.env.local");
  return url.replace(/\/+$/, "");
}

export async function engineFetch(path: string, init: RequestInit = {}, user?: string): Promise<Response> {
  await useProxyIfConfigured();
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${apiToken()}`);
  // Who is acting, for the engine's activity log and permissions. Set only here, on the server.
  headers.delete("X-Maatik-User");
  if (user) headers.set("X-Maatik-User", user);
  const send = (signal?: AbortSignal | null) => fetch(`${engineBase()}${path}`, { ...init, headers, signal, cache: "no-store" });
  const wait = (init.method ?? "GET") === "GET" ? secondAskAfter(path) : null;
  return wait === null ? send(init.signal) : firstAnswer(send, wait, init.signal);
}

/** When to ask a second time for something that is only read: now and then a request to the engine
 *  is never answered, or its connection drops, while others are answered at once (measured
 *  22.12.2026: 1 request in a few hundred, up to 280 seconds; the cause is not known). null: never,
 *  for what is long or costs money. */
export function secondAskAfter(path: string): number | null {
  const [name, query = ""] = path.split("?");
  if (/\/export\.|\/error-report$/.test(name) || /(^|&)ask=true/.test(query)) return null;
  return /(^|&)progress=true/.test(query) ? 25_000 : 5_000;  // the home page may sum up pages for 20 seconds
}

/** The first answer of two: the second is sent only if the first has not begun to answer in time
 *  or its connection failed. The first is not given up, so a slow answer still counts. */
async function firstAnswer(send: (s: AbortSignal) => Promise<Response>, wait: number, outer?: AbortSignal | null): Promise<Response> {
  const tries = [new AbortController(), new AbortController()];
  let won: number | null = null;
  const ask = (i: number) => send(outer ? AbortSignal.any([outer, tries[i].signal]) : tries[i].signal)
    .then((r) => { if (won === null) { won = i; tries[1 - i].abort(); } return r; });
  const first = ask(0);
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<"late">((ok) => { timer = setTimeout(() => ok("late"), wait); });
  const early = await Promise.race([first.catch(() => "failed" as const), late]);
  clearTimeout(timer);
  if (typeof early !== "string") return early;
  if (outer?.aborted) return first;  // whoever asked has given up: their own error
  try {
    return await Promise.any([first, ask(1)]);
  } catch (e) {
    throw e instanceof AggregateError ? e.errors[e.errors.length - 1] : e;
  }
}

/** The longest a screen waits for the engine before it says so (a request that was never answered
 *  kept the home page waiting for minutes, 22.12.2026). */
export const SCREEN_WAIT_MS = 60_000;

export async function engineJson<T>(path: string, user?: string): Promise<T> {
  let r: Response;
  try {
    r = await engineFetch(path, { signal: AbortSignal.timeout(SCREEN_WAIT_MS) }, user);
  } catch (e) {
    if ((e as Error).name === "TimeoutError") throw new Error("המנוע לא ענה תוך דקה");
    throw e;
  }
  if (!r.ok) throw new Error(`המנוע החזיר ${r.status} עבור ${path}`);
  return (await r.json()) as T;
}
