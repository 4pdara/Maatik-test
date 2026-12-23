/** How the manuscripts list is ordered (MsList), kept in a cookie so the server draws the list in
 *  that order. Not in the "use client" file: a server component would get a client reference there. */
export type MsSort = "updated" | "created-new" | "created-old" | "name" | "done-most" | "done-least" | "left-most";
export const MS_SORT_COOKIE = "maatik-home-sort";
export const MS_SORT_DEFAULT: MsSort = "updated";

export const MS_SORTS: { v: MsSort; label: string }[] = [
  { v: "updated", label: "עודכן לאחרונה" },
  { v: "created-new", label: "נוסף לאחרונה" },
  { v: "created-old", label: "נוסף ראשון" },
  { v: "name", label: "שם, א עד ת" },
  { v: "done-most", label: "הכי מוגה" },
  { v: "done-least", label: "הכי פחות מוגה" },
  { v: "left-most", label: "הכי הרבה שורות להגהה" },
];

export function asSort(v: string | undefined): MsSort {
  return MS_SORTS.some((s) => s.v === v) ? (v as MsSort) : MS_SORT_DEFAULT;
}

/** Where a manuscript stands, as its card's chip says (null: not summed up yet). */
export type MsState = "unread" | "none" | "progress" | "done";
export type MsFilter = "all" | MsState;
export const MS_FILTERS: { v: MsFilter; label: string }[] = [
  { v: "all", label: "כל המצבים" },
  { v: "none", label: "טרם הוגה" },
  { v: "progress", label: "בהגהה" },
  { v: "done", label: "הוגה" },
  { v: "unread", label: "לא זוהה" },
];

/** What each manuscript is sorted and filtered by. Times are ISO strings or null (not known);
 *  share is the part of its lines that is approved, 0..1, and left the lines not approved yet,
 *  both null when it has no recognised lines. */
export interface SortKeys { name: string; slug: string; created: string | null; updated: string | null; share: number | null; left: number | null; state: MsState | null }

/** For finding a name: no vowel points or cantillation, one kind of quote mark, any case. */
export function plain(s: string): string {
  return s.normalize("NFC").replace(/[\u0591-\u05C7]/g, "").replace(/[״"׳'`]/g, "").replace(/\s+/g, " ").trim().toLowerCase();
}

/** The manuscripts that the search words and the state leave. */
export function matches(k: SortKeys, query: string, filter: MsFilter): boolean {
  if (filter !== "all" && k.state !== filter) return false;
  const q = plain(query);
  return !q || plain(k.name).includes(q) || k.slug.toLowerCase().includes(q);
}

const byName = (a: SortKeys, b: SortKeys) => a.name.localeCompare(b.name, "he", { numeric: true, sensitivity: "base" });

/** Missing values always go last, whichever way the list runs; ties go by name. */
function last<T>(a: T | null, b: T | null, cmp: (x: T, y: T) => number): number {
  if (a == null && b == null) return 0;
  if (a == null) return 1;
  if (b == null) return -1;
  return cmp(a, b);
}

export function compare(sort: MsSort, a: SortKeys, b: SortKeys): number {
  const up = <T extends string | number>(x: T, y: T) => (x < y ? -1 : x > y ? 1 : 0);
  const down = <T extends string | number>(x: T, y: T) => up(y, x);
  const first =
    sort === "updated" ? last(a.updated, b.updated, down)
    : sort === "created-new" ? last(a.created, b.created, down)
    : sort === "created-old" ? last(a.created, b.created, up)
    : sort === "done-most" ? last(a.share, b.share, down)
    : sort === "done-least" ? last(a.share, b.share, up)
    : sort === "left-most" ? last(a.left, b.left, down)
    : 0;
  return first || byName(a, b);
}

export function sorted<T extends { keys: SortKeys }>(items: T[], sort: MsSort): T[] {
  return [...items].sort((a, b) => compare(sort, a.keys, b.keys));
}
