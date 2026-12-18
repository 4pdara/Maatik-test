"use client";

import { useState } from "react";
import { LayoutGrid, List, Rows3 } from "lucide-react";

import { MS_VIEW_COOKIE, type MsView } from "@/lib/msview";

const VIEWS: { v: MsView; label: string; Icon: typeof List }[] = [
  { v: "cards", label: "כרטיסים", Icon: LayoutGrid },
  { v: "rows", label: "שורות עם תמונה קטנה", Icon: Rows3 },
  { v: "list", label: "שורות בלי תמונה", Icon: List },
];

/** How the manuscripts list looks: cards with the first page's scan, rows with a small scan, or
 *  rows without one. Kept in a cookie, so the server draws the chosen view on the next visit;
 *  the switch itself only changes data-view on the list (globals.css draws the three). */
export function MsViewSwitch({ initial, listId }: { initial: MsView; listId: string }) {
  const [view, setView] = useState<MsView>(initial);
  function pick(v: MsView) {
    setView(v);
    document.getElementById(listId)?.setAttribute("data-view", v);
    document.cookie = `${MS_VIEW_COOKIE}=${v}; path=/; max-age=31536000; samesite=lax`;
  }
  return (
    <div className="flex" role="group" aria-label="תצוגת הרשימה">
      {VIEWS.map(({ v, label, Icon }, i) => (
        <button key={v} type="button" title={label} aria-label={label} aria-pressed={view === v} onClick={() => pick(v)}
                className={`btn btn-icon ${view === v ? "border-accent bg-accent-tint text-accent" : ""} ${i > 0 ? "rounded-s-none border-s-0" : ""} ${i < VIEWS.length - 1 ? "rounded-e-none" : ""}`}>
          <Icon size={18} strokeWidth={1.5} aria-hidden="true" />
        </button>
      ))}
    </div>
  );
}
