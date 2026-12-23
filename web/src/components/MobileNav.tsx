"use client";

import { Logo } from "./Logo";
import { AheadLink, bringSoon, useAhead } from "./AheadLink";
import { FRESHENED } from "./FreshOnReturn";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { keptFor, renew } from "@/lib/kept-screens";
import { useEffect, useState } from "react";
import { ChartColumn, Ellipsis, Library, PenLine, Zap } from "lucide-react";

/** Where the person last proofread (set by the editor), for the "proofreading" tab and the
 *  "continue where you stopped" card. Kept in this browser only. */
export interface LastPlace { slug: string; page: number; name: string; line?: number }
export const LAST_KEY = "maatik-last-place";
export function readLastPlace(): LastPlace | null {
  try { const v = JSON.parse(localStorage.getItem(LAST_KEY) ?? "null"); return v && v.slug && v.page ? v : null; } catch { return null; }
}

const HIDDEN = [/^\/login/, /^\/join/];

/** Brings the bar's screens ahead once the present one is calm, so that a tap on them opens at once
 *  (the owner, 22.12.2026: the statistics and "more" opened slowly). Once in the layout.
 *  The list also while it is shown: going into a manuscript and straight back would wait. */
const OLD_MS = 5 * 60_000;
function BringTabs() {
  const path = usePathname() ?? "/";
  const ahead = useAhead();
  const router = useRouter();
  useEffect(() => {
    if (HIDDEN.some((re) => re.test(path)) || document.querySelector("[data-no-nav]")) return;
    // The engine answers one request at a time, so the quick ones first.
    const hrefs = ["/more", "/stats", "/", "/quick"].filter((h) => h !== path);
    // And the screens under "more", from there: only those this person has.
    if (path === "/more") hrefs.push(...[...document.querySelectorAll("a.mrow")].map((a) => a.getAttribute("href")!));
    // A copy that is getting old is renewed meanwhile, also when the person comes back to this window.
    const old = () => { if (!document.hidden) hrefs.forEach((h) => { if ((keptFor(h) ?? 0) > OLD_MS) renew(router, h); }); };
    const calm = setTimeout(old, 1500);
    document.addEventListener("visibilitychange", old);
    let stop = bringSoon(hrefs, ahead, 200);
    // The list itself, for coming back to it: later, so that opening the site does not ask for it twice.
    const list = path === "/" ? setTimeout(() => ahead("/"), 4000) : undefined;
    const again = () => { stop(); stop = bringSoon(hrefs, ahead, 200); };
    addEventListener(FRESHENED, again);
    return () => { stop(); clearTimeout(calm); clearTimeout(list); document.removeEventListener("visibilitychange", old); removeEventListener(FRESHENED, again); };
  }, [path]); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}

/** The phone's bottom bar: icons only (the names are their labels), always in the same place.
 *  Not on the login and sign-up pages. On a computer it is not shown. */
function useTabs() {
  const path = usePathname() ?? "/";
  const [last, setLast] = useState<LastPlace | null>(null);
  useEffect(() => { setLast(readLastPlace()); }, [path]);
  const hidden = HIDDEN.some((re) => re.test(path));
  const proofHref = last ? `/m/${last.slug}/p/${last.page}` : "/";
  const tabs = [
    { href: "/", label: "כתבי היד", icon: Library, on: path === "/" || (/^\/m\//.test(path) && !/\/p\//.test(path)) },
    { href: "/quick", label: "תעתוק מהיר", icon: Zap, on: path.startsWith("/quick") },
    { href: proofHref, label: "הגהה", hint: last ? `הגהה: ${last.name}, עמוד ${last.page}` : "הגהה", icon: PenLine, on: /\/p\/\d+/.test(path) },
    { href: "/stats", label: "סטטיסטיקה", icon: ChartColumn, on: path.startsWith("/stats") },
    { href: "/more", label: "עוד", icon: Ellipsis, on: ["/more", "/models", "/users", "/account", "/dictionary", "/experiments"].some((p) => path.startsWith(p)) },
  ];
  return { hidden, tabs };
}

/** The bottom bar on a phone or an upright tablet: icons only (the names are their labels),
 *  always in the same place. Not on the login and sign-up pages. */
export function MobileNav() {
  const { hidden, tabs } = useTabs();
  if (hidden) return null;
  return (
    <>
    <BringTabs />
    {/* Room at the end of the page for the fixed bar, so the last thing on a long page can be
        scrolled above it (a padding on the body does not do this: the body is one screen tall). */}
    <div className="mobile-nav-spacer" aria-hidden="true" />
    <nav aria-label="ניווט" className="mobile-nav">
      {tabs.map((t) => (
        <AheadLink key={t.label} href={t.href} aria-label={t.hint ?? t.label} title={t.hint ?? t.label} aria-current={t.on ? "page" : undefined} className="mobile-tab">
          <span className="pill"><t.icon size={24} strokeWidth={1.5} aria-hidden="true" /></span>
        </AheadLink>
      ))}
    </nav>
    </>
  );
}

/** The same five places on a computer (and a tablet on its side): a rail along the right edge,
 *  icon and name, the current one in a tinted pill, as in the phone's bottom bar. */
export function NavRail() {
  const { hidden, tabs } = useTabs();
  if (hidden) return null;
  return (
    <nav aria-label="ניווט" className="nav-rail">
      <Link href="/" className="rail-brand"><Logo size={44} />מעתיק</Link>
      {tabs.map((t) => (
        <AheadLink key={t.label} href={t.href} title={t.hint ?? t.label} aria-current={t.on ? "page" : undefined} className="rail-tab">
          <span className="pill"><t.icon size={22} strokeWidth={1.5} aria-hidden="true" /></span>
          {t.label}
        </AheadLink>
      ))}
    </nav>
  );
}
