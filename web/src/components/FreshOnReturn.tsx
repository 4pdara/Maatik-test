"use client";

import { useEffect, useTransition } from "react";
import { usePathname, useRouter } from "next/navigation";
import { broughtBefore, useAhead } from "./AheadLink";

// Pages already shown in this tab. The first showing comes straight from the server; any
// later one may be a copy the router kept from before (the browser's Back button, or the
// app's back gesture), so it is fetched again.
const shown = new Set<string>();

/** Lists that change elsewhere (a new manuscript, pages approved in the editor) must not come
 *  back stale when the person returns to them: the kept copy is shown at once and fetched again.
 *  So is a copy that was brought ahead more than a moment ago.
 *  `next`: the screens most likely opened from here, brought ahead once this one is fresh (asking
 *  for a fresh copy makes the router forget what it kept). */
export function FreshOnReturn({ id, next = [] }: { id: string; next?: string[] }) {
  const router = useRouter();
  const ahead = useAhead();
  const path = usePathname();
  const [refreshing, start] = useTransition();
  useEffect(() => {
    if (shown.has(id) || broughtBefore(path, 3000)) start(() => router.refresh());
    shown.add(id);
    const onShow = (e: PageTransitionEvent) => { if (e.persisted) router.refresh(); };
    addEventListener("pageshow", onShow);
    return () => removeEventListener("pageshow", onShow);
  }, [id, router]); // eslint-disable-line react-hooks/exhaustive-deps
  const list = next.join(" ");
  useEffect(() => {
    if (refreshing || !list) return;
    const t = setTimeout(() => list.split(" ").forEach(ahead), 800);
    return () => clearTimeout(t);
  }, [refreshing, list]); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}
