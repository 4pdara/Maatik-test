"use client";

import { useEffect } from "react";

/** A part of the app (code from a newer version of the site) that failed to load: the page
 *  in the browser is from before an update. Reloading once brings the new version. */
const isStaleCode = (e: Error) =>
  /ChunkLoadError|Loading chunk|Loading CSS chunk|Failed to fetch dynamically imported module|Importing a module script failed/i.test(`${e.name} ${e.message}`);

/** Instead of a blank "Application error": what failed, in words, and a way back. After an
 *  update of the site the page is reloaded once by itself. */
export function CrashScreen({ error, reset }: { error: Error & { digest?: string }; reset?: () => void }) {
  useEffect(() => {
    console.error(error);
    if (!isStaleCode(error)) return;
    try {
      const key = "maatik-reloaded-after-update";
      const last = Number(sessionStorage.getItem(key) || 0);
      if (Date.now() - last < 30_000) return; // already tried: show the screen
      sessionStorage.setItem(key, String(Date.now()));
    } catch { /* no storage */ }
    location.reload();
  }, [error]);
  return (
    <main dir="rtl" style={{ maxWidth: 560, margin: "15vh auto 0", padding: "0 20px", fontFamily: "system-ui, sans-serif", lineHeight: 1.6 }}>
      <h1 style={{ fontSize: 22, margin: "0 0 8px" }}>משהו השתבש בעמוד</h1>
      <p style={{ margin: "0 0 16px" }}>העבודה שנשמרה לא נפגעה. אפשר לנסות שוב, או לחזור לרשימת כתבי היד.</p>
      <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
        <button type="button" onClick={() => location.reload()}
                style={{ padding: "10px 18px", background: "#1f3354", color: "#fff", border: 0, fontSize: 16, cursor: "pointer" }}>טען מחדש</button>
        {reset && <button type="button" onClick={() => reset()}
                style={{ padding: "10px 18px", background: "transparent", border: "1px solid #999", fontSize: 16, cursor: "pointer" }}>נסה שוב</button>}
        <a href="/" style={{ padding: "10px 18px", border: "1px solid #999", fontSize: 16, color: "inherit", textDecoration: "none" }}>לכתבי היד</a>
      </div>
      {/* The error itself, for whoever fixes it (the owner sends a picture of this screen). */}
      <pre dir="ltr" style={{ marginTop: 24, padding: 12, background: "rgba(0,0,0,.05)", fontSize: 12, whiteSpace: "pre-wrap", wordBreak: "break-word", textAlign: "left" }}>
        {`${error.name}: ${error.message}${error.digest ? `\ndigest ${error.digest}` : ""}\n${(error.stack ?? "").split("\n").slice(1, 6).join("\n")}`}
      </pre>
    </main>
  );
}
