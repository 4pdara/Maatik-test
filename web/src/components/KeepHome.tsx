"use client";

import { useEffect } from "react";

/** Turns on the service worker that keeps the list of manuscripts for the next first entry
 *  (lib/kept-home.ts). Without it, or where it is not supported, the site works as before. */
export function KeepHome() {
  useEffect(() => {
    if (process.env.NODE_ENV === "production") void navigator.serviceWorker?.register("/sw.js").catch(() => { /* as before */ });
  }, []);
  return null;
}
