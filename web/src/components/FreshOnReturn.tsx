"use client";

import { useEffect, useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import { stillGood } from "@/lib/changes";
import { bringSoon, useAhead, useNudge } from "./AheadLink";

/** Said when a screen has its present copy: a refresh made the router forget what was brought ahead. */
export const FRESHENED = "maatik-freshened";

// The first screen of the tab: only it can be a copy kept from an earlier visit.
let first = true;

/** Lists that change elsewhere (a new manuscript, pages approved in the editor) must not come
 *  back stale when the person returns to them: the kept copy is shown at once and fetched again,
 *  if something was changed since it was made, or it is not that new (lib/changes.ts).
 *  `next`: the screens most likely opened from here, brought ahead once this one is fresh (asking
 *  for a fresh copy makes the router forget what it kept). */
export function FreshOnReturn({ id, next = [], at, keptNote, goodFor = 60_000 }: {
  id: string; next?: string[];
  /** When the server began to make this screen (undefined: it failed, and another try will do). */
  at?: number;
  /** What to say when it is a copy kept from an earlier visit (lib/kept-home.ts), until the present one comes. */
  keptNote?: string;
  goodFor?: number;
}) {
  const router = useRouter();
  const ahead = useAhead();
  const [refreshing, start] = useTransition();
  useNudge(refreshing);
  const [kept, setKept] = useState(false);
  useEffect(() => {
    const good = () => at !== undefined && stillGood(at, goodFor);
    // Said only if the present list is not here soon: no flicker when the server is awake.
    const say = first && !good() && keptNote ? setTimeout(() => setKept(true), 1200) : undefined;
    if (!good() && !(first && at === undefined)) start(() => router.refresh());
    first = false;
    const onShow = (e: PageTransitionEvent) => { if (e.persisted && !good()) router.refresh(); };
    addEventListener("pageshow", onShow);
    return () => { clearTimeout(say); removeEventListener("pageshow", onShow); };
  }, [id, router]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!refreshing) dispatchEvent(new Event(FRESHENED)); }, [refreshing]);
  const list = next.join(" ");
  useEffect(() => {
    if (list) return bringSoon(list.split(" "), ahead, refreshing ? 2500 : 200);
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
