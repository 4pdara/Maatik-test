"use client";

import { useContext, useEffect } from "react";
import { Check } from "lucide-react";
import { suspectPlacement } from "@/lib/placement";
import { diffSegments } from "@/lib/diff";
import type { Line } from "@/lib/types";
import { REGION_LABEL } from "@/lib/types";
import { appliedMarks, DoubtContext, MarkedText, MarkKey, wordMarks } from "../doubt";
import { LineCrop, ZoomLineCrop, useNarrow, type Scan } from "../StripView";
import { modelName } from "@/lib/modelName";

export function LineList({ lines, kinds, activeId, onPick, editor, side, showModel, listRef, picked = null, onTogglePick, facing, marks = true, inner = false }: {
  lines: Line[]; kinds: Map<string, "full" | "R" | "L">; activeId: string | null; showModel: boolean;
  /** Line facing line (a computer, the page and the scan): each row is the line cut from the scan,
   *  on the right where the scan always was, with its text beside it (the owner, 13.12.2026).
   *  undefined: the plain list beside the whole scan. null: the scan is still loading. */
  facing?: Scan | null; marks?: boolean;
  /** The list scrolls in its own box on a phone too (page facing page), and not with the page. */
  inner?: boolean;
  listRef: React.MutableRefObject<HTMLDivElement | null>;
  onPick: (id: string) => void; editor: React.ReactNode;
  /** Line facing line on a computer: the active line's reading suggestions, in the column beside
   *  its writing, and its text under the writing (Moti Ovadia, 15.12.2026). Undefined: the text
   *  beside the writing, as before (a tablet held upright). The other rows do not change. */
  side?: React.ReactNode;
  /** While choosing lines to approve together: the chosen ones (a tick on each row). */
  picked?: Set<string> | null; onTogglePick?: (id: string, range: boolean) => void;
}) {
  const list = listRef;
  // A phone: the line being edited is folded into rows when it would come out too low, and can be
  // zoomed by two fingers (the owner, 19.12.2026: like the bigger scan on a computer).
  const narrow = useNarrow();
  useEffect(() => {
    const row = list.current?.querySelector<HTMLElement>(`[data-id="${activeId}"]`);
    if (!row || !list.current) return;
    const lt = list.current.getBoundingClientRect(), rt = row.getBoundingClientRect();
    if (list.current.scrollHeight > list.current.clientHeight && (rt.top < lt.top || rt.bottom > lt.bottom)) {
      list.current.scrollBy({ top: rt.top - lt.top - 60, behavior: "smooth" });
    } else if (list.current.scrollHeight <= list.current.clientHeight && (rt.top < 90 || rt.bottom > innerHeight)) {
      scrollBy({ top: rt.top - 140, behavior: "smooth" });
    }
  }, [activeId]);

  let prev: string | null = null;
  // Line numbers by id: a word between the lines shows the line it belongs to.
  const number = new Map(lines.map((l, i) => [l.id, i + 1]));
  // The key to the page's marks, above the list: each kind there, with who marked it (23.12.2026).
  const doubt = useContext(DoubtContext);
  const levels = new Set<string>(), applied = new Set<string>();
  for (const l of lines) {
    for (const m of wordMarks(l, doubt)) levels.add(m.level);
    for (const a of appliedMarks(l, doubt)) applied.add(a.source);
  }
  return (
    <div ref={list} className={`min-h-0 flex-1 overflow-auto border-t border-line ${inner ? "overscroll-contain" : "max-lg:overflow-visible"}`}>
      <MarkKey className="border-b border-line px-2 py-1.5" levels={levels} applied={applied} />
      {lines.map((l, i) => {
        const k = kinds.get(l.id) ?? "full";
        const head = k !== prev && (k === "R" || k === "L") ? (k === "R" ? "טור ימין" : "טור שמאל")
          : k !== prev && k === "full" && (prev === "R" || prev === "L") ? "רוחב מלא" : null;
        prev = k;
        const on = l.id === activeId;
        return (
          <div key={l.id} data-id={l.id}>
            {head && <div className="sticky top-0 z-[1] border-b border-line bg-paper px-2 pb-1 pt-2.5 text-[15px] text-muted">{head}</div>}
            {facing !== undefined ? (
              on && side !== undefined ? (
                <div className="face-row on has-side">
                  <span className="num pt-1 text-end text-[15px] font-bold text-accent">{i + 1}</span>
                  <div className="face-main">
                    <span className="face-scan">{facing ? <LineCrop img={facing} line={l} maxHeight={180} marks={marks} label={`שורה ${i + 1} בסריקה`} /> : <span className="block h-16" />}</span>
                    <div className="grid gap-3 pb-1">{editor}</div>
                  </div>
                  {side}
                </div>
              ) : on ? (
                <div className="face-row on">
                  <span className="num pt-1 text-end text-[15px] font-bold text-accent">{i + 1}</span>
                  <span className="face-scan">{facing ? <ZoomLineCrop img={facing} line={l} maxHeight={180} minHeight={narrow ? 56 : 0} marks={marks} label={`שורה ${i + 1} בסריקה`} /> : <span className="block h-16" />}</span>
                  <div className="grid gap-3 pb-1">{editor}</div>
                  <span />
                </div>
              ) : (
                <button onClick={(e) => (picked ? onTogglePick?.(l.id, e.shiftKey) : onPick(l.id))}
                        aria-pressed={picked ? picked.has(l.id) : undefined}
                        className={`face-row w-full cursor-pointer text-start hover:bg-surface ${l.status === "approved" ? "done text-ink" : "text-muted"}`}>
                  <span className="num text-end text-[15px] text-muted">{i + 1}</span>
                  <span className="face-scan">{facing ? <LineCrop img={facing} line={l} maxHeight={76} marks={false} label={`שורה ${i + 1} בסריקה`} /> : <span className="block h-10" />}</span>
                  <span className="font-text text-[19px] leading-[30px] [overflow-wrap:anywhere]">
                    {l.region !== "main" && <span className="chip me-2 align-middle">{REGION_LABEL[l.region]}{l.region === "interlinear" && number.get(l.of ?? "") ? <> · לשורה <span className="num">{number.get(l.of!)}</span></> : null}</span>}
                    {suspectPlacement(l) && <span className="chip me-2 align-middle border-danger text-danger" title="הטקסט רחוק מאוד ממה שהמודל קרא בשורה הזו: כנראה טקסט של שורה אחרת.">{l.unplaced ? "לא נמצא בתעתוק" : "שיבוץ חשוד"}</span>}
                    {l.auto_added && l.status !== "approved" && <span className="chip me-2 align-middle" title="המנוע ראה כאן כתב שאף שורה לא כיסתה, הוסיף שורה וקרא אותה. אם זו לא שורה (כתם, חותמת, כתב מהצד השני של הדף): “מחק שורה”.">נוספה לבד</span>}{l.auto_split && l.status !== "approved" && <span className="chip me-2 align-middle" title="המנוע מצא כאן שורה אחת שחצתה את הרווח בין שני טורים, ופיצל אותה לבד לשני חלקים (כל חלק נקרא מחדש). אם זו בעצם שורה אחת: “אחד עם שורה שאבחר” מחבר אותן בחזרה.">פוצלה לבד</span>}
                    {l.likely && l.status !== "approved" && !suspectPlacement(l) && <span className="chip me-2 align-middle">כנראה נכון</span>}
                    <MarkedText line={l} />
                    {showModel && <ModelReading line={l} compact />}
                  </span>
                  <span className="self-center">
                    {picked ? (
                      <span className={`grid h-6 w-6 place-items-center rounded-[4px] border-[1.5px] ${picked.has(l.id) ? "border-accent bg-accent text-accent-ink" : "border-line-strong bg-white"}`}>
                        {picked.has(l.id) && <Check size={15} strokeWidth={2.5} aria-hidden="true" />}
                      </span>
                    ) : l.status === "approved"
                      ? <span className="grid h-6 w-6 place-items-center rounded-full bg-[var(--approved)] text-accent-ink" title="מאושרת"><Check size={15} strokeWidth={2.5} aria-label="מאושרת" /></span>
                      : <span className="block h-6 w-6 rounded-full border-[1.5px] border-line-strong" title="עוד לא אושרה" aria-label="עוד לא אושרה" />}
                  </span>
                </button>
              )
            ) : on ? (
              <div className="grid grid-cols-[36px_minmax(0,1fr)] gap-3 border-b border-line bg-accent-tint px-2 py-2 phone:grid-cols-[24px_minmax(0,1fr)] phone:gap-2">
                <span className="num pt-1 text-end text-[15px] text-muted">{i + 1}</span>
                <div className="grid gap-3 pb-2">{editor}</div>
              </div>
            ) : (
              <button onClick={(e) => (picked ? onTogglePick?.(l.id, e.shiftKey) : onPick(l.id))}
                      aria-pressed={picked ? picked.has(l.id) : undefined}
                      className={`grid w-full cursor-pointer grid-cols-[36px_minmax(0,1fr)_28px] items-baseline gap-3 border-b border-line px-2 py-1.5 text-start hover:bg-surface phone:grid-cols-[24px_minmax(0,1fr)_24px] phone:gap-2 ${l.status === "approved" ? "bg-[var(--approved-bg)] text-ink" : "text-muted"}`}>
                <span className="num text-end text-[15px] text-muted">{i + 1}</span>
                <span className="font-text text-[19px] leading-[33px] [overflow-wrap:anywhere]">
                  {l.region !== "main" && <span className="chip me-2 align-middle">{REGION_LABEL[l.region]}{l.region === "interlinear" && number.get(l.of ?? "") ? <> · לשורה <span className="num">{number.get(l.of!)}</span></> : null}</span>}
                  {suspectPlacement(l) && (l.unplaced
                    ? <span className="chip me-2 align-middle border-danger text-danger" title="הטקסט שהתעתוק נתן לשורה הזו היה של שורה אחרת, ולכן לא נכנס. מוצג מה שהמודל קרא.">לא נמצא בתעתוק</span>
                    : <span className="chip me-2 align-middle border-danger text-danger" title="הטקסט רחוק מאוד ממה שהמודל קרא בשורה הזו: כנראה טקסט של שורה אחרת.">שיבוץ חשוד</span>)}
                  {l.auto_added && l.status !== "approved" && <span className="chip me-2 align-middle" title="המנוע ראה כאן כתב שאף שורה לא כיסתה, הוסיף שורה וקרא אותה. אם זו לא שורה (כתם, חותמת, כתב מהצד השני של הדף): “מחק שורה”.">נוספה לבד</span>}{l.auto_split && l.status !== "approved" && <span className="chip me-2 align-middle" title="המנוע מצא כאן שורה אחת שחצתה את הרווח בין שני טורים, ופיצל אותה לבד לשני חלקים (כל חלק נקרא מחדש). אם זו בעצם שורה אחת: “אחד עם שורה שאבחר” מחבר אותן בחזרה.">פוצלה לבד</span>}
                  {l.likely && l.status !== "approved" && !suspectPlacement(l) && <span className="chip me-2 align-middle" title="מהתעתוק, בין שתי שורות ודאיות: כנראה נכון. מומלץ להעיף מבט ולאשר.">כנראה נכון</span>}
                  <MarkedText line={l} />
                  {showModel && <ModelReading line={l} compact />}
                </span>
                <span className="self-center">
                  {picked ? (
                    <span className={`grid h-6 w-6 place-items-center rounded-[4px] border-[1.5px] ${picked.has(l.id) ? "border-accent bg-accent text-accent-ink" : "border-line-strong bg-white"}`}
                          aria-label={picked.has(l.id) ? "נבחרה" : "לא נבחרה"}>
                      {picked.has(l.id) && <Check size={15} strokeWidth={2.5} aria-hidden="true" />}
                    </span>
                  ) : l.status === "approved"
                    ? <span className="grid h-6 w-6 place-items-center rounded-full bg-[var(--approved)] text-accent-ink" title="מאושרת"><Check size={15} strokeWidth={2.5} aria-label="מאושרת" /></span>
                    : <span className="block h-6 w-6 rounded-full border-[1.5px] border-line-strong" title="עוד לא אושרה" aria-label="עוד לא אושרה" />}
                </span>
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
}

/** The text field of the active line. A text area that wraps and grows, so the whole line is
 *  always in view; behind it, the same text with the words the engine was unsure of marked
 *  (while the line still reads as the engine read it). A line has no line breaks: Enter
 *  approves (see the keyboard handler) and pasted breaks become spaces. */
export function ModelReading({ line, compact = false }: { line: Line; compact?: boolean }) {
  if (line.source !== "engine" || !line.engine_text || line.engine_text === line.text) return null;
  const segs = diffSegments(line.engine_text, line.text);
  return (
    <span className={compact ? "block text-[16px] leading-7 text-muted" : "block text-[15px] leading-7 text-muted"}>
      <span className="me-2 font-[family-name:var(--font-ui)] text-[14px]">המודל קרא{line.model_version ? ` (${modelName(line.model_version)})` : ""}:</span>
      <span className="font-text text-[18px] text-ink">
        {segs.map((sg, i) => sg.t === "same" ? <span key={i}>{sg.hyp}</span>
          : sg.hyp ? <mark key={i} className="bg-transparent text-danger [border-block-end:2px_solid_var(--danger)]">{sg.hyp}</mark>
          : <span key={i} className="mx-px inline-block w-[3px] bg-danger align-middle" style={{ height: "1em" }} title="כאן המודל השמיט" />)}
      </span>
    </span>
  );
}
