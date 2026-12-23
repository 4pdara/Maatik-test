"use client";

import { createContext, useContext } from "react";
import type { Line, Page, Word } from "@/lib/types";
import { UNSURE_BELOW } from "@/lib/types";
import { cleanMarks, markTitle } from "@/lib/textmarks";

/** Who marked a word, and how sure (the owner, 22-23.12.2026: every source highlighted, each in
 *  its own shape, with a hover saying who marked it and why):
 *  "high", "check": the engine's own doubt (a solid line under the word, red or amber);
 *  "ai": a correction the AI check offers, not decided yet (a dashed line, the accent colour);
 *  "aidoubt": one the AI itself is unsure of (a dashed amber line on amber);
 *  "code": a doubt of a code check: the AI's correction a code gate held back (it touches a
 *  number, the engine's image fit says no, ...) or the code's own offer (abbreviation marks):
 *  a double amber line, no fill. */
export type Level = "high" | "check" | "ai" | "aidoubt" | "code";
export const isAiLevel = (l: Level | string) => l === "ai" || l === "aidoubt" || l === "code";
/** Why a code gate held a correction back as a doubt (engine/maatik_engine/fix_gates.py, learning.py, abbrev.py). */
export const GATE_LABEL: Record<string, string> = {
  ai_doubt: "ה-AI עצמו לא בטוח",
  big_change: "משנה יותר מחצי האותיות",
  number: "נוגע במספר או במראה מקום",
  dictionary: "מחליף מילה שכבר אושרה בכתב היד במילה שלא",
  kind_off: "סוג תיקון שנדחה הרבה בכתב היד הזה",
  engine_sure: "המנוע בטוח במילה",
  engine_score: "המנוע מוצא שהתיקון לא מתאים לתמונה",
  ambiguous: "המילה מופיעה בשורה יותר מפעם אחת",
  abbreviation: "סימן ראשי תיבות שונה ממה שבשאר כתב היד",
};
/** The code's own offers (not the AI's): their gate names the check that made them. */
export const CODE_OFFERS = new Set(["abbreviation"]);
/** The level of an AI check item not decided yet. */
export const levelOf = (s: Pick<AiSuggestion, "doubt" | "gate">): Level =>
  !s.doubt ? "ai" : !s.gate || s.gate === "ai_doubt" ? "aidoubt" : "code";
/** A correction the AI review of the page offers on a line (engine/maatik_engine/review.py),
 *  not taken or turned down yet: `from` as the line reads, `to` as the AI sees it in the scan.
 *  doubt: offered only as a doubt (gate: why). */
export interface AiSuggestion {
  id: string; from: string; to: string; why: string; kind_label: string; mechanical: boolean;
  doubt?: boolean; gate?: string;
}
/** A correction of the AI check that went into the line (taken by a person): what it replaced
 *  and why, for the soft highlight and its hover (the owner, 22.12.2026). */
export interface AiApplied { id?: string; from: string; to: string; why: string; kind_label: string; gate?: string }
/** The engine's doubt marks for a page (per line, one entry per word the engine read), the
 *  words in the dictionary, which are never marked (as their dictionary form, see formOf), the
 *  AI review's offered corrections, per line id, and its corrections that were taken. */
export type DoubtMap = {
  marks: Page["doubt"]; known: Set<string>; ai?: Map<string, AiSuggestion[]>; applied?: Map<string, AiApplied[]>;
  /** false: the engine's own doubt marks are hidden (the switch in the key), the AI's and the code
   *  checks' stay. onEngine turns them on or off. */
  engine?: boolean; onEngine?: (on: boolean) => void;
  /** Take (true) or turn down / take back (false) one correction of the AI; take back every
   *  change of the AI in a line. Right on the transcription (23.12.2026). aiBusy: one is under way. */
  onAi?: (s: AiSuggestion, take: boolean) => void; onAiAll?: (lineId: string) => void; aiBusy?: boolean;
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
export interface AppliedMark {
  start: number; end: number; text: string; from: string; to: string; why: string; kind_label: string;
  /** "code": the code's own offer (abbreviation marks) went in; "ai": the AI's. */
  source: "ai" | "code";
  /** Where it was on the scan: the engine's words it replaced, or null. */
  box: Word["box"];
  /** The review item, to take it back (undo); none when the review no longer has it. */
  id?: string;
}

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
  if (l.region === "decoration") return [];
  // An approved line keeps no doubt of the engine (a person read it), but the AI check reads
  // approved lines too, and what it still offers there is shown (the owner, 13.12.2026).
  const out: Mark[] = l.source === "engine" && l.status !== "approved" && doubt?.engine !== false ? dictionaryMarks(l, doubt) : [];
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
    ai.push({ text: l.text.slice(span[0], span[1]), level: levelOf(s), start: span[0], end: span[1], box: spanBox(l, span[0], span[1]), alt, joined: false, ai: s });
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
    const gate = f.gate ?? r?.gate;
    out.push({ start: span[0], end: span[1], text: l.text.slice(span[0], span[1]), from: f.from, to: f.to,
               why: f.why || r?.why || "", kind_label: r?.kind_label ?? "",
               source: gate && CODE_OFFERS.has(gate) ? "code" : "ai", box: engineBox(l, f.from), id: r?.id });
  }
  return out.sort((a, b) => a.start - b.start);
}

/** Where the engine's words `words` stood on the scan (the words a correction replaced): the box
 *  around the first run of the engine's words that reads them, or null. */
export function engineBox(l: Line, words: string): Word["box"] {
  const ws = l.words.filter((w) => w.text.trim());
  const want = words.split(/\s+/).filter(Boolean);
  if (!want.length) return null;
  for (let i = 0; i + want.length <= ws.length; i++) {
    if (!want.every((t, j) => ws[i + j].text.trim() === t)) continue;
    const bs = ws.slice(i, i + want.length).map((w) => w.box).filter((b): b is [number, number, number, number] => !!b);
    if (!bs.length) return null;
    const x0 = Math.min(...bs.map((b) => b[0])), y0 = Math.min(...bs.map((b) => b[1]));
    const x1 = Math.max(...bs.map((b) => b[0] + b[2])), y1 = Math.max(...bs.map((b) => b[1] + b[3]));
    return [x0, y0, x1 - x0, y1 - y0];
  }
  return null;
}

/** Who changed it, in a few words. */
export const appliedLabel = (m: Pick<AppliedMark, "source">) => m.source === "code" ? "בדיקת קוד שינתה" : "ה-AI שינה";
/** What the hover of a word the AI check changed says: who, what was there and why. */
export const appliedTitle = (m: Pick<AppliedMark, "from" | "why" | "kind_label" | "source">) =>
  `${appliedLabel(m)}. היה: "${m.from}"` + (m.kind_label ? ` · ${m.kind_label}` : "") + (m.why ? ` · ${m.why}` : "");
export const appliedClass = (m: Pick<AppliedMark, "source">) => m.source === "code" ? "code-applied" : "ai-applied";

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

/** What a mark says, with who marked it: the AI offers another reading or is unsure, a code
 *  check held the AI back or offers its own, or the engine is unsure (probably wrong, worth a
 *  look, or two words read as one). */
export const markLabel = (m: Pick<Mark, "level" | "joined"> & { ai?: Pick<AiSuggestion, "gate"> }) =>
  m.level === "code" ? (m.ai?.gate && CODE_OFFERS.has(m.ai.gate) ? "ספק של בדיקת קוד" : "בדיקת קוד עצרה את ה-AI")
  : m.level === "aidoubt" ? "ספק של ה-AI" : m.level === "ai" ? "הצעה של ה-AI"
  : m.joined ? "המנוע: אולי חסר רווח" : m.level === "high" ? "המנוע: כנראה שגוי" : "המנוע: כדאי לבדוק";
/** The hover of a marked word: who marked it, what they read there and why. */
export function markHover(m: Pick<Mark, "level" | "joined" | "alt" | "ai">): string {
  const s = m.ai;
  if (!s) return markLabel(m) + (m.alt.length ? ` · אולי: ${m.alt.slice(0, 3).join(", ")}` : "");
  const to = `"${plainOf(s.to)}"`;
  const why = s.why ? ` · ${s.why}` : "";
  if (m.level === "code") {
    const gate = GATE_LABEL[s.gate ?? ""] ?? s.gate ?? "";
    return s.gate && CODE_OFFERS.has(s.gate) ? `ספק של בדיקת קוד: אולי ${to} · ${gate}`
      : `בדיקת קוד עצרה הצעה של ה-AI: ${to} · ${gate}${why}`;
  }
  return m.level === "aidoubt" ? `ספק של ה-AI: אולי ${to}${why}` : `הצעה של ה-AI: ${to}${why}`;
}

/** The class of a marked word in text, and behind the text field. */
export const markClass = (level: Level) =>
  level === "code" ? "doubt-code" : level === "aidoubt" ? "doubt-aiq" : level === "ai" ? "doubt-ai" : level === "high" ? "doubt-high" : "doubt-word";
export const fieldMarkClass = (level: Level) =>
  level === "code" ? "fmark fmark-code" : level === "aidoubt" ? "fmark fmark-aiq" : level === "ai" ? "fmark fmark-ai" : level === "high" ? "fmark fmark-high" : "fmark";
/** The class of the line under a word on the scan, per level, and for a change that went in. */
export const scanClass = (level: Level | "applied" | "codeapplied") =>
  level === "applied" ? "wbox-applied" : level === "codeapplied" ? "wbox-codeapplied" : level === "code" ? "wbox-code"
  : level === "aidoubt" ? "wbox-aiq" : level === "ai" ? "wbox-ai" : level === "high" ? "wbox-high" : "wbox";
/** Every mark of a line on the scan: the doubts and offers (wordMarks), and where the changes that
 *  went in were (the engine's words they replaced), not under a doubt mark. */
export function scanMarks(l: Line, doubt: DoubtMap): { box: [number, number, number, number]; level: Level | "applied" | "codeapplied" }[] {
  const ms = wordMarks(l, doubt).filter((m) => m.box).map((m) => ({ box: m.box!, level: m.level as Level | "applied" | "codeapplied" }));
  const ap = appliedMarks(l, doubt).filter((a) => a.box)
    .map((a) => ({ box: a.box!, level: (a.source === "code" ? "codeapplied" : "applied") as "applied" | "codeapplied" }))
    .filter((a) => !ms.some((m) => m.box[0] < a.box[0] + a.box[2] && a.box[0] < m.box[0] + m.box[2]));
  return [...ms, ...ap];
}

/** The key to the marks of a line (or a page): each kind that is there, with who marked it. */
export function MarkKey({ levels, applied, className = "" }: { levels: Set<string>; applied: Set<string>; className?: string }) {
  const doubt = useContext(DoubtContext);
  const k = (cls: string, label: string) => (
    <span key={cls} className="inline-flex items-center gap-1.5"><span className={`${cls} font-text text-[15px] text-ink`}>מילה</span>{label}</span>);
  const items = [
    levels.has("ai") && k("doubt-ai", "הצעה של ה-AI"),
    levels.has("aidoubt") && k("doubt-aiq", "ספק של ה-AI"),
    levels.has("code") && k("doubt-code", "ספק של בדיקת קוד"),
    applied.has("ai") && k("ai-applied", "ה-AI שינה"),
    applied.has("code") && k("code-applied", "בדיקת קוד שינתה"),
    levels.has("high") && k("doubt-high", "המנוע: כנראה שגוי"),
    levels.has("check") && k("doubt-word", "המנוע: כדאי לבדוק"),
  ].filter(Boolean);
  // The switch for the engine's marks: where it marks something here, or while they are hidden.
  const hidden = doubt?.engine === false;
  const sw = doubt?.onEngine && (hidden || levels.has("high") || levels.has("check")) && (
    <button key="sw" type="button" role="switch" aria-checked={!hidden} onClick={() => doubt.onEngine!(hidden)}
            className="btn btn-quiet ms-auto min-h-7 gap-1.5 px-1.5 text-[13px] text-muted hover:text-ink"
            title={hidden ? "להציג שוב את הספקות של המנוע" : "להסתיר את הספקות של המנוע; הסימונים של ה-AI ושל בדיקות הקוד נשארים"}>
      <span className={`engine-switch ${hidden ? "" : "on"}`} aria-hidden="true" />סימוני המנוע
    </button>
  );
  if (!items.length && !sw) return null;
  return <div className={`flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-muted ${className}`} aria-label="מקרא הסימונים">{items}{sw}</div>;
}

/** The dictionary's marks only: the words the dictionary and the engine are unsure of. */
export const dictionaryOnly = (marks: Mark[]) => marks.filter((m) => !isAiLevel(m.level));


/** Where the first marked word sits in the line's text, as [start, end), or null. */
export function firstDoubtSpan(l: Line, doubt: DoubtMap): [number, number] | null {
  const m = wordMarks(l, doubt)[0];
  return m ? [m.start, m.end] : null;
}

/** The line text with the marked words, each source in its own shape (see Level), and a highlight
 *  on what the AI check or a code check changed. Every hover says who marked it and why. Words
 *  nobody touched stay plain. */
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
    // What the AI (or a code check) reads there, small above the word, so the fix is seen
    // without opening the line (the owner, 23.12.2026).
    if (d) node = d.ai && b === d.end
      ? <ruby className="ai-ruby"><span className={markClass(d.level)} title={markHover(d)}>{node}</span><rt className={`ai-to ai-to-${d.level}`}>{plainOf(d.ai.to)}</rt></ruby>
      : <span className={markClass(d.level)} title={markHover(d)}>{node}</span>;
    else if (ap) node = <span className={appliedClass(ap)} title={appliedTitle(ap)}>{node}</span>;
    if (t) node = <span className={`tmark-text tmark-${t.kind}`} title={markTitle(t)}>{node}</span>;
    out.push(<span key={`s${i}`}>{node}</span>);
  }
  return <>{out}</>;
}
