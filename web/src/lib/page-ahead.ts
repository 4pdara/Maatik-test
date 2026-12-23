// The text of pages brought ahead or just left, in this tab's memory: shown at once when the page is
// opened, while the engine is asked again (Editor.tsx).
import { getPage } from "./api";
import type { Page } from "./types";

const kept = new Map<string, Page>();
const MOST = 12;
/** Whose text: `numbering` counts the times the manuscript's pages were numbered again, after which
 *  the same number is another page. */
export interface Which { slug: string; page: number; numbering?: number }
const key = (w: Which) => `${w.slug}/${w.page}/${w.numbering ?? 0}`;

export function keepPage(w: Which, p: Page) {
  kept.delete(key(w));
  kept.set(key(w), p);
  if (kept.size > MOST) kept.delete(kept.keys().next().value!);
}

export const keptPage = (w: Which): Page | null => kept.get(key(w)) ?? null;

export const forgetPage = (w: Which) => { kept.delete(key(w)); };

/** Bring a page's text ahead, once. A failure costs nothing: it is asked for when opened. */
export async function bringPage(w: Which) {
  if (kept.has(key(w))) return;
  try { keepPage(w, await getPage(w.slug, w.page)); } catch { /* asked for when opened */ }
}
