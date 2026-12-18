import type { Line } from "./types";

/** Levenshtein distance between two strings (characters). */
export function editDistance(a: string, b: string): number {
  if (a === b) return 0;
  if (a.length < b.length) [a, b] = [b, a];
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++) {
      cur.push(Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)));
    }
    prev = cur;
  }
  return prev[b.length];
}

const norm = (s: string) => s.normalize("NFC").replace(/[״“”]/g, '"').replace(/[׳‘’]/g, "'")
  .replace(/\s+/g, " ").trim();

/** How far a line's text is from what the engine read on it (0 = the same, 1 = nothing alike). */
export function textVsReading(l: Line): number | null {
  const t = norm(l.text ?? ""), e = norm(l.engine_text ?? "");
  if (!t || !e) return null;
  return editDistance(e, t) / Math.max(t.length, e.length);
}

/** A waiting line whose text is very far from what the engine read on that same line: most
 *  likely text of another line put on it (a transcription split wrong), or the wrong line typed.
 *  Read lines differ from the right text by 10-30% (worse hands up to about half); text of a
 *  neighbouring line differs by 60% and more (check_import, 06.12.2026). */
export const SUSPECT_FROM = 0.6;
/** A page counts as "slipped" from this many suspect lines, and at least this share of its main lines.
 *  Same numbers as engine/maatik_engine/placement.py. */
export const PAGE_OFF_LINES = 3;
export const PAGE_OFF_SHARE = 0.15;
export function suspectPlacement(l: Line): boolean {
  if (l.status === "approved" || l.source !== "engine" || l.region !== "main") return false;
  if (l.unplaced) return true;
  if ((l.text ?? "").replace(/\s/g, "").length < 6 || (l.engine_text ?? "").replace(/\s/g, "").length < 6) return false;
  const d = textVsReading(l);
  return d !== null && d >= SUSPECT_FROM;
}
