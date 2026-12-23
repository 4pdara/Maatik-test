"use client";

import Link, { useLinkStatus } from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { PrefetchKind } from "next/dist/client/components/router-reducer/router-reducer-types";
import { useEffect, useRef, useState, useTransition, type ComponentProps } from "react";

/** Brings whole screens ahead, so opening them does not wait for the engine (the owner, 22.12.2026:
 *  "every click opens at once"). The router keeps each for a few minutes. */
export function useAhead(): (href: string) => void {
  const router = useRouter();
  return (href) => {
    const bring = () => { if (!brought.has(href)) brought.set(href, Date.now()); router.prefetch(href, { kind: PrefetchKind.FULL }); };
    if (waiting) waiting.push(bring); else bring();
  };
}

// When each screen was brought ahead: one not opened at once is asked for again when shown.
const brought = new Map<string, number>();
export const broughtBefore = (href: string, ms: number) => Date.now() - (brought.get(href) ?? Infinity) >= ms;

// What was asked for while the router is made ready to keep screens (null: not now).
let waiting: (() => void)[] | null = null;

/** Once in a tab, in the root layout. The router never keeps the screen a tab was opened on (it
 *  notes it as "not brought ahead" and does not bring it again), so going back to it, usually to
 *  the list of manuscripts, always waited. A refresh makes it forget that note: once, on the
 *  second screen, so that opening the site does not ask for the list of manuscripts twice. */
export function AheadReady() {
  const router = useRouter();
  const path = usePathname();
  const [busy, start] = useTransition();
  useNudge(busy);
  const first = useRef<string | null>(path);
  const asked = useRef(false);
  useEffect(() => {
    if (first.current === null || path === first.current) return;
    first.current = null;
    waiting = [];
    setTimeout(() => { asked.current = true; start(() => router.refresh()); }, 200);
    setTimeout(ready, 8000);  // whatever happens to that refresh, what waits is not held for long
  }, [path, router]);
  useEffect(() => { if (asked.current && !busy) ready(); }, [busy]);
  return null;
}

function ready() {
  const list = waiting ?? [];
  waiting = null;
  list.forEach((bring) => bring());
}

/** While a refresh is awaited: React sometimes does not come back to an answer that has arrived until
 *  something else on the screen changes, and the old screen stayed (measured 22.12.2026, a slow
 *  engine: 7 of 59 entries). So something changes, twice a second, until it is shown. */
export function useNudge(pending: boolean) {
  const [, nudge] = useState(0);
  useEffect(() => {
    if (!pending) return;
    const t = setInterval(() => nudge((n) => n + 1), 500);
    return () => clearInterval(t);
  }, [pending]);
}

/** Brings these ahead `first` ms from now and again a few times: a refresh makes the router forget
 *  what it kept, and it is not always said when one is done. What is kept is not asked for again. */
export function bringSoon(hrefs: string[], ahead: (href: string) => void, first: number): () => void {
  const timers = [first, first + 2000, first + 5000, first + 9000].map((ms) => setTimeout(() => hrefs.forEach(ahead), ms));
  return () => timers.forEach(clearTimeout);
}

/** A link in a long list: its screen is brought when the person is about to open it (the pointer is
 *  over it, a finger touches it, the keyboard reaches it), not for the whole list. */
export function AheadLink({ href, children, ...rest }: Omit<ComponentProps<typeof Link>, "href" | "prefetch"> & { href: string }) {
  const ahead = useAhead();
  const bring = () => ahead(href);
  return <Link href={href} prefetch={false} onPointerEnter={bring} onTouchStart={bring} onFocus={bring} {...rest}>{children}<Waiting /></Link>;
}

/** The thin line from a click until its screen comes, when it is still being brought ahead: the
 *  router then shows no loading screen, and the click seemed to do nothing. */
function Waiting() {
  return useLinkStatus().pending ? <span className="loadline loadline-click" aria-hidden="true" /> : null;
}
