"use client";

import { useState, type ReactNode } from "react";

import { MsViewSwitch } from "@/components/MsViewSwitch";
import type { MsView } from "@/lib/msview";
import { MS_SORT_COOKIE, MS_SORTS, asSort, sorted, type MsSort, type SortKeys } from "@/lib/mssort";

export interface MsItem { slug: string; keys: SortKeys; card: ReactNode }

/** The home page's list of manuscripts with its bar: the count, the order and the look. The cards
 *  are drawn on the server; here they are only put in the chosen order. The order is kept in a
 *  cookie, so the server draws the same order on the next visit. */
export function MsList({ items, initialView, initialSort }: { items: MsItem[]; initialView: MsView; initialSort: MsSort }) {
  const [sort, setSort] = useState<MsSort>(initialSort);
  function pick(v: string) {
    const s = asSort(v);
    setSort(s);
    document.cookie = `${MS_SORT_COOKIE}=${s}; path=/; max-age=31536000; samesite=lax`;
  }
  return (
    <>
      <div className="mb-2.5 flex flex-wrap items-center gap-x-3 gap-y-2">
        <span className="eyebrow flex-1 font-semibold phone:basis-full">כל כתבי היד · <span className="num">{items.length}</span></span>
        <label className="flex items-center gap-2 phone:flex-1">
          <span className="text-[15px] text-muted">מיון</span>
          <select className="select phone:flex-1" value={sort} onChange={(e) => pick(e.target.value)} aria-label="סדר הרשימה">
            {MS_SORTS.map((s) => <option key={s.v} value={s.v}>{s.label}</option>)}
          </select>
        </label>
        <MsViewSwitch initial={initialView} listId="mslist" />
      </div>
      <ul className="mscards" id="mslist" data-view={initialView} data-sort={sort}>
        {sorted(items, sort).map((it) => <li key={it.slug} className="mscard" data-slug={it.slug}>{it.card}</li>)}
      </ul>
    </>
  );
}
