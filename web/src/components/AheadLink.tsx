"use client";

import Link, { useLinkStatus } from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type ComponentProps } from "react";
import { bring } from "@/lib/kept-screens";

/** Brings whole screens ahead, so opening them does not wait for the engine (the owner, 22.12.2026:
 *  "every click opens at once"). The router keeps them (lib/kept-screens.ts). */
export function useAhead(): (href: string) => void {
  const router = useRouter();
  return (href) => { if (!brought.has(href)) brought.set(href, Date.now()); bring(router, href); };
}

// When each screen was brought ahead: one not opened at once is asked for again when shown.
const brought = new Map<string, number>();
export const broughtBefore = (href: string, ms: number) => Date.now() - (brought.get(href) ?? Infinity) >= ms;

/** While a refresh is awaited: React sometimes does not come back to an answer that has arrived until
 *  something else on the screen changes, and the old screen stayed (measured 22.12.2026, a slow
 *  engine: 7 of 59 entries). So something changes, twice a second, until it is shown. */
export function useNudge(pending: boolean, every = 500) {
  const [, nudge] = useState(0);
  useEffect(() => {
    if (!pending) return;
    const t = setInterval(() => nudge((n) => n + 1), every);
    return () => clearInterval(t);
  }, [pending, every]);
}

/** Brings these ahead `first` ms from now and again a few times: a refresh after an action (a page
 *  deleted, a manuscript made) makes the router forget them. What is kept is not asked for again. */
export function bringSoon(hrefs: string[], ahead: (href: string) => void, first: number): () => void {
  const timers = [first, first + 2000, first + 5000, first + 9000].map((ms) => setTimeout(() => hrefs.forEach(ahead), ms));
  return () => timers.forEach(clearTimeout);
}

/** A link in a long list: its screen is brought when the person is about to open it (the pointer is
 *  over it, a finger touches it, the keyboard reaches it), not for the whole list. */
export function AheadLink({ href, children, ...rest }: Omit<ComponentProps<typeof Link>, "href" | "prefetch"> & { href: string }) {
  const ahead = useAhead();
  const soon = () => ahead(href);
  return <Link href={href} prefetch={false} onPointerEnter={soon} onTouchStart={soon} onFocus={soon} {...rest}>{children}<Waiting /></Link>;
}

/** A link to the screen the person is on, with something else in the address (a dialog, a filter). */
export function SameScreenLink({ children, ...rest }: ComponentProps<typeof Link>) {
  return <Link {...rest}>{children}<Waiting /></Link>;
}

/** The thin line from a click until its screen comes, when it is still being brought ahead, or is the same
 *  screen with other data (the statistics' period): the router then shows no loading screen, and the click
 *  seemed to do nothing. In the second case it often did nothing: the answer came and was not shown
 *  (23.12.2026, most clicks on another period), so it is nudged as a refresh is. */
function Waiting() {
  const { pending } = useLinkStatus();
  useNudge(pending, 120);
  return pending ? <span className="loadline loadline-click" aria-hidden="true" /> : null;
}
