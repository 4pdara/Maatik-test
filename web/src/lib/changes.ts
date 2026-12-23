// When this tab last changed something on the engine, in the servers' time. A screen made after it, and
// not long ago, needs no fresh copy when it is opened again (FreshOnReturn.tsx): asking for one
// makes the router forget every screen that was brought ahead, and the next click then waits (the
// owner, 23.12.2026: "the line, every time").
let changed = 0;
let ahead = 0;  // how far this computer's clock is ahead of the servers'

if (typeof window !== "undefined") {
  const plain = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input), location.href);
    if (url.origin !== location.origin || !url.pathname.startsWith("/api/")) return plain(input, init);
    const method = (init?.method ?? (input instanceof Request ? input.method : "GET")).toUpperCase();
    // Noted at once too: the person may leave before the answer.
    // The report that the person is working (every minute) changes no screen.
    const reads = method === "GET" || method === "HEAD" || url.pathname.endsWith("/v1/activity");
    const note = (at: number) => { if (!reads) changed = Math.max(changed, at); };
    note(serverNow());
    try {
      const r = await plain(input, init);
      const date = Date.parse(r.headers.get("date") ?? "");
      if (date) ahead = Date.now() - date;
      return r;
    } finally { note(serverNow() + 1000); }  // the header has whole seconds
  };
}

const serverNow = () => Date.now() - ahead;

/** Is a screen whose data was asked for at `at` (the server's clock) still good to show as it is? */
export function stillGood(at: number, goodFor: number): boolean {
  const age = serverNow() - at;
  return at > changed && age < goodFor && age > -5000;
}
