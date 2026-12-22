"use client";

import { useContext, useLayoutEffect } from "react";
import { Check } from "lucide-react";
import type { Line } from "@/lib/types";
import { REGION_LABEL } from "@/lib/types";
import { appliedMarks, appliedTitle, DoubtContext, fieldMarkClass, plainOf, wordMarks } from "../doubt";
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
  // What the AI check changed in this line (taken by a person): a soft highlight behind the words,
  // and under the field what was there and why (a field cannot show a hover), in every layout.
  const applied = appliedMarks(line, doubt);
  const font = { fontSize: size, lineHeight: `${Math.round(size * 1.5)}px` };
  const shown: React.ReactNode[] = [];
  let at = 0;
  const layer = [...marks.map((m) => ({ start: m.start, end: m.end, text: m.text, cls: fieldMarkClass(m.level) })),
    ...applied.filter((a) => !marks.some((m) => m.start < a.end && a.start < m.end))
      .map((a) => ({ start: a.start, end: a.end, text: a.text, cls: "fmark fmark-applied" }))].sort((a, b) => a.start - b.start);
  layer.forEach((m, i) => {
    if (m.start > at) shown.push(line.text.slice(at, m.start));
    shown.push(<mark key={i} className={m.cls}>{m.text}</mark>);
    at = m.end;
  });
  shown.push(line.text.slice(at) + "​");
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
      <div className="relative bg-surface focus-within:bg-white">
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
                  value={line.text} onChange={(e) => onText(e.target.value.replace(/\s*[\r\n]+\s*/g, " "))} />
      </div>
      {legend && kinds.size > 0 && (
        <div className="flex flex-wrap gap-x-4 gap-y-1 pt-1 text-[13px] text-muted">
          {kinds.has("erased") && <span className="inline-flex items-center gap-1.5"><span className="tmark-key tmark-erased" aria-hidden="true" />מחיקה של הכותב</span>}
          {kinds.has("hole") && <span className="inline-flex items-center gap-1.5"><span className="tmark-key tmark-hole" aria-hidden="true" />חור בנייר</span>}
          <span>סימון שוב באותו מקום מוריד אותו</span>
        </div>
      )}
      {legend && marks.length > 0 && (
        <div className="flex flex-wrap gap-x-4 gap-y-1 pt-1 text-[13px] text-muted" aria-hidden="true">
          {marks.some((m) => m.level === "high") && <span className="inline-flex items-center gap-1.5"><span className="doubt-high font-text text-[15px]">מילה</span>כנראה שגוי</span>}
          {marks.some((m) => m.level === "check") && <span className="inline-flex items-center gap-1.5"><span className="doubt-word font-text text-[15px]">מילה</span>כדאי לבדוק</span>}
          {marks.some((m) => m.level === "ai") && <span className="inline-flex items-center gap-1.5"><span className="doubt-ai font-text text-[15px]">מילה</span>בדיקת AI קוראת אחרת</span>}
          {marks.some((m) => m.level === "aidoubt") && <span className="inline-flex items-center gap-1.5"><span className="doubt-aiq font-text text-[15px]">מילה</span>ספק של בדיקת AI</span>}
          <span>מסומנות גם בסריקה, בקו מתחת למילה</span>
        </div>
      )}
      {applied.length > 0 && (
        <ul className="grid gap-0.5 pt-1 text-[13px] text-muted" aria-label="מה בדיקת ה-AI שינתה בשורה">
          {applied.map((a) => (
            <li key={`${a.start}-${a.end}`} className="flex flex-wrap items-baseline gap-x-1.5" title={appliedTitle(a)}>
              <span className="ai-applied font-text text-[15px] text-ink">{plainOf(a.to)}</span>
              <span>בדיקת AI שינתה, היה</span>
              <span className="font-text text-[15px] text-ink">{a.from}</span>
              {(a.kind_label || a.why) && <span>· {[a.kind_label, a.why].filter(Boolean).join(" · ")}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export const keep = (e: React.MouseEvent) => e.preventDefault();

/** Under the field: the words to look at, what the model read, and the actions. The primary
 *  action is always first; rare actions (merge, split, the line's box, its kind, delete) wait
 *  under "more actions". */
