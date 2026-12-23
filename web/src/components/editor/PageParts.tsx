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
