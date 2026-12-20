"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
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
    {/* Room at the end of the page for the fixed bar, so the last thing on a long page can be
        scrolled above it (a padding on the body does not do this: the body is one screen tall). */}
    <div className="mobile-nav-spacer" aria-hidden="true" />
    <nav aria-label="ניווט" className="mobile-nav">
      {tabs.map((t) => (
        <Link key={t.label} href={t.href} aria-label={t.hint ?? t.label} title={t.hint ?? t.label} aria-current={t.on ? "page" : undefined} className="mobile-tab">
          <span className="pill"><t.icon size={24} strokeWidth={1.5} aria-hidden="true" /></span>
        </Link>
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
      <Link href="/" className="rail-brand">מעתיק</Link>
      {tabs.map((t) => (
        <Link key={t.label} href={t.href} title={t.hint ?? t.label} aria-current={t.on ? "page" : undefined} className="rail-tab">
          <span className="pill"><t.icon size={22} strokeWidth={1.5} aria-hidden="true" /></span>
          {t.label}
        </Link>
      ))}
    </nav>
  );
}
