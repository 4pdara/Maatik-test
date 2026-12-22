"use client";

import { createContext, useContext } from "react";
import type { Line, Page, Word } from "@/lib/types";
import { UNSURE_BELOW } from "@/lib/types";
import { cleanMarks, markTitle } from "@/lib/textmarks";

/** "ai": a correction the AI check offers, not decided yet. "aidoubt": one it offers only as a
 *  doubt (the AI was unsure, or a code gate held it back), not decided yet: amber, like the
 *  engine's doubts (the owner, 22.12.2026). */
export type Level = "high" | "check" | "ai" | "aidoubt";
export const isAiLevel = (l: Level | string) => l === "ai" || l === "aidoubt";
/** A correction the AI review of the page offers on a line (engine/maatik_engine/review.py),
 *  not taken or turned down yet: `from` as the line reads, `to` as the AI sees it in the scan.
 *  doubt: offered only as a doubt (gate: why). */
export interface AiSuggestion {
  id: string; from: string; to: string; why: string; kind_label: string; mechanical: boolean;
  doubt?: boolean; gate?: string;
}
/** A correction of the AI check that went into the line (taken by a person): what it replaced
 *  and why, for the soft highlight and its hover (the owner, 22.12.2026). */
export interface AiApplied { from: string; to: string; why: string; kind_label: string }
/** The engine's doubt marks for a page (per line, one entry per word the engine read), the
 *  words in the dictionary, which are never marked (as their dictionary form, see formOf), the
 *  AI review's offered corrections, per line id, and its corrections that were taken. */
export type DoubtMap = {
  marks: Page["doubt"]; known: Set<string>; ai?: Map<string, AiSuggestion[]>; applied?: Map<string, AiApplied[]>;
} | undefined;

/** A crossed-out word as the AI writes it in a correction ("~~אמר~~", rules v2): the text it puts
 *  in the line is the word itself; the strike is kept beside the text as an erased mark. */
export const STRIKE = /~~([^~]+?)~~/g;
export const plainOf = (to: string) => to.replace(STRIKE, "$1");
/** A correction's words as the AI wrote them, a crossed-out word shown struck (not the ~~ signs). */
export function ToText({ to }: { to: string }) {
  const parts = to.split(/(~~[^~]+?~~)/g).filter(Boolean);
  return <>{parts.map((p, i) => /^~~[^~]+~~$/.test(p)
    ? <s key={i} className="tmark-erased" title="מחיקה של הכותב">{p.slice(2, -2)}</s> : <span key={i}>{p}</span>)}</>;
}

/** A word as the dictionary keeps it (maatik_engine/doubt.py form): no niqqud, no punctuation
 *  at its ends, plain quote signs. */
export function formOf(word: string): string {
  return word.normalize("NFC").replace(/[\u0591-\u05C7]/g, "").trim()
    .replace(/^[.,:;!?()[\]]+|[.,:;!?()[\]]+$/g, "").replace(/\u05F4/g, '"').replace(/\u05F3/g, "'");
}
export const DoubtContext = createContext<DoubtMap>(undefined);

export interface Mark {
  text: string; level: Level; start: number; end: number; box: Word["box"]; alt: string[]; joined: boolean;
  /** A word the AI review says was read wrong, and what it reads there (level "ai" or "aidoubt"). */
  ai?: AiSuggestion;
}

/** A part of a line that a correction of the AI check changed (taken by a person). */
export interface AppliedMark { start: number; end: number; text: string; from: string; to: string; why: string; kind_label: string }

/** Where `words` stand in `text` as whole words, [start, end), the first time not inside one of
 *  `taken` (same rule as the engine's review._find); null when they are not there. */
export function findWords(text: string, words: string, taken: [number, number][] = []): [number, number] | null {
  if (!words) return null;
  for (let a = text.indexOf(words); a >= 0; a = text.indexOf(words, a + 1)) {
    const b = a + words.length;
    const before = a === 0 || /\s/.test(text[a - 1]);
    const after = b === text.length || /\s/.test(text[b]) || !/\p{L}/u.test(text[b]);
    if (before && after && !taken.some(([x, y]) => a < y && x < b)) return [a, b];
  }
  return null;
}

/** For each word the engine read (the line's words that have text), the index of the same word
 *  among the words of the text as it is now, or null (see matchWords). */
function engineAt(l: Line): { words: Word[]; toks: RegExpMatchArray[]; at: (number | null)[] } {
  const words = l.words.filter((w) => w.text.trim());
  const toks = [...l.text.matchAll(/\S+/g)];
  const same = l.text === l.engine_text;
  const at = same && toks.length === words.length ? words.map((_, i) => i) : matchWords(words.map((w) => w.text.trim()), toks.map((t) => t[0]));
  return { words, toks, at };
}

/** The place on the scan of the text [start, end) of a line: the box around the engine's words
 *  that are still there as the engine read them; null when none is. */
export function spanBox(l: Line, start: number, end: number): Word["box"] {
  const { words, toks, at } = engineAt(l);
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  words.forEach((w, i) => {
    const t = at[i] === null || at[i] === undefined ? undefined : toks[at[i]!];
    if (!t || t.index === undefined || !w.box || t.index < start || t.index + t[0].length > end) return;
    const [x, y, bw, bh] = w.box;
    x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x + bw); y1 = Math.max(y1, y + bh);
  });
  return x0 < x1 ? [x0, y0, x1 - x0, y1 - y0] : null;
}

/** The words of a line that the engine probably read wrong ("high") or that are worth a look
 *  ("check"), with where they sit in the line's text and the readings to offer for them (two
 *  words for one the engine read without the space between them). Only while the line is not
 *  approved, and only the words still as the engine read them: after one word is corrected (a
 *  suggestion taken, say, even one that cut a word in two), the others keep their marks. Without marks from
 *  the engine (pages recognised before doubt marks existed), the engine's low confidence is
 *  used, as before. */
export function wordMarks(l: Line, doubt: DoubtMap): Mark[] {
  if (l.status === "approved" || l.region === "decoration") return [];
  const out: Mark[] = l.source === "engine" ? dictionaryMarks(l, doubt) : [];
  // The AI review's corrections still offered on this line, on the words as they read now (the
  // owner, 15.12.2026: the AI marks the words read wrong in the model's own reading, also those
  // the dictionary does not mark). Where one falls on a word the dictionary marked, it takes
  // that word's place: it says what is written there.
  const sug = doubt?.ai?.get(l.id);
  if (!sug?.length) return out;
  const taken: [number, number][] = [];
  const ai: Mark[] = [];
  for (const s of sug) {
    const span = findWords(l.text, s.from, taken);
    if (!span) continue;
    taken.push(span);
    // The dictionary's readings of the same word stay with it (the suggestions list shows both
    // together, the AI's in its own colour: Moti Ovadia, 15.12.2026).
    const alt = [...new Set(out.filter((m) => m.start < span[1] && span[0] < m.end).flatMap((m) => m.alt))].filter((a) => a !== s.to);
    ai.push({ text: l.text.slice(span[0], span[1]), level: s.doubt ? "aidoubt" : "ai", start: span[0], end: span[1], box: spanBox(l, span[0], span[1]), alt, joined: false, ai: s });
  }
  return [...out.filter((m) => !ai.some((a) => m.start < a.end && a.start < m.end)), ...ai].sort((a, b) => a.start - b.start);
}

/** The parts of a line that corrections of the AI check changed, as the line reads now (the
 *  correction's words found again in the text; one that was edited away is not marked). From the
 *  line's own record (ai_fixes, kept on the page), with the reason from the review when the line
 *  record has none. On approved lines too: it says what the AI changed, it asks for nothing. */
export function appliedMarks(l: Line, doubt: DoubtMap): AppliedMark[] {
  const fixes = (l.ai_fixes ?? []).filter((f) => f.to && !f.kind.startsWith("signature"));
  if (!fixes.length || !l.text) return [];
  const known = doubt?.applied?.get(l.id) ?? [];
  const taken: [number, number][] = [];
  const out: AppliedMark[] = [];
  // The newest first: a later correction over an earlier one is the one that holds now.
  for (const f of [...fixes].reverse()) {
    const to = plainOf(f.to);
    const span = findWords(l.text, to, taken);
    if (!span) continue;
    taken.push(span);
    const r = known.find((k) => k.from === f.from && (k.to === f.to || plainOf(k.to) === to));
    out.push({ start: span[0], end: span[1], text: l.text.slice(span[0], span[1]), from: f.from, to: f.to,
               why: f.why || r?.why || "", kind_label: r?.kind_label ?? "" });
  }
  return out.sort((a, b) => a.start - b.start);
}

/** What the hover of a word the AI check changed says: what was there and why. */
export const appliedTitle = (m: Pick<AppliedMark, "from" | "why" | "kind_label">) =>
  `בדיקת AI שינתה. היה: "${m.from}"` + (m.kind_label ? ` · ${m.kind_label}` : "") + (m.why ? ` · ${m.why}` : "");

function dictionaryMarks(l: Line, doubt: DoubtMap): Mark[] {
  const marks = doubt?.marks?.[l.id];
  const same = l.text === l.engine_text;
  // Once the text was changed, word by word: each word the engine read keeps its mark while it
  // is still in the text as the engine read it, in order (a suggestion that cut a joined word
  // in two, say, leaves the other words of the line marked).
  const { words, toks, at } = engineAt(l);
  const out: Mark[] = [];
  words.forEach((w, i) => {
    const level: Level | null = marks
      ? (marks[i]?.level ?? null)
      : (w.doubtful || (w.confidence ?? 1) < UNSURE_BELOW ? "check" : null);
    if (!level || !/[א-ת]/.test(w.text) || doubt?.known.has(formOf(w.text))) return;
    const j = at[i];
    const t = j === null || j === undefined ? undefined : toks[j];
    if (!t || t.index === undefined) return;
    if (!same && t[0] !== w.text.trim()) return;
    out.push({ text: t[0], level, start: t.index, end: t.index + t[0].length, box: w.box, alt: marks?.[i]?.alt ?? [], joined: !!marks?.[i]?.joined });
  });
  return out;
}

/** For each word the engine read, the index of the same word in the line's text as it is now
 *  (the longest common run of words, in order), or null when it was changed or taken out. */
export function matchWords(engine: string[], now: string[]): (number | null)[] {
  const n = engine.length, m = now.length;
  const d = Array.from({ length: n + 1 }, () => new Array<number>(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--)
      d[i][j] = engine[i] === now[j] ? d[i + 1][j + 1] + 1 : Math.max(d[i + 1][j], d[i][j + 1]);
  const out: (number | null)[] = new Array(n).fill(null);
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (engine[i] === now[j]) { out[i] = j; i++; j++; }
    else if (d[i + 1][j] >= d[i][j + 1]) i++;
    else j++;
  }
  return out;
}

/** What a mark says: the AI review reads otherwise, probably wrong, worth a look, or two words read as one. */
export const markLabel = (m: Pick<Mark, "level" | "joined">) =>
  m.level === "aidoubt" ? "ספק של בדיקת AI" : m.level === "ai" ? "בדיקת AI" : m.joined ? "אולי חסר רווח" : m.level === "high" ? "כנראה שגוי" : "כדאי לבדוק";

/** The class of a marked word in text, and behind the text field. */
export const markClass = (level: Level) =>
  level === "aidoubt" ? "doubt-aiq" : level === "ai" ? "doubt-ai" : level === "high" ? "doubt-high" : "doubt-word";
export const fieldMarkClass = (level: Level) =>
  level === "aidoubt" ? "fmark fmark-aiq" : level === "ai" ? "fmark fmark-ai" : level === "high" ? "fmark fmark-high" : "fmark";

/** The dictionary's marks only: the words the dictionary and the engine are unsure of. */
export const dictionaryOnly = (marks: Mark[]) => marks.filter((m) => !isAiLevel(m.level));


/** Where the first marked word sits in the line's text, as [start, end), or null. */
export function firstDoubtSpan(l: Line, doubt: DoubtMap): [number, number] | null {
  const m = wordMarks(l, doubt)[0];
  return m ? [m.start, m.end] : null;
}

/** The line text with the marked words: red for "probably wrong", amber for "worth a look" and
 *  for the AI check's doubts, the AI check's offers dashed, and a soft highlight on what the AI
 *  check changed (its hover says what was there and why). Words nobody touched stay plain. */
export function MarkedText({ line }: { line: Line }) {
  const doubt = useContext(DoubtContext);
  const marks = wordMarks(line, doubt);
  const applied = appliedMarks(line, doubt).filter((a) => !marks.some((m) => m.start < a.end && a.start < m.end));
  if (!line.text) return <span className="text-muted">(שורה ריקה)</span>;
  const tm = cleanMarks(line.text, line.marks) ?? [];
  if (!marks.length && !tm.length && !applied.length) return <>{line.text}</>;
  // Cut the text at the ends of every mark of all kinds (doubt, AI changes, erased words / holes).
  const cuts = new Set<number>([0, line.text.length]);
  for (const m of [...marks, ...tm, ...applied]) { cuts.add(m.start); cuts.add(m.end); }
  const at = [...cuts].sort((a, b) => a - b);
  const out: React.ReactNode[] = [];
  for (let i = 0; i < at.length; i++) {
    for (const p of tm) if (p.start === p.end && p.start === at[i])
      out.push(<span key={`p${i}${p.kind}`} className={`tmark-text tmark-${p.kind} tmark-point`} title={markTitle(p)} role="img" aria-label={markTitle(p)} />);
    if (i === at.length - 1) break;
    const a = at[i], b = at[i + 1], text = line.text.slice(a, b);
    const d = marks.find((m) => m.start <= a && b <= m.end);
    const ap = applied.find((m) => m.start <= a && b <= m.end);
    const t = tm.find((m) => m.start < m.end && m.start <= a && b <= m.end);
    let node: React.ReactNode = text;
    if (d) node = <span className={markClass(d.level)} title={d.ai ? `${markLabel(d)}: ${d.ai.to}${d.ai.why ? ` · ${d.ai.why}` : ""}` : markLabel(d)}>{node}</span>;
    else if (ap) node = <span className="ai-applied" title={appliedTitle(ap)}>{node}</span>;
    if (t) node = <span className={`tmark-text tmark-${t.kind}`} title={markTitle(t)}>{node}</span>;
    out.push(<span key={`s${i}`}>{node}</span>);
  }
  return <>{out}</>;
}
