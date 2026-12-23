"use client";

import { useContext, useLayoutEffect, useRef, useState } from "react";
import { Check, RotateCcw, X } from "lucide-react";
import type { Line } from "@/lib/types";
import { REGION_LABEL } from "@/lib/types";
import { appliedLabel, appliedMarks, appliedTitle, appliedClass, DoubtContext, fieldMarkClass, markLabel, MarkKey, plainOf, ToText, wordMarks, type AiSuggestion, type AppliedMark, type Mark } from "../doubt";
import { markedRuns } from "@/lib/textmarks";

export function LineField({ line, index, fieldRef, size, onText, onSize, legend = true, reading = false }: {
  line: Line; index: number; fieldRef: React.RefObject<HTMLTextAreaElement | null>; size: number;
  onText: (t: string) => void; onSize?: (delta: number) => void;
  /** The engine is cutting this line to the writing and reading it now. */
  reading?: boolean;
  /** The small key to the doubt marks under the field (left out where space is short). */
  legend?: boolean;
}) {
  useLayoutEffect(() => {
    const el = fieldRef.current;
    if (!el) return;
    // scrollHeight leaves out the border (the 3px underline), so add it back.
    const fit = () => { el.style.height = "auto"; el.style.height = `${el.scrollHeight + el.offsetHeight - el.clientHeight}px`; };
    fit();
    // Measured again once the transcription font has loaded (the fallback font is wider).
    void document.fonts?.ready.then(fit);
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, [fieldRef, line.text, size]);
  const doubt = useContext(DoubtContext);
  const marks = wordMarks(line, doubt);
  // What the AI did and still asks on this line, right at the word (the owner, 23.12.2026: its
  // offers go in by themselves, each one undoable; its doubts wait): a tap in the field on a
  // marked word opens a small box under it: take or turn down a doubt, take back a change. The
  // field keeps the focus, so typing and Enter go on as before.
  const applied = appliedMarks(line, doubt);
  const box = useRef<HTMLDivElement>(null);
  const [at, setAt] = useState<{ m?: Mark; a?: AppliedMark; top: number; start: number } | null>(null);
  const aiMarks = marks.filter((m) => m.ai);
  const undoable = applied.filter((a) => a.id);
  const undo = (a: AppliedMark) => doubt?.onAi?.({ id: a.id!, from: a.from, to: a.to, why: a.why, kind_label: a.kind_label, mechanical: false } as AiSuggestion, false);
  const caret = (el: HTMLTextAreaElement) => {
    const c = el.selectionStart;
    const near = <T extends { start: number; end: number }>(xs: T[]) => xs.find((x) => x.start <= c && c <= x.end);
    const m = el.selectionEnd - el.selectionStart <= 60 ? near(aiMarks) : undefined;
    const a = m ? undefined : near(undoable);
    const hit = m ?? a;
    if (!hit || !doubt?.onAi) { setAt(null); return; }
    const i = layer.findIndex((x) => x.start === hit.start && x.end === hit.end);
    const mk = box.current?.querySelector<HTMLElement>(`[data-mk="${i}"]`);
    const outer = box.current?.getBoundingClientRect();
    const r = mk?.getBoundingClientRect();
    if (!outer || !r) { setAt(null); return; }
    setAt({ m, a, top: r.bottom - outer.top + 4, start: Math.max(0, Math.min(outer.right - r.right, outer.width - 240)) });
  };
  const font = { fontSize: size, lineHeight: `${Math.round(size * 1.5)}px` };
  const shown: React.ReactNode[] = [];
  const layer = [...marks.map((m) => ({ start: m.start, end: m.end, text: m.text, cls: fieldMarkClass(m.level) })),
    ...applied.filter((a) => !marks.some((m) => m.start < a.end && a.start < m.end))
      .map((a) => ({ start: a.start, end: a.end, text: a.text, cls: a.source === "code" ? "fmark fmark-codeapplied" : "fmark fmark-applied" }))].sort((a, b) => a.start - b.start);
  let pos = 0;
  layer.forEach((m, i) => {
    if (m.start > pos) shown.push(line.text.slice(pos, m.start));
    shown.push(<mark key={i} data-mk={i} className={m.cls}>{m.text}</mark>);
    pos = m.end;
  });
  shown.push(line.text.slice(pos) + "​");
  // Erased words and holes: their own layer over the doubt marks (the two can fall on one word,
  // and the strike must not hide under a doubt mark's colour).
  const runs = line.marks?.length ? markedRuns(line.text, line.marks) : [];
  const kinds = new Set(runs.flatMap((r) => (r.mark ? [r.mark.kind] : [])));
  return (
    <div className="grid gap-1">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <label htmlFor="line-field" className="eyebrow">
          התעתוק של שורה <span className="num">{index + 1}</span>
          {line.source === "manual" ? " · נוספה ידנית" : ""}
          {line.region !== "main" ? ` · ${REGION_LABEL[line.region]}` : ""}
          {reading ? " · המודל קורא את השורה…" : ""}
        </label>
        {line.status === "approved" && <span className="chip chip-ok inline-flex items-center gap-1"><Check size={14} strokeWidth={2} aria-hidden="true" /> מאושרת</span>}
        <span className="flex-1" />
        {onSize && (
          <span className="inline-flex items-center" role="group" aria-label="גודל הטקסט בשדה">
            <button type="button" className="btn btn-quiet min-h-8 px-2 text-[15px]" onClick={() => onSize(-3)} disabled={size <= 22} aria-label="הקטן את הטקסט" title="הקטן את הטקסט">א−</button>
            <button type="button" className="btn btn-quiet min-h-8 px-2 text-[15px]" onClick={() => onSize(3)} disabled={size >= 42} aria-label="הגדל את הטקסט" title="הגדל את הטקסט">א+</button>
          </span>
        )}
      </div>
      <div ref={box} className="relative bg-surface focus-within:bg-white">
        <div aria-hidden="true" className="field field-wrap pointer-events-none absolute inset-0 !border-b-transparent !bg-transparent text-transparent" style={font}>{shown}</div>
        {runs.length > 0 && (
          <div aria-hidden="true" className="field field-wrap pointer-events-none absolute inset-0 !border-b-transparent !bg-transparent text-transparent" style={font}>
            {runs.map((r, i) => !r.mark ? r.text
              : <span key={i} className={`tmark tmark-${r.mark.kind}${r.mark.start === r.mark.end ? " tmark-point" : ""}`}>{r.text}</span>)}
            {"​"}
          </div>
        )}
        <textarea id="line-field" ref={fieldRef} className="field field-wrap relative !bg-transparent" dir="rtl" lang="he" autoComplete="off"
                  spellCheck={false} rows={1} style={font}
                  value={line.text} onChange={(e) => { setAt(null); onText(e.target.value.replace(/\s*[\r\n]+\s*/g, " ")); }}
                  onClick={(e) => caret(e.currentTarget)} onKeyUp={(e) => { if (e.key.startsWith("Arrow")) caret(e.currentTarget); }}
                  onBlur={() => setAt(null)} />
        {at && doubt?.onAi && (
          <div role="dialog" aria-label={at.a ? "שינוי של ה-AI במילה" : "תיקון של ה-AI למילה"} className="ai-pop"
               style={{ insetBlockStart: at.top, insetInlineStart: at.start }} onMouseDown={(e) => e.preventDefault()}>
            {at.a ? (<>
              <div className="text-[12.5px] text-muted">{appliedLabel(at.a)}{at.a.why ? ` · ${at.a.why}` : ""}</div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[13px] text-muted">היה</span>
                <span className="font-text text-[20px]">{at.a.from}</span>
                <button type="button" className="btn min-h-9 gap-1 px-3" disabled={doubt.aiBusy}
                        onClick={() => { undo(at.a!); setAt(null); }}><RotateCcw size={15} aria-hidden="true" /> בטל</button>
              </div>
            </>) : (<>
              <div className="text-[12.5px] text-muted">{markLabel(at.m!)}{at.m!.ai!.why ? ` · ${at.m!.ai!.why}` : ""}</div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-text text-[20px]"><ToText to={at.m!.ai!.to} /></span>
                <button type="button" className="btn btn-primary min-h-9 px-3" disabled={doubt.aiBusy}
                        onClick={() => { doubt.onAi!(at.m!.ai!, true); setAt(null); }}>החלף</button>
                <button type="button" className="btn min-h-9 gap-1 px-2" disabled={doubt.aiBusy} aria-label="דחה את ההצעה"
                        onClick={() => { doubt.onAi!(at.m!.ai!, false); setAt(null); }}><X size={15} aria-hidden="true" /> דחה</button>
              </div>
            </>)}
          </div>
        )}
      </div>
      {/* Right under the transcription: what the AI (or a code check) reads at each word it is
          unsure of; a tap takes it. */}
      {aiMarks.length > 0 && doubt?.onAi && (
        <div className="ai-strip" aria-label="ספקות ותיקונים שה-AI מציע לשורה">
          {aiMarks.map((m) => (
            <span key={`${m.start}-${m.end}`} className="inline-flex items-baseline gap-1" title={markLabel(m)}>
              <span className="font-text text-[16px] text-muted line-through decoration-1">{m.text}</span>
              <span aria-hidden="true" className="text-muted">←</span>
              <button type="button" className={`ai-chip ai-chip-${m.level}`} disabled={doubt.aiBusy}
                      title={`${markLabel(m)}: להחליף את "${m.text}" ב"${plainOf(m.ai!.to)}"`}
                      onMouseDown={(e) => e.preventDefault()} onClick={() => doubt.onAi!(m.ai!, true)}>
                <span className="font-text text-[17px]"><ToText to={m.ai!.to} /></span>
              </button>
            </span>
          ))}
        </div>
      )}
      {legend && kinds.size > 0 && (
        <div className="flex flex-wrap gap-x-4 gap-y-1 pt-1 text-[13px] text-muted">
          {kinds.has("erased") && <span className="inline-flex items-center gap-1.5"><span className="tmark-key tmark-erased" aria-hidden="true" />מחיקה של הכותב</span>}
          {kinds.has("hole") && <span className="inline-flex items-center gap-1.5"><span className="tmark-key tmark-hole" aria-hidden="true" />חור בנייר</span>}
          <span>סימון שוב באותו מקום מוריד אותו</span>
        </div>
      )}
      {/* The key to this line's marks, with who marked each (the owner, 23.12.2026), in every layout:
          a phone has no hover. */}
      {(marks.length > 0 || applied.length > 0 || doubt?.engine === false) && (
        <MarkKey className="pt-1" levels={new Set(marks.map((m) => m.level))} applied={new Set(applied.map((a) => a.source))} />
      )}
      {applied.length > 0 && (
        <ul className="grid gap-0.5 pt-1 text-[13px] text-muted" aria-label="מה בדיקת ה-AI ובדיקות הקוד שינו בשורה">
          {applied.map((a) => (
            <li key={`${a.start}-${a.end}`} className="flex flex-wrap items-baseline gap-x-1.5" title={appliedTitle(a)}>
              <span className={`${appliedClass(a)} font-text text-[15px] text-ink`}>{plainOf(a.to)}</span>
              <span>{appliedLabel(a)}, היה</span>
              <span className="font-text text-[15px] text-ink">{a.from}</span>
              {(a.kind_label || a.why) && <span>· {[a.kind_label, a.why].filter(Boolean).join(" · ")}</span>}
              {a.id && doubt?.onAi && (
                <button type="button" className="btn btn-quiet min-h-7 gap-1 px-1.5 text-[13px] text-muted hover:text-ink" disabled={doubt.aiBusy}
                        onMouseDown={(e) => e.preventDefault()} onClick={() => undo(a)} aria-label={`בטל: להחזיר את "${a.from}"`}>
                  <RotateCcw size={13} aria-hidden="true" /> בטל
                </button>
              )}
            </li>
          ))}
          {undoable.length > 1 && doubt?.onAiAll && (
            <li>
              <button type="button" className="btn min-h-8 gap-1 px-2 text-[13px]" disabled={doubt.aiBusy}
                      onMouseDown={(e) => e.preventDefault()} onClick={() => doubt.onAiAll!(line.id)}>
                <RotateCcw size={14} aria-hidden="true" /> בטל את כל {undoable.length} השינויים של ה-AI בשורה
              </button>
            </li>
          )}
        </ul>
      )}
    </div>
  );
}

export const keep = (e: React.MouseEvent) => e.preventDefault();

/** Under the field: the words to look at, what the model read, and the actions. The primary
 *  action is always first; rare actions (merge, split, the line's box, its kind, delete) wait
 *  under "more actions". */
