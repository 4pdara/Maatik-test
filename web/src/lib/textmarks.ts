// Erased words and holes the proofreader marks inside a line's text (engine/maatik_engine/textmarks.py).
// The marks live beside the text, never inside it (docs/SPEC.md): the signs are added on export.
import type { Line, TextMark, TextMarkKind } from "./types";

export const TEXT_MARK_LABEL: Record<TextMarkKind, string> = { erased: "מחיקה", hole: "חור בנייר" };

/** Where `t` stands in `text`: at `start` if it is still there, else the nearest place it is. */
function place(text: string, t: string, start: number): [number, number] | null {
  if (text.slice(start, start + t.length) === t) return [start, start + t.length];
  let best = -1;
  for (let a = text.indexOf(t); a >= 0; a = text.indexOf(t, a + 1)) {
    if (best < 0 || Math.abs(a - start) < Math.abs(best - start)) best = a;
  }
  return best >= 0 ? [best, best + t.length] : null;
}

/** The marks that still fit `text`, in text order and without overlaps (same rule as the
 *  engine's textmarks.clean); undefined when none is left. */
export function cleanMarks(text: string, marks: TextMark[] | undefined): TextMark[] | undefined {
  if (!marks?.length) return undefined;
  const out: TextMark[] = [];
  for (const m of marks) {
    if (m.kind !== "erased" && m.kind !== "hole") continue;
    let s = m.start, e = m.end;
    const t = typeof m.t === "string" ? m.t : text.slice(s, e);
    if (t) {
      const at = place(text, t, s);
      if (!at) continue;
      [s, e] = at;
    } else {
      s = e = Math.max(0, Math.min(s, text.length));
    }
    out.push({ ...m, start: s, end: e, t });
  }
  out.sort((a, b) => a.start - b.start || a.end - b.end);
  const kept: TextMark[] = [];
  for (const m of out) {
    const last = kept[kept.length - 1];
    if (last && (m.start < last.end || (m.start === m.end && last.start === last.end && m.start === last.start))) continue;
    kept.push(m);
  }
  return kept.length ? kept : undefined;
}

/** After the text changed from `before` to `after` by one edit (typing, a paste, a replace),
 *  the marks moved with it: the changed part is found as what lies between the common start
 *  and the common end. A mark the edit went into keeps the text that is left of it. */
export function moveMarks(before: string, after: string, marks: TextMark[] | undefined): TextMark[] | undefined {
  if (!marks?.length || before === after) return cleanMarks(after, marks);
  let p = 0;
  while (p < before.length && p < after.length && before[p] === after[p]) p++;
  let q = 0;
  while (q < before.length - p && q < after.length - p && before[before.length - 1 - q] === after[after.length - 1 - q]) q++;
  const oldEnd = before.length - q, delta = after.length - before.length;
  // The start of a mark (or a point) right where text was typed stays after the new text; its
  // end stays before it: typing beside a mark does not make the mark longer.
  const startAt = (i: number) => (i >= oldEnd ? i + delta : i <= p ? i : p);
  const endAt = (i: number) => (i <= p ? i : i >= oldEnd ? i + delta : oldEnd + delta);
  const moved = marks.map((m) => {
    const s = startAt(m.start);
    const e = m.start === m.end ? s : Math.max(s, endAt(m.end));
    return { ...m, start: s, end: e, t: after.slice(s, e) };
  // A word mark whose whole text was deleted goes with it.
  }).filter((m, i) => m.end > m.start || marks[i].start === marks[i].end);
  return cleanMarks(after, moved);
}

/** For each line whose text changed while its marks stayed as they were, its marks moved with
 *  the text (Editor's change()). Lines that came with their own marks (an undo, a mark just set)
 *  are left as they are. */
export function carryMarks(prev: Line[], next: Line[]): Line[] {
  const old = new Map(prev.map((l) => [l.id, l]));
  return next.map((l) => {
    const o = old.get(l.id);
    if (!l.marks?.length || !o || o.text === l.text || o.marks !== l.marks) return l;
    const marks = moveMarks(o.text, l.text, l.marks);
    return { ...l, marks };
  });
}

/** Add a mark on [start, end) of the line's text, or take it off when the same kind already
 *  covers that place. Spaces at the ends of the selection are left out. Returns the new marks
 *  and whether a mark was added. */
export function toggleMark(line: Line, kind: TextMarkKind, start: number, end: number, box: TextMark["box"]):
  { marks: TextMark[] | undefined; added: boolean } {
  const text = line.text;
  let s = Math.max(0, Math.min(start, end, text.length)), e = Math.min(text.length, Math.max(start, end));
  while (s < e && /\s/.test(text[s])) s++;
  while (e > s && /\s/.test(text[e - 1])) e--;
  const cur = cleanMarks(text, line.marks) ?? [];
  const hit = cur.filter((m) => m.start === m.end || s === e
    ? m.start <= e && s <= m.end   // a point touches what it stands beside
    : m.start < e && s < m.end);
  if (hit.some((m) => m.kind === kind)) {
    const rest = cur.filter((m) => !hit.includes(m) || m.kind !== kind);
    return { marks: rest.length ? rest : undefined, added: false };
  }
  // Another kind in the way gives up its place to the new mark.
  const rest = cur.filter((m) => !hit.includes(m));
  const mark: TextMark = { kind, start: s, end: e, t: text.slice(s, e), ...(box ? { box } : {}) };
  return { marks: cleanMarks(text, [...rest, mark]), added: true };
}

/** The pieces of a text for drawing it with its marks: plain runs and marked runs (a point
 *  mark is a run with no text). */
export function markedRuns(text: string, marks: TextMark[] | undefined): { text: string; mark?: TextMark }[] {
  const ms = cleanMarks(text, marks) ?? [];
  const out: { text: string; mark?: TextMark }[] = [];
  let at = 0;
  for (const m of ms) {
    if (m.start > at) out.push({ text: text.slice(at, m.start) });
    out.push({ text: text.slice(m.start, m.end), mark: m });
    at = m.end;
  }
  if (at < text.length || !out.length) out.push({ text: text.slice(at) });
  return out;
}

export const markTitle = (m: TextMark) =>
  m.kind === "erased" ? (m.t ? `מחיקה: "${m.t}"` : "מחיקה שאי אפשר לקרוא") : (m.t ? `חור בנייר: "${m.t}" הושלם` : "חור בנייר");

/** The marks of lines joined into one, their texts joined with a space (empty texts left out),
 *  as Editor's joined() does. */
export function joinMarks(pieces: Line[]): TextMark[] | undefined {
  const out: TextMark[] = [];
  let off = 0;
  for (const p of pieces) {
    if (!p.text.trim()) continue;
    for (const m of cleanMarks(p.text, p.marks) ?? []) out.push({ ...m, start: m.start + off, end: m.end + off });
    off += p.text.length + 1;
  }
  return out.length ? out : undefined;
}

/** The marks of a line that fall in one piece of its text, when the line is cut in two: the
 *  piece is looked for in the text from `from` on; marks across the cut are left out. */
export function pieceMarks(full: string, marks: TextMark[] | undefined, piece: string, from = 0): TextMark[] | undefined {
  const ms = cleanMarks(full, marks);
  const trimmed = piece.trim();
  if (!ms || !trimmed) return undefined;
  const at = full.indexOf(trimmed, from);
  if (at < 0) return undefined;
  const lead = piece.indexOf(trimmed);
  const end = at + trimmed.length;
  // A point at the cut goes with the piece that starts there.
  const out = ms.filter((m) => m.start >= at && m.end <= end && !(m.start === m.end && m.start === end && end < full.trimEnd().length))
    .map((m) => ({ ...m, start: m.start - at + lead, end: m.end - at + lead }));
  return cleanMarks(piece, out);
}
