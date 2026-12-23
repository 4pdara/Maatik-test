"use client";

import { useEffect, useState, useTransition } from "react";
import { usePathname, useRouter } from "next/navigation";
import { bringSoon, broughtBefore, useAhead } from "./AheadLink";

/** Said when a screen has its present copy: a refresh made the router forget what was brought ahead. */
export const FRESHENED = "maatik-freshened";

// Pages already shown in this tab. The first showing comes straight from the server; any
// later one may be a copy the router kept from before (the browser's Back button, or the
// app's back gesture), so it is fetched again.
const shown = new Set<string>();

/** Lists that change elsewhere (a new manuscript, pages approved in the editor) must not come
 *  back stale when the person returns to them: the kept copy is shown at once and fetched again.
 *  So is a copy that was brought ahead more than a moment ago.
 *  `next`: the screens most likely opened from here, brought ahead once this one is fresh (asking
 *  for a fresh copy makes the router forget what it kept). */
export function FreshOnReturn({ id, next = [], at, keptNote, goodFor }: {
  id: string; next?: string[];
  /** When the server made this screen, and what to say when it is a copy kept from an earlier visit
   *  (lib/kept-home.ts), until the present one comes. */
  at?: number; keptNote?: string;
  /** With `at`: a screen that needs no fresh copy until it is this old (ms). */
  goodFor?: number;
}) {
  const router = useRouter();
  const ahead = useAhead();
  const path = usePathname();
  const [refreshing, start] = useTransition();
  const [kept, setKept] = useState(false);
  useEffect(() => {
    const old = !shown.size && at !== undefined && Date.now() - at > 20_000;
    // Said only if the present list is not here soon: no flicker when the server is awake.
    const say = old && keptNote ? setTimeout(() => setKept(true), 1200) : undefined;
    const again = goodFor !== undefined && at !== undefined ? Date.now() - at > goodFor : old || shown.has(id) || broughtBefore(path, 3000);
    // Not in the moment the screen opens: a refresh asked for then was sometimes never shown
    // (measured 22.12.2026: 2 of 36), and the screen stayed as it was.
    const ask = again ? setTimeout(() => start(() => router.refresh()), 100) : undefined;
    shown.add(id);
    const onShow = (e: PageTransitionEvent) => { if (e.persisted) router.refresh(); };
    addEventListener("pageshow", onShow);
    return () => { clearTimeout(ask); clearTimeout(say); removeEventListener("pageshow", onShow); };
  }, [id, router]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!refreshing) dispatchEvent(new Event(FRESHENED)); }, [refreshing]);
  const list = next.join(" ");
  useEffect(() => {
    if (list) return bringSoon(list.split(" "), ahead, refreshing ? 2500 : 800);
  }, [refreshing, list]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!kept || !refreshing || !keptNote) return null;
  return (
    <>
      <div className="loadline" aria-hidden="true" />
      {/* Floating, so that the list does not move under the finger when the note goes. */}
      <p className="toast toast-over-bar m-0" role="status">{keptNote}</p>
    </>
  );
}
