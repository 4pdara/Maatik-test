"use client";

import { useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Check, ChevronLeft, ChevronRight, BookPlus, CircleDashed, CircleHelp, Combine, Crop, ListOrdered, FileText, MoreHorizontal, Plus, Scissors, Strikethrough, Tag, Trash2, X, Undo2 } from "lucide-react";
import type { Line, Region } from "@/lib/types";
import { REGION_LABEL } from "@/lib/types";
import { DoubtContext, ToText, dictionaryOnly, markClass, markLabel, wordMarks, type AiSuggestion } from "../doubt";
import { useNarrow } from "../StripView";
import { createPortal } from "react-dom";
import { ICON } from "./shared";
import { ModelReading } from "./LineList";
import { keep } from "./LineField";

export function LineActions({ line, index, total, onMoveTo, attach, column, onApprove, onUnsure, onPrev, onNext, onMissing, onDelete, onRegion, onUndo, onMergeNext, onMergePick, onSplit, onBox, onOrder, span, windowHint, onPickWord, onReplaceWord, onAddWord, onAi, onMarkText, aiBusy = false, fixedBar = false, mobileExtra, dense = false, slim = false, words = true }: {
  line: Line; index: number; total: number;
  /** Move this line to another number on the page (the others keep their order). */
  onMoveTo?: (n: number) => void;
  /** A word between the lines: the number of the line it belongs to (or none), and a choice. */
  attach?: { value: number | null; set: (n: number | null) => void };
  /** The line's column: set by hand, or found automatically (shown as "auto: …"). */
  column?: { value: "R" | "L" | "full" | null; auto: "R" | "L" | "full"; set: (c: "R" | "L" | "full" | null) => void };
  onApprove: () => void; onUnsure: () => void; onPrev: () => void;
  /** Mark the selected words (or the place of the cursor) as erased by the writer, or as a hole in the paper. */
  onMarkText?: (kind: "erased" | "hole") => void;
  onMissing: () => void; onDelete: () => void; onRegion: (r: Region) => void; onUndo: () => void;
  onMergeNext: () => void; onMergePick: () => void; onSplit: () => void; onBox?: () => void; onOrder?: () => void;
  /** Where the transcription starts and ends: is this line marked as either, and the marking. */
  span?: { start: boolean; end: boolean; mark: (which: "start" | "end", on: boolean) => void };
  /** This line is one piece of a line cut by a window in the writing. */
  windowHint?: { numbers: number[]; onMerge: () => void } | null;
  /** Select a word in the field, so typing replaces it. */
  onPickWord: (span: [number, number]) => void;
  /** Put a suggested reading in place of a marked word. */
  onReplaceWord?: (span: [number, number], text: string) => void;
  /** The marked word is correct: into the dictionary, so it is not marked again. */
  onAddWord?: (word: string) => void;
  /** A correction the AI review offers on a word of the line: take it, or turn it down. */
  onAi?: (s: AiSuggestion, take: boolean) => void;
  aiBusy?: boolean;
  /** On a phone: the actions in a bar fixed above the bottom bar (the line view). */
  fixedBar?: boolean; onNext?: () => void; mobileExtra?: React.ReactNode;
  /** Beside the whole scan ("the page and the scan"): little above the line's actions, so each
   *  line stays level with its line on the scan. The window note is in the page's bar, and the
   *  doubtful words open on a click. */
  dense?: boolean;
  /** The toolbox is beside the work (a computer): under the line only approve and back; the
   *  rest of the line's tools are in the toolbox (the owner, 13.12.2026: no menus under the line). */
  slim?: boolean;
  /** False: the marked words and their suggestions are shown elsewhere (the suggestions column
   *  beside the writing, line facing line on a computer), so not under the line. */
  words?: boolean;
}) {
  const doubt = useContext(DoubtContext);
  const allMarks = words ? wordMarks(line, doubt) : [];
  const marks = dictionaryOnly(allMarks);
  const aiMarks = allMarks.filter((m) => m.ai);
  const next = Math.min(index + 2, total);
  const [showWords, setShowWords] = useState(false);
  return (
    <div className={dense ? "grid gap-2" : "grid gap-3"}>
      {dense && allMarks.length > 0 && (
        <button type="button" className="link justify-self-start text-[15px]" aria-expanded={showWords} onClick={() => setShowWords((v) => !v)}>
          {allMarks.length === 1 ? "מילה אחת מסומנת" : <><span className="num">{allMarks.length}</span> מילים מסומנות</>}
          {showWords ? " · הסתר" : marks.some((m) => m.alt.length) || aiMarks.length ? " · הצג עם הצעות" : " · הצג לבחירה"}
        </button>
      )}
      {!dense && windowHint && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border border-line bg-surface px-3 py-2 text-[15px]">
          <span className="min-w-0 flex-[1_1_240px]">
            שורות <span className="num">{windowHint.numbers.join(" ו-")}</span> נראות כמו שורה אחת עם חלון באמצע (רווח בכתב).
          </span>
          <button className="btn" onClick={windowHint.onMerge}><Combine {...ICON} /> אחד לשורה אחת</button>
        </div>
      )}
      {marks.length > 0 && (!dense || showWords) && (
        <div className="grid gap-2.5 border border-line bg-surface px-4 py-3">
          <p className="m-0">
            {marks.length === 1 ? "המנוע לא בטוח במילה אחת בשורה." : <>המנוע לא בטוח ב-<span className="num">{marks.length}</span> מילים בשורה.</>}
            {" "}מה כתוב שם? <span className="eyebrow">לחיצה על המילה בוחרת אותה בשדה, וההקלדה מחליפה אותה{marks.some((m) => m.alt.length) ? ". לחיצה על הצעה שמה אותה במקום המילה (Ctrl+Z מחזיר)" : ""}{onAddWord ? '. מילה נכונה שסומנה: "הוסף למילון" (Alt+4)' : ""}.</span>
          </p>
          <div className={marks.some((m) => m.alt.length) ? "grid gap-2" : "flex flex-wrap gap-2"}>
            {marks.map((m, i) => (
              <div key={i} className="flex flex-wrap items-center gap-2">
                <button type="button" className="btn min-h-11 gap-2.5 bg-paper px-3.5 hover:!border-accent" onClick={() => onPickWord([m.start, m.end])}>
                  <span className={`font-text text-[21px] ${markClass(m.level)}`}>{m.text}</span>
                  <span className="text-[13px] text-muted">{markLabel(m)}</span>
                </button>
                {/* Readings from the lexicon, to put in its place with one click (never by themselves). */}
                {m.alt.length > 0 && onReplaceWord && (
                  <span className="inline-flex flex-wrap items-center gap-1.5" role="group" aria-label={`הצעות במקום ${m.text}`}>
                    <span className="text-[13px] text-muted">אולי:</span>
                    {m.alt.map((a) => (
                      <button key={a} type="button" className="btn min-h-10 px-3 font-text text-[20px] hover:!border-accent"
                              title={`החלף את "${m.text}" ב"${a}"`} onClick={() => onReplaceWord([m.start, m.end], a)}>{a}</button>
                    ))}
                  </span>
                )}
                {/* The word is right and only the dictionary did not know it. */}
                {onAddWord && (
                  <button type="button" className="btn btn-quiet min-h-10 gap-1.5 px-2.5 text-[14px] text-muted hover:text-ink"
                          title={`"${m.text}" נכונה: להוסיף אותה למילון, כדי שלא תסומן יותר (Alt+4 על המילה)`}
                          onClick={() => onAddWord(m.text)}>
                    <BookPlus {...ICON} /> הוסף למילון
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
      {/* The AI review reads these words otherwise (the owner, 15.12.2026: also words the
          dictionary does not mark). Nothing goes in until it is taken here or in the table. */}
      {aiMarks.length > 0 && onAi && (!dense || showWords) && (
        <div className="grid gap-2.5 border border-line bg-surface px-4 py-3">
          <p className="m-0">
            {aiMarks.length === 1 ? "בדיקת ה-AI קוראת מילה אחת בשורה אחרת." : <>בדיקת ה-AI קוראת <span className="num">{aiMarks.length}</span> מקומות בשורה אחרת.</>}
            {" "}<span className="eyebrow">&quot;החלף&quot; שם את הקריאה שלה במקום (השורה לא מאושרת מזה). לחיצה על המילה בוחרת אותה בשדה.</span>
          </p>
          <div className="grid gap-2">
            {aiMarks.map((m) => (
              <div key={m.ai!.id} className="flex flex-wrap items-center gap-2">
                <button type="button" className="btn min-h-11 gap-2.5 bg-paper px-3.5 hover:!border-accent" onClick={() => onPickWord([m.start, m.end])}>
                  <span className="font-text text-[21px] doubt-ai">{m.text}</span>
                </button>
                <span className="text-muted" aria-hidden="true">←</span>
                <button type="button" className="btn min-h-11 gap-2 px-3.5 hover:!border-accent" disabled={aiBusy}
                        title={`החלף את "${m.text}" ב"${m.ai!.to}"`} onClick={() => onAi(m.ai!, true)}>
                  <span className="font-text text-[21px]"><ToText to={m.ai!.to} /></span>
                  <span className="text-[13px] text-muted">החלף</span>
                </button>
                <button type="button" className="btn btn-quiet min-h-10 px-2.5 text-[14px] text-muted hover:text-ink" disabled={aiBusy}
                        title="המודל קרא נכון: לדחות את ההצעה" onClick={() => onAi(m.ai!, false)}>
                  <X {...ICON} /> דחה
                </button>
                <span className="text-[13px] text-muted">{m.ai!.kind_label}{m.ai!.why ? ` · ${m.ai!.why}` : ""}</span>
              </div>
            ))}
          </div>
        </div>
      )}
      <ModelReading line={line} />
      {/* One style for every secondary button. On a phone: the primary action across, then
          an even grid of two columns; in the line view the actions are a bar above the bottom bar. */}
      <div className={`flex flex-wrap items-center gap-2 phone:grid phone:grid-cols-2 ${fixedBar ? "bars:hidden" : ""}`}>
        <button className="btn btn-primary btn-big phone:col-span-2" onClick={onApprove}>
          <Check {...ICON} /> {index < total - 1 ? <>אשר והמשך לשורה <span className="num">{next}</span></> : "אשר את השורה האחרונה"}
          <kbd className="ms-1 rounded-[2px] border border-current px-1.5 font-ui text-[12px] font-normal leading-5 opacity-75">Enter</kbd>
        </button>
        <button className="btn phone:px-2" onClick={onPrev} disabled={index === 0}><ChevronRight {...ICON} /> חזרה לשורה <span className="num">{Math.max(index, 1)}</span></button>
        <button className="btn phone:px-2" onClick={onUnsure} title="השורה נשארת לא מאושרת ולא תיכנס לאימון (Alt+2)"><CircleHelp {...ICON} /> קריאה מסופקת</button>
        {!slim && <>
        <span className="flex-1 phone:hidden" />
        <button className="btn phone:px-2" onClick={onMissing}><Plus {...ICON} /> חסרה כאן שורה</button>
        <MoreMenu items={[
          { label: "אחד עם השורה הבאה", icon: <Combine {...ICON} />, onClick: onMergeNext, disabled: index >= total - 1 },
          { label: "אחד עם שורה שאבחר", icon: <Combine {...ICON} />, onClick: onMergePick },
          { label: "פצל לשתיים", icon: <Scissors {...ICON} />, onClick: onSplit },
          ...(onBox ? [{ label: "התאם את גבולות השורה", icon: <Crop {...ICON} />, onClick: onBox, hint: "מילה נשארה מחוץ לשורה? המנוע יקרא אותה מחדש" }] : []),
          ...(onOrder ? [{ label: "סדר את השורות מכאן", icon: <ListOrdered {...ICON} />, onClick: onOrder, hint: "השורות לא בסדר? לוחצים עליהן לפי סדר הקריאה" }] : []),
          ...(span ? [
            { label: span.start ? "בטל: התעתוק מתחיל בשורה הזו" : "התעתוק מתחיל בשורה הזו", icon: <FileText {...ICON} />, onClick: () => span.mark("start", !span.start), hint: "השורות שלפניה לא יקבלו טקסט מהתעתוק" },
            { label: span.end ? "בטל: התעתוק נגמר בשורה הזו" : "התעתוק נגמר בשורה הזו", icon: <FileText {...ICON} />, onClick: () => span.mark("end", !span.end), hint: "השורות שאחריה לא יקבלו טקסט מהתעתוק" },
          ] : []),
          "sep",
          ...(onMarkText ? [
            { label: "סמן מחיקה", icon: <Strikethrough {...ICON} />, onClick: () => onMarkText("erased"), hint: "על המילים המסומנות בשדה, או במקום הסמן (Alt+5)" },
            { label: "סמן חור בנייר", icon: <CircleDashed {...ICON} />, onClick: () => onMarkText("hole"), hint: "על מה שהושלם, או במקום הסמן כשחסרות אותיות (Alt+6)" },
            "sep" as const,
          ] : []),
          { label: "בטל את הפעולה האחרונה", icon: <Undo2 {...ICON} />, onClick: onUndo, hint: "Ctrl+Z" },
          "sep",
          { label: "מחק את השורה", icon: <Trash2 {...ICON} />, onClick: onDelete, danger: true },
        ]} region={line.region} onRegion={onRegion} lineNo={index + 1} />
        </>}
        <span className="ms-auto inline-flex flex-wrap items-center gap-3">
          {onMoveTo && <PositionField index={index} total={total} onMove={onMoveTo} />}
          {attach && <AttachSelect {...attach} index={index} total={total} />}
          {column && <ColumnSelect {...column} />}
          {slim && <RegionSelect region={line.region} onRegion={onRegion} />}
        </span>
      </div>
      {fixedBar && (slim || attach) && (
        <div className="hidden flex-wrap items-center gap-3 bars:flex">
          {attach && <AttachSelect {...attach} index={index} total={total} />}
          {slim && <RegionSelect region={line.region} onRegion={onRegion} />}
        </div>
      )}
      {fixedBar && (
        <div className={`phone-bar ${slim ? "phone-bar-3" : ""}`} role="group" aria-label="הגהה">
          {/* A tap here does not take the focus from the field: if the keyboard is open it stays
              open, and if it is closed it stays closed. */}
          <button className="btn btn-icon" onMouseDown={keep} onClick={onPrev} disabled={index === 0} aria-label="לשורה הקודמת"><ChevronRight {...ICON} /></button>
          <button className="btn btn-primary" onMouseDown={keep} onClick={onApprove}><Check {...ICON} /> {index < total - 1 ? "אשר והמשך" : "אשר"}</button>
          <button className="btn btn-icon" onMouseDown={keep} onClick={onNext} disabled={index >= total - 1} aria-label="לשורה הבאה, בלי לאשר"><ChevronLeft {...ICON} /></button>
          {!slim && <MoreMenu compact items={[
            { label: "קריאה מסופקת", icon: <CircleHelp {...ICON} />, onClick: onUnsure, hint: "השורה נשארת לא מאושרת ולא תיכנס לאימון" },
            { label: "חסרה כאן שורה", icon: <Plus {...ICON} />, onClick: onMissing },
            "sep",
          { label: "אחד עם השורה הבאה", icon: <Combine {...ICON} />, onClick: onMergeNext, disabled: index >= total - 1 },
          { label: "אחד עם שורה שאבחר", icon: <Combine {...ICON} />, onClick: onMergePick },
          { label: "פצל לשתיים", icon: <Scissors {...ICON} />, onClick: onSplit },
          ...(onBox ? [{ label: "התאם את גבולות השורה", icon: <Crop {...ICON} />, onClick: onBox, hint: "מילה נשארה מחוץ לשורה? המנוע יקרא אותה מחדש" }] : []),
          ...(onOrder ? [{ label: "סדר את השורות מכאן", icon: <ListOrdered {...ICON} />, onClick: onOrder, hint: "השורות לא בסדר? לוחצים עליהן לפי סדר הקריאה" }] : []),
          ...(span ? [
            { label: span.start ? "בטל: התעתוק מתחיל בשורה הזו" : "התעתוק מתחיל בשורה הזו", icon: <FileText {...ICON} />, onClick: () => span.mark("start", !span.start), hint: "השורות שלפניה לא יקבלו טקסט מהתעתוק" },
            { label: span.end ? "בטל: התעתוק נגמר בשורה הזו" : "התעתוק נגמר בשורה הזו", icon: <FileText {...ICON} />, onClick: () => span.mark("end", !span.end), hint: "השורות שאחריה לא יקבלו טקסט מהתעתוק" },
          ] : []),
          "sep",
          ...(onMarkText ? [
            { label: "סמן מחיקה", icon: <Strikethrough {...ICON} />, onClick: () => onMarkText("erased"), hint: "על המילים המסומנות בשדה, או במקום הסמן (Alt+5)" },
            { label: "סמן חור בנייר", icon: <CircleDashed {...ICON} />, onClick: () => onMarkText("hole"), hint: "על מה שהושלם, או במקום הסמן כשחסרות אותיות (Alt+6)" },
            "sep" as const,
          ] : []),
          { label: "בטל את הפעולה האחרונה", icon: <Undo2 {...ICON} />, onClick: onUndo, hint: "Ctrl+Z" },
          "sep",
          { label: "מחק את השורה", icon: <Trash2 {...ICON} />, onClick: onDelete, danger: true },
        ]} region={line.region} onRegion={onRegion} lineNo={index + 1} extra={mobileExtra} />}
        </div>
      )}
    </div>
  );
}

/** The line's number on the page, to type another: the line moves there and the others keep their
 *  order (the owner, 15.12.2026: "change it to another line without ordering the lines"). Enter
 *  or leaving the field moves it; Escape puts the number back. */
export function PositionField({ index, total, onMove }: { index: number; total: number; onMove: (n: number) => void }) {
  const [v, setV] = useState(String(index + 1));
  useEffect(() => setV(String(index + 1)), [index]);
  const commit = () => {
    const n = Number(v);
    if (Number.isInteger(n) && n >= 1 && n <= total && n !== index + 1) onMove(n);
    else setV(String(index + 1));
  };
  return (
    <label className="inline-flex items-center gap-2 whitespace-nowrap text-[14px] text-muted" title="כותבים מספר אחר ולוחצים Enter: השורה עוברת למקום הזה, והשאר שומרות על הסדר שלהן. Ctrl+Z מחזיר.">
      מספר השורה
      <input type="number" inputMode="numeric" min={1} max={total} value={v} aria-label="מספר השורה בעמוד"
             className="num w-16 border border-line bg-surface px-1.5 py-1 text-[14px] text-ink"
             onChange={(e) => setV(e.target.value)} onBlur={commit}
             onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Enter") { e.preventDefault(); commit(); } if (e.key === "Escape") setV(String(index + 1)); }} />
    </label>
  );
}

/** Which column this line is in, by hand (the owner, 15.12.2026: "per line and not the whole
 *  page"): right, left, across the page, or found automatically from where it stands. */
export function ColumnSelect({ value, auto, set }: { value: "R" | "L" | "full" | null; auto: "R" | "L" | "full"; set: (c: "R" | "L" | "full" | null) => void }) {
  const name = { R: "ימין", L: "שמאל", full: "רוחב מלא" } as const;
  return (
    <label className="inline-flex items-center gap-2 whitespace-nowrap text-[14px] text-muted" title="באיזה טור השורה. &quot;לבד&quot;: לפי המקום שלה בעמוד. שורה שאינה בטור (מילים גדולות ליד כתב קטן): רוחב מלא.">
      טור
      <select className="border border-line bg-surface px-1.5 py-1 text-[14px] text-ink" value={value ?? ""} aria-label="הטור של השורה"
              onChange={(e) => set((e.target.value || null) as "R" | "L" | "full" | null)}>
        <option value="">לבד ({auto === "full" ? "בלי טור" : name[auto]})</option>
        <option value="R">ימין</option>
        <option value="L">שמאל</option>
        <option value="full">רוחב מלא (בלי טור)</option>
      </select>
    </label>
  );
}

/** A word written between the lines: which line it belongs to. It is read right after that line. */
function AttachSelect({ value, set, index, total }: { value: number | null; set: (n: number | null) => void; index: number; total: number }) {
  return (
    <label className="inline-flex items-center gap-2 whitespace-nowrap text-[14px] text-muted" title="מילה שנכתבה בין השורות: באיזו שורה היא נקראת. היא תבוא מיד אחרי השורה שתבחר.">
      שייכת לשורה
      <select className="num border border-line bg-surface px-1.5 py-1 text-[14px] text-ink" value={value ?? ""}
              onChange={(e) => set(e.target.value ? Number(e.target.value) : null)}>
        <option value="">לא משויכת</option>
        {Array.from({ length: total }, (_, i) => i + 1).filter((n) => n !== index + 1).map((n) => <option key={n} value={n}>{n}</option>)}
      </select>
    </label>
  );
}

/** The line's kind (body, margin, heading...), a small choice beside the line's buttons when the
 *  toolbox is shown (it was in the line's menu). */
export function RegionSelect({ region, onRegion }: { region: Region; onRegion: (r: Region) => void }) {
  return (
    <label className="ms-auto inline-flex items-center gap-2 whitespace-nowrap text-[14px] text-muted">
      סוג השורה
      <select className="border border-line bg-surface px-1.5 py-1 text-[14px] text-ink" value={region} onChange={(e) => onRegion(e.target.value as Region)}>
        {(Object.keys(REGION_LABEL) as Region[]).map((r) => <option key={r} value={r}>{REGION_LABEL[r]}</option>)}
      </select>
    </label>
  );
}

export type MenuItem = "sep" | { label: string; icon: React.ReactNode; onClick: () => void; disabled?: boolean; danger?: boolean; hint?: string };

/** "More actions": on a computer a small menu that opens above the button; on a phone a sheet
 *  across the bottom of the screen, with large rows. Escape, a click outside or "close" closes it. */
export function MoreMenu({ items, region, onRegion, lineNo, compact = false, extra, title }: {
  items: MenuItem[]; region?: Region; onRegion?: (r: Region) => void; lineNo?: number; compact?: boolean; extra?: React.ReactNode;
  /** A menu for something other than a line (the page's tools): its button and heading. No line kind then. */
  title?: string;
}) {
  const [open, setOpen] = useState(false);
  const narrow = useNarrow();
  const box = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  // On a computer the menu is drawn over the whole page, next to the button (not inside the
  // list of lines, which scrolls and would cut it): above the button if there is room, else below.
  const [pos, setPos] = useState<{ top: number; end: number } | null>(null);
  useLayoutEffect(() => {
    if (!open || narrow) { setPos(null); return; }
    const b = button.current?.getBoundingClientRect(), m = sheet.current;
    if (!b || !m) return;
    const h = m.offsetHeight;
    const top = b.top - h - 6 >= 8 ? b.top - h - 6 : Math.min(b.bottom + 6, innerHeight - h - 8);
    setPos({ top: Math.max(8, top), end: Math.max(8, b.left) });
  }, [open, narrow]);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { const t = e.target as Node; if (!box.current?.contains(t) && !sheet.current?.contains(t)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); setOpen(false); button.current?.focus(); } };
    // The button moved away from the menu (the page or the list scrolled, the window changed): close.
    const moved = (e: Event) => { if (!narrow && !sheet.current?.contains(e.target as Node)) setOpen(false); };
    addEventListener("mousedown", away);
    addEventListener("keydown", esc, true);
    addEventListener("scroll", moved, true);
    addEventListener("resize", moved);
    (sheet.current ?? box.current)?.querySelector<HTMLElement>("[role=menuitem]:not(:disabled)")?.focus({ preventScroll: true });
    return () => { removeEventListener("mousedown", away); removeEventListener("keydown", esc, true); removeEventListener("scroll", moved, true); removeEventListener("resize", moved); };
  }, [open, narrow]);
  return (
    <div ref={box} className="relative phone:contents">
      <button ref={button} className={compact ? "btn btn-icon" : title ? "btn" : "btn w-full phone:px-2"} aria-haspopup="menu" aria-expanded={open} aria-label={compact ? "עוד פעולות" : undefined} onClick={() => setOpen((o) => !o)}>
        <MoreHorizontal {...ICON} />{compact ? null : ` ${title ?? "עוד פעולות"}`}
      </button>
      {open && createPortal(
        <>
          {narrow && <div className="fixed inset-0 z-[55] bg-[rgba(34,29,22,0.32)]" aria-hidden="true" onClick={() => setOpen(false)} />}
          <div ref={sheet} role="menu" aria-label={title ?? `פעולות על שורה ${lineNo}`}
               style={narrow ? undefined : { top: pos?.top ?? -9999, insetInlineEnd: pos?.end ?? 0, visibility: pos ? "visible" : "hidden" }}
               className={narrow
                 ? "fixed inset-x-0 bottom-0 z-[56] grid max-h-[88dvh] overflow-auto border-t border-line bg-surface px-3 pb-[calc(12px+env(safe-area-inset-bottom,0px))] pt-2 shadow-[var(--pop-shadow)]"
                 : "fixed z-[56] grid w-[300px] border border-line bg-surface p-1.5 shadow-[var(--pop-shadow)]"}>
            {narrow && (
              <div className="flex items-center justify-between px-2.5 pb-1">
                <b className="text-[17px]">{title ?? <>פעולות על שורה <span className="num">{lineNo}</span></>}</b>
                <button type="button" className="btn btn-quiet btn-icon" onClick={() => setOpen(false)} aria-label="סגור"><X {...ICON} /></button>
              </div>
            )}
            {items.map((it, i) => it === "sep" ? <hr key={i} className="my-1 border-line" /> : (
              <button key={i} role="menuitem" disabled={it.disabled} title={it.hint}
                      className={`flex min-h-11 items-center gap-3 px-2.5 text-start hover:bg-accent-tint disabled:opacity-40 phone:min-h-12 ${it.danger ? "text-danger" : ""}`}
                      onClick={() => { setOpen(false); it.onClick(); }}>
                {it.icon}<span className="min-w-0 flex-1">{it.label}</span>{it.hint === "Ctrl+Z" && <span className="eyebrow text-[13px] phone:hidden" dir="ltr">Ctrl+Z</span>}
              </button>
            ))}
            {extra && <><hr className="my-1 border-line" /><div className="grid gap-1.5 px-2.5 py-1.5"><span className="text-[13px] text-muted">תצוגת הסריקה</span>{extra}</div></>}
            {region && onRegion && <hr className="my-1 border-line" />}
            {region && onRegion && <label className="flex min-h-11 items-center gap-3 px-2.5 phone:min-h-12" title="כותרת, מספר עמוד ומילת קישור לא נכנסים לתעתוק הרציף">
              <Tag {...ICON} /><span className="whitespace-nowrap">סוג השורה</span>
              <select className="min-w-0 flex-1 border border-line bg-paper px-2 py-1.5 text-[15px] text-ink" value={region}
                      onChange={(e) => { onRegion(e.target.value as Region); setOpen(false); }}>
                {(Object.keys(REGION_LABEL) as Region[]).map((r) => <option key={r} value={r}>{REGION_LABEL[r]}</option>)}
              </select>
            </label>}
          </div>
        </>,
        document.body)}
    </div>
  );
}

/** Every page of the manuscript as one small cell: filled when proofread, outlined with a
 *  tint for this page, half for pages under way. A click opens the page. */
