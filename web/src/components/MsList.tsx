"use client";

import { useState, type ReactNode } from "react";
import { Search, X } from "lucide-react";

import { MsViewSwitch } from "@/components/MsViewSwitch";
import type { MsView } from "@/lib/msview";
import { MS_FILTERS, MS_SORT_COOKIE, MS_SORTS, asSort, matches, sorted, type MsFilter, type MsSort, type SortKeys } from "@/lib/mssort";

export interface MsItem { slug: string; keys: SortKeys; card: ReactNode }

/** The home page's list of manuscripts with its bar: the count, a search by name, a state, the
 *  order and the look. The cards are drawn on the server; here they are only put in order and
 *  left out when the search or the state leaves them out. The order is kept in a cookie, so the
 *  server draws the same order on the next visit. The search and the state are not kept: a list
 *  that opens shorter than it is would hide manuscripts without saying so. */
export function MsList({ items, initialView, initialSort }: { items: MsItem[]; initialView: MsView; initialSort: MsSort }) {
  const [sort, setSort] = useState<MsSort>(initialSort);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<MsFilter>("all");
  function pick(v: string) {
    const s = asSort(v);
    setSort(s);
    document.cookie = `${MS_SORT_COOKIE}=${s}; path=/; max-age=31536000; samesite=lax`;
  }
  const count = (f: MsFilter) => (f === "all" ? items.length : items.filter((it) => it.keys.state === f).length);
  const shown = sorted(items.filter((it) => matches(it.keys, query, filter)), sort);
  const narrowed = query.trim() !== "" || filter !== "all";
  const clear = () => { setQuery(""); setFilter("all"); };
  return (
    <>
      <div className="mb-2.5 flex flex-wrap items-center gap-x-3 gap-y-2">
        <span id="mslist-count" className="eyebrow flex-1 font-semibold" aria-live="polite">
          {narrowed
            ? <>מוצגים <span className="num">{shown.length}</span> מתוך <span className="num">{items.length}</span></>
            : <>כל כתבי היד · <span className="num">{items.length}</span></>}
        </span>
        <span className="relative flex w-[220px] items-center phone:order-2 phone:w-full">
          <Search size={18} strokeWidth={1.5} aria-hidden="true" className="pointer-events-none absolute start-3 text-muted" />
          <input type="search" className="select w-full ps-9 pe-9" value={query} onChange={(e) => setQuery(e.target.value)}
                 placeholder="חיפוש לפי שם" aria-label="חיפוש כתב יד לפי שם" enterKeyHint="search" />
          {query && (
            <button type="button" className="absolute end-1 grid h-9 w-9 place-items-center text-muted hover:text-ink"
                    onClick={() => setQuery("")} aria-label="ניקוי החיפוש" title="ניקוי החיפוש">
              <X size={16} strokeWidth={1.5} aria-hidden="true" />
            </button>
          )}
        </span>
        <select className="select phone:order-3 phone:min-w-0 phone:flex-1" value={filter} onChange={(e) => setFilter(e.target.value as MsFilter)} aria-label="סינון לפי מצב">
          {MS_FILTERS.map((f) => <option key={f.v} value={f.v}>{f.label} ({count(f.v)})</option>)}
        </select>
        <label className="flex items-center gap-2 phone:order-3 phone:min-w-0 phone:flex-1">
          <span className="text-[15px] text-muted phone:hidden">מיון</span>
          <select className="select phone:min-w-0 phone:flex-1" value={sort} onChange={(e) => pick(e.target.value)} aria-label="סדר הרשימה">
            {MS_SORTS.map((s) => <option key={s.v} value={s.v}>{s.label}</option>)}
          </select>
        </label>
        {/* On a phone: the count and the look on the first row, the search under them, then the two choices. */}
        <span className="phone:order-1"><MsViewSwitch initial={initialView} listId="mslist" /></span>
      </div>
      {shown.length === 0 && (
        <p className="alert text-muted" role="status">
          אין כתב יד שמתאים {query.trim() ? <>לחיפוש <bdi className="font-medium text-ink">{query.trim()}</bdi></> : null}
          {query.trim() && filter !== "all" ? " ו" : " "}{filter !== "all" ? <>למצב &quot;{MS_FILTERS.find((f) => f.v === filter)?.label}&quot;</> : null}.{" "}
          <button type="button" className="btn ms-2" onClick={clear}>הצגת כל כתבי היד</button>
        </p>
      )}
      <ul className="mscards" id="mslist" data-view={initialView} data-sort={sort} hidden={shown.length === 0}>
        {shown.map((it) => <li key={it.slug} className="mscard" data-slug={it.slug}>{it.card}</li>)}
      </ul>
    </>
  );
}
