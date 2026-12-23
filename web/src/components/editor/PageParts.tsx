"use client";

import { AheadLink } from "../AheadLink";
import { useEffect, useRef, useState } from "react";
import { CheckCheck, ChevronDown, ClipboardPaste, ListOrdered, Eye, SkipBack } from "lucide-react";
import type { Line, PageSummary } from "@/lib/types";
import { markedRuns, markTitle } from "@/lib/textmarks";
import { ICON, VIEW_LABEL, type SaveState, type ScanFilter } from "./shared";

export function SaveBadge({ state, onRetry }: { state: SaveState; onRetry: () => void }) {
  if (state.kind === "error") return <button className="link text-danger" onClick={onRetry}>לא נשמר</button>;
  const text = { saved: "נשמר", pending: "יישמר בעוד רגע", saving: "שומר…" }[state.kind];
  return <span aria-live="polite" className="text-muted">{text}</span>;
}

export function PageStrip({ slug, pages, current, live }: {
  slug: string; pages: PageSummary[]; current: number; live: { lines: number; approved: number } | null;
}) {
  if (pages.length < 2) return null;
  const many = pages.length > 60;
  return (
    <nav aria-label="העמודים בכתב היד" className={`flex min-w-[180px] max-w-[640px] flex-1 items-center ${many ? "gap-px" : "gap-[3px]"}`}>
      {pages.map((p) => {
        const s = p.page === current && live ? { ...p, ...live } : p;
        const state = s.lines > 0 && s.approved === s.lines ? "הוגה" : s.approved > 0 ? "בהגהה" : "טרם הוגה";
        const cls = p.page === current ? "h-3.5 border-2 border-accent bg-accent-tint"
          : state === "הוגה" ? "h-2.5 border border-[var(--approved)] bg-[var(--approved)]"
          : state === "בהגהה" ? "h-2.5 border border-[var(--approved)] bg-[linear-gradient(to_left,var(--approved)_50%,transparent_50%)]"
          : "h-2.5 border border-line-strong";
        return (
          <AheadLink key={p.page} href={`/m/${slug}/p/${p.page}`} className={`block min-w-[3px] flex-1 rounded-[1px] ${cls}`}
                aria-label={`עמוד ${p.page}: ${state}`} aria-current={p.page === current ? "page" : undefined} title={`עמוד ${p.page}: ${state}${p.test ? " · עמוד בדיקה" : ""}`} />
        );
      })}
    </nav>
  );
}

/** The lines of the page as small cells: approved filled, the active one dark. */
export function LineBar({ lines, activeId, onPick }: { lines: Line[]; activeId: string | null; onPick: (id: string) => void }) {
  if (lines.length < 2) return null;
  return (
    <span className="flex w-[200px] max-w-full items-center gap-[2px] phone:w-full" role="group" aria-label="השורות בעמוד">
      {lines.map((l, i) => (
        <button key={l.id} type="button" onClick={() => onPick(l.id)} tabIndex={-1}
                className={`h-1.5 min-w-[2px] flex-1 cursor-pointer rounded-[1px] ${l.id === activeId ? "bg-ink" : l.status === "approved" ? "bg-[var(--approved)]" : "bg-line"}`}
                aria-label={`שורה ${i + 1}`} title={`שורה ${i + 1}${l.status === "approved" ? ": מאושרת" : ""}`} />
      ))}
    </span>
  );
}

/** How the scan is shown: for reading only. Recognition and training always use the scan itself. */
export function ViewSwitch({ view, onChange }: { view: ScanFilter; onChange: (v: ScanFilter) => void }) {
  const hint = "לקריאה בלבד. הזיהוי והאימון תמיד על הסריקה עצמה.";
  return (
    <>
      <span className="inline-flex border border-line bg-surface phone:hidden" role="group" aria-label="תצוגת הסריקה" title={hint}>
        {(Object.keys(VIEW_LABEL) as ScanFilter[]).map((v) => (
          <button key={v} type="button" aria-pressed={view === v} onClick={() => onChange(v)}
                  className={`min-h-8 px-2.5 text-[13px] ${view === v ? "bg-accent-tint font-semibold text-ink" : "text-muted hover:text-ink"}`}>
            {VIEW_LABEL[v]}
          </button>
        ))}
      </span>
      <label className="inline-flex items-center gap-2 text-[14px] text-muted desk:hidden" title={hint}>
        <Eye {...ICON} /><span className="sr-only">תצוגת הסריקה</span>
        <select className="min-h-9 border border-line bg-surface px-2 text-[14px] text-ink" value={view} onChange={(e) => onChange(e.target.value as ScanFilter)}>
          {(Object.keys(VIEW_LABEL) as ScanFilter[]).map((v) => <option key={v} value={v}>{VIEW_LABEL[v]}</option>)}
        </select>
      </label>
    </>
  );
}

/** "The whole page" beside the line view: the page as running text, or the whole scan.
 *  On a narrow screen it sits under the line and opens with a tap. */
export function PagePanel({ tab, onTab, tools, text, scan, approved, total }: {
  tab: "text" | "scan"; onTab: (t: "text" | "scan") => void; tools: React.ReactNode;
  text: React.ReactNode; scan: React.ReactNode; approved: number; total: number;
}) {
  const [open, setOpen] = useState(false);
  return (
    <aside className="min-w-0 border border-line bg-surface phone:hidden lg:sticky lg:top-[76px]" aria-label="הדף כולו">
      <button type="button" className="flex w-full items-center justify-between px-4 py-3 text-start font-semibold lg:hidden" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        הדף כולו <span className="num text-[14px] font-normal text-muted">אושרו {approved} מתוך {total} <ChevronDown {...ICON} className={`inline ${open ? "rotate-180" : ""}`} /></span>
      </button>
      <div className={open ? "border-t border-line lg:border-0" : "max-lg:hidden"}>
        <div className="flex border-b border-line px-2" role="tablist">
          {(["text", "scan"] as const).map((t) => (
            <button key={t} role="tab" aria-selected={tab === t} onClick={() => onTab(t)}
                    className={`-mb-px border-b-2 px-3 py-2.5 text-[15px] ${tab === t ? "border-accent font-semibold text-ink" : "border-transparent text-muted hover:text-ink"}`}>
              {t === "text" ? "הדף כטקסט" : "הסריקה המלאה"}
            </button>
          ))}
        </div>
        <div className="border-b border-line px-3 py-2.5">{tools}</div>
        {tab === "text" ? text : <div className="p-2">{scan}</div>}
      </div>
    </aside>
  );
}

/** The page as running text, as in a book: approved lines dark, the active line tinted, the
 *  rest muted. A click on a line opens it. */
export function PageText({ lines, activeId, onPick }: { lines: Line[]; activeId: string | null; onPick: (id: string) => void }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = box.current?.querySelector<HTMLElement>(`[data-pl="${activeId}"]`);
    const b = box.current;
    if (!el || !b) return;
    const r = el.getBoundingClientRect(), br = b.getBoundingClientRect();
    if (r.top < br.top || r.bottom > br.bottom) b.scrollBy({ top: r.top - br.top - br.height / 3, behavior: "smooth" });
  }, [activeId]);
  return (
    <div ref={box} className="max-h-[calc(100dvh-260px)] min-h-[200px] overflow-auto px-4 py-3 font-text text-[19px] leading-[33px] max-lg:max-h-[60dvh]">
      {lines.map((l, i) => {
        const on = l.id === activeId;
        return (
          <span key={l.id}>
            <span data-pl={l.id} role="button" tabIndex={-1} onClick={() => onPick(l.id)}
                  className={`cursor-pointer rounded-[2px] px-0.5 hover:underline hover:decoration-line-strong ${on ? "bg-accent-tint text-ink outline outline-1 outline-accent" : l.status === "approved" ? "text-ink" : "text-muted"}`}>
              <sup className="num me-0.5 font-ui text-[11px] text-muted">{i + 1}</sup>
              {!l.text ? <span className="font-ui text-[14px]">(שורה ריקה)</span>
                : !l.marks?.length ? l.text
                : markedRuns(l.text, l.marks).map((r, j) => !r.mark ? r.text
                  : <span key={j} className={`tmark-text tmark-${r.mark.kind}${r.mark.start === r.mark.end ? " tmark-point" : ""}`} title={markTitle(r.mark)}>{r.text}</span>)}
            </span>{" "}
          </span>
        );
      })}
    </div>
  );
}

/** Page-wide actions: jump between the words the engine was unsure of, and approve what is left. */
export function PageTools({ pending, doubt, confirm, onAsk, onCancel, onApprove, onNextDoubt, onOrder, onRealign, onPaste, layoutChecked, onLayoutChecked }: {
  pending: number; doubt: number; confirm: boolean; onOrder: () => void; onRealign?: () => void; onPaste: () => void;
  onAsk: () => void; onCancel: () => void; onApprove: () => void; onNextDoubt: () => void;
  layoutChecked: boolean; onLayoutChecked: (on: boolean) => void;
}) {
  if (confirm) {
    return (
      <div className="flex flex-wrap items-center gap-3 border border-accent bg-accent-tint px-3 py-2 text-[15px]" role="alertdialog" aria-label="אישור העמוד">
        <span className="min-w-0 flex-1 basis-[280px]">
          לאשר את <span className="num">{pending}</span> השורות שנותרו בעמוד?
          {doubt > 0 && <> ב-<span className="num">{doubt}</span> מהן יש מילים שהמנוע לא בטוח בהן.</>}
          {" "}שורה מאושרת נכנסת לאימון, אז אשר רק אם קראת אותן מול הסריקה. כותרות, מספרי עמוד ומילות קישור לא נכללים.
        </span>
        <button className="btn btn-primary" onClick={onApprove} autoFocus>אשר <span className="num">{pending}</span> שורות</button>
        <button className="link" onClick={onCancel}>ביטול</button>
      </div>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <button className="btn" onClick={onNextDoubt} disabled={doubt === 0} title="Alt+3">
        <SkipBack {...ICON} /> למילה המסופקת הבאה{doubt > 0 && <span className="num eyebrow">({doubt} שורות)</span>}
      </button>
      <button className="btn" onClick={onAsk} disabled={pending === 0}>
        <CheckCheck {...ICON} /> אשר את כל העמוד
      </button>
      <button className="btn" onClick={onOrder} title="לוחצים על השורות לפי סדר הקריאה הנכון, מהראשונה">
        <ListOrdered {...ICON} /> סדר את השורות
      </button>
      {onRealign && (
        <button className="btn" onClick={onRealign} title="הטקסט מהתעתוק שהועלה, מחולק שוב על השורות של העמוד לפי הסדר שלהן עכשיו">
          שבץ מחדש את התעתוק
        </button>
      )}
      <button className="btn" onClick={onPaste} title="מדביקים את התעתוק של העמוד הזה, והוא מתחלק בין השורות">
        <ClipboardPaste {...ICON} /> הדבק תעתוק לעמוד
      </button>
      <label className="inline-flex cursor-pointer items-center gap-2 text-[15px]"
             title="סמן אחרי שתיקנת את השורות בעמוד: איחוד, פיצול, הוספה, מחיקה וסוגי שורות. עמודים כאלה ילמדו את מודל זיהוי השורות.">
        <input type="checkbox" className="h-[18px] w-[18px] accent-[var(--accent)]" checked={layoutChecked}
               onChange={(e) => onLayoutChecked(e.target.checked)} />
        השורות בעמוד מזוהות נכון
      </label>
    </div>
  );
}

/** What the model read on its own, with the places where it differs from the line's text
 *  marked. Nothing when they are the same, or when the line was drawn by hand. */
