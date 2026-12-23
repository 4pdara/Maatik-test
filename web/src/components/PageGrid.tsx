"use client";

import Link from "next/link";
import { AheadLink } from "./AheadLink";
import { useEffect, useRef, useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import { Download, RefreshCw, Trash2, X } from "lucide-react";
import { thumbUrl, waitForJob } from "@/lib/api";
import type { PageSummary } from "@/lib/types";
import { ExportDialog } from "./ExportDialog";

const ICON = { size: 18, strokeWidth: 1.5 } as const;

type State = "new" | "work" | "done" | "unread";
const STATE_TEXT: Record<State, string> = { new: "טרם הוגה", work: "בהגהה", done: "הוגה", unread: "לא זוהה" };
function stateOf(p: PageSummary): State {
  if (!p.recognized) return "unread";
  if (p.lines > 0 && p.approved === p.lines) return "done";
  return p.approved > 0 ? "work" : "new";
}
const STATE_CLS: Record<State, string> = {
  done: "chip chip-ok font-semibold", work: "chip border-transparent bg-accent-tint text-ink", new: "chip", unread: "chip border-dashed",
};
type Filter = "all" | State | "test";

/** The pages of a manuscript. Anyone signed in (editors too) can tick pages (Shift+click for a range) and delete
 *  them together; they disappear at once, and the engine moves them aside in one request. */
export function PageGrid({ slug, pages, numbering = 0 }: { slug: string; pages: PageSummary[]; numbering?: number }) {
  const router = useRouter();
  const [, startTransition] = useTransition();
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [gone, setGone] = useState<Set<number>>(new Set());
  const [ask, setAsk] = useState(false);
  const [exportTarget, setExportTarget] = useState<{ pageNo?: number; pages?: number[] } | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const lastClicked = useRef<number | null>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const present = pages.filter((p) => !gone.has(p.page));
  const shown = present.filter((p) => filter === "all" || (filter === "test" ? p.test : stateOf(p) === filter));
  const counts: Record<Filter, number> = {
    all: present.length, new: 0, work: 0, done: 0, unread: 0, test: present.filter((p) => p.test).length,
  };
  present.forEach((p) => { counts[stateOf(p)]++; });

  // Pages the server no longer lists are really gone: forget them.
  useEffect(() => {
    const listed = new Set(pages.map((p) => p.page));
    setGone((g) => new Set([...g].filter((n) => listed.has(n))));
  }, [pages]);

  useEffect(() => {
    if (!ask) return;
    cancelRef.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setAsk(false); };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [ask]);

  function toggle(n: number, shift: boolean) {
    const anchor = lastClicked.current; // read now: the updater below runs later
    lastClicked.current = n;
    setPicked((cur) => {
      const next = new Set(cur);
      const on = !cur.has(n);
      if (shift && anchor !== null) {
        const [a, b] = [anchor, n].sort((x, y) => x - y);
        shown.forEach((p) => { if (p.page >= a && p.page <= b) { if (on) next.add(p.page); else next.delete(p.page); } });
      } else if (on) next.add(n); else next.delete(n);
      return next;
    });
  }

  const chosen = shown.filter((p) => picked.has(p.page));
  const approvedIn = chosen.reduce((a, p) => a + p.approved, 0);
  const testIn = chosen.filter((p) => p.test).length;

  // Pages being read again (their lines change when they are done).
  const [turning, setTurning] = useState<Set<number>>(new Set());
  const poor = shown.filter((p) => p.poor_lines && !turning.has(p.page));
  // Pages where the split of the transcription has slipped (several lines with another line's text).
  const off = pages.filter((p) => p.placement?.off);

  // Read the chosen pages again with the engine (pages with work in them are kept as they are).
  async function reread() {
    const nums = chosen.map((p) => p.page);
    setPicked(new Set());
    setTurning((t) => new Set([...t, ...nums]));
    setMsg({ ok: true, text: `קורא מחדש ${nums.length} עמודים…` });
    try {
      const jobs = await Promise.all(nums.map(async (n) => {
        const r = await fetch(`/api/engine/v1/manuscripts/${slug}/pages/${n}/recognize`, { method: "POST" });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `שגיאה ${r.status}`);
        return d.job_id as string;
      }));
      await Promise.all(jobs.map((j) => waitForJob(j).catch(() => null)));
      setMsg({ ok: true, text: "העמודים נקראו מחדש. עמודים שכבר עבדת עליהם לא השתנו." });
      startTransition(() => router.refresh());
    } catch (e) {
      setMsg({ ok: false, text: `הקריאה מחדש נכשלה: ${(e as Error).message}` });
    } finally {
      setTurning((t) => new Set([...t].filter((n) => !nums.includes(n))));
    }
  }

  async function remove() {
    const nums = chosen.map((p) => p.page);
    setAsk(false);
    setGone((g) => new Set([...g, ...nums]));
    setPicked(new Set());
    setMsg({ ok: true, text: nums.length === 1 ? `עמוד ${nums[0]} נמחק. אפשר להחזיר אותו מ"עמודים שנמחקו" למטה.` : `${nums.length} עמודים נמחקו. אפשר להחזיר אותם מ"עמודים שנמחקו" למטה.` });
    try {
      const r = await fetch(`/api/engine/v1/manuscripts/${slug}/pages/delete`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pages: nums }),
      });
      if (!r.ok) {
        const d = await r.json().catch(() => ({}));
        throw new Error(typeof d.detail === "string" ? d.detail : `שגיאה ${r.status}`);
      }
      startTransition(() => router.refresh());
    } catch (e) {
      setGone((g) => new Set([...g].filter((n) => !nums.includes(n))));
      setMsg({ ok: false, text: `המחיקה נכשלה, והעמודים חזרו לרשימה: ${(e as Error).message}` });
    }
  }

  return (
    <>
      {(chosen.length > 0 || msg) && (
        <div className="sticky top-0 z-10 mb-4 flex flex-wrap items-center gap-x-3 gap-y-2 border border-line bg-accent-tint px-4 py-2" role="status">
          {chosen.length > 0 ? (
            <>
              <b>נבחרו <span className="num">{chosen.length}</span> עמודים</b>
              <span className="eyebrow num">{chosen.map((p) => p.page).join(", ")}</span>
              <span className="flex-1" />
              <button className="btn bg-paper" onClick={() => setExportTarget({ pages: chosen.map((p) => p.page) })}
                      title="ייצוא העמודים שנבחרו (קובץ אחד או כל עמוד בנפרד, טקסט נוכחי או קריאת המודל)">
                <Download {...ICON} /> ייצוא
              </button>
              <button className="btn bg-paper" onClick={reread} title="המנוע ימצא את השורות ויקרא את העמוד מחדש, עם המודל הנוכחי. עמוד שכבר עבדת עליו לא משתנה.">
                <RefreshCw {...ICON} /> זהה מחדש
              </button>
              <button className="btn btn-danger border-danger bg-paper" onClick={() => setAsk(true)}>
                <Trash2 {...ICON} /> {chosen.length === 1 ? "מחק את העמוד" : `מחק ${chosen.length} עמודים`}
              </button>
              <button className="btn btn-quiet" onClick={() => setPicked(new Set())}>בטל בחירה</button>
            </>
          ) : (
            <>
              <span className={msg!.ok ? "" : "text-danger"}>{msg!.text}</span>
              <span className="flex-1" />
              <button className="btn btn-quiet btn-icon" onClick={() => setMsg(null)} aria-label="סגור את ההודעה"><X {...ICON} /></button>
            </>
          )}
        </div>
      )}
      <div className="mb-3 flex flex-wrap items-center gap-2 phone:-mx-4 phone:flex-nowrap phone:overflow-x-auto phone:px-4 phone:[scrollbar-width:none]" role="group" aria-label="סינון לפי מצב">
        {(["all", "new", "work", "done", "test", "unread"] as Filter[]).filter((f) => f === "all" || counts[f] > 0).map((f) => (
          <button key={f} type="button" aria-pressed={filter === f} onClick={() => setFilter(f)}
                  className="pillchip">
            {f === "all" ? "הכול" : f === "test" ? "עמודי בדיקה" : STATE_TEXT[f]} <span className="c">{counts[f]}</span>
          </button>
        ))}
        {poor.length > 0 && chosen.length === 0 && (
          <button type="button" className="pillchip" onClick={() => setPicked(new Set(poor.map((p) => p.page)))}
                  title="עמודים שבהם המנוע מצא רק רסיסי שורות, או לא מצא שורות. אחרי הבחירה: זהה מחדש.">
            בחר את העמודים שלא זוהו טוב <span className="c num">{poor.length}</span>
          </button>
        )}
        {shown.length > 1 && chosen.length === 0 && (
          <span className="eyebrow ms-auto phone:hidden">לבחירת כמה עמודים: סמן את התיבה. Shift+לחיצה בוחר טווח.</span>
        )}
      </div>
      {off.length > 0 && (
        <div className="alert alert-danger mb-3 flex flex-wrap items-baseline gap-x-3 gap-y-1" role="status">
          <b className="text-danger">שיבוץ התעתוק חשוד {off.length === 1 ? "בעמוד" : "בעמודים"}{" "}
            {off.map((p, i) => <span key={p.page}>{i > 0 && ", "}<Link href={`/m/${slug}/p/${p.page}`} prefetch={false} className="num text-danger">{p.page}</Link></span>)}
          </b>
          <span className="text-muted">
            בכל אחד מהם כמה שורות קיבלו טקסט שרחוק מאוד ממה שהמודל קרא בהן, כנראה טקסט של שורה אחרת.
            כדאי לבדוק את החלוקה של התעתוק לעמודים ולשורות לפני שמאשרים.
          </span>
        </div>
      )}
      {shown.length === 0 && <p className="alert text-muted">אין עמודים במצב הזה.</p>}
      {shown.length > 0 && (
      <div className="border border-line bg-surface">
        <div className="grid grid-cols-[32px_52px_minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1.6fr)_116px] items-center gap-4 border-b border-line px-4 py-2 text-[15px] text-muted max-md:hidden" aria-hidden="true">
          <span /><span>סריקה</span><span>עמוד</span><span>מצב</span><span>שורות מאושרות</span><span />
        </div>
        <ul className="m-0 list-none p-0">
        {shown.map((p) => {
          const st = stateOf(p);
          const on = picked.has(p.page);
          const share = p.lines ? Math.round((100 * p.approved) / p.lines) : 0;
          const href = `/m/${slug}/p/${p.page}`;
          return (
            <li key={p.page} className={`grid grid-cols-[32px_52px_minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1.6fr)_116px] items-center gap-4 border-b border-line px-4 py-2 last:border-b-0 max-md:grid-cols-[28px_44px_minmax(0,1fr)_auto] max-md:gap-x-3 max-md:gap-y-1.5 ${on ? "bg-accent-tint" : ""}`}>
              <span className="grid place-items-center">
                <input type="checkbox" className="h-5 w-5 cursor-pointer accent-[var(--accent)]" checked={on}
                       onChange={() => {}} onClick={(e) => toggle(p.page, e.shiftKey)}
                       aria-label={`בחר את עמוד ${p.page}`} />
              </span>
              <span className="block h-[64px] w-[48px] overflow-hidden border border-line bg-scan max-md:h-[56px] max-md:w-[42px]">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={thumbUrl(slug, p.page, numbering)} alt="" loading="lazy" className="h-full w-full object-cover" />
              </span>
              <span className="grid min-w-0">
                {p.recognized ? <AheadLink href={href} className="font-text text-[19px] font-medium text-ink no-underline hover:underline">עמוד <span className="num">{p.page}</span></AheadLink>
                              : <span className="font-text text-[19px] font-medium text-muted">עמוד <span className="num">{p.page}</span></span>}
                {p.label && <bdi className="eyebrow truncate text-[13px]">{p.label}</bdi>}
              </span>
              <span className="flex flex-wrap gap-1.5 max-md:col-start-3 max-md:col-end-5">
                <span className={STATE_CLS[st]}>{STATE_TEXT[st]}</span>
                {p.test && <span className="chip chip-test" title="לא נכנס לאימון. משמש למדידה.">בדיקה</span>}
                {p.placement?.off && <span className="chip border-danger text-danger" title={`${p.placement.suspect} מתוך ${p.placement.main} שורות קיבלו טקסט שרחוק מאוד ממה שהמודל קרא בהן`}>שיבוץ חשוד</span>}
                {turning.has(p.page) ? <span className="chip">נקרא מחדש…</span>
                  : p.poor_lines && <span className="chip chip-test" title="המנוע מצא רק רסיסי שורות, או לא מצא שורות. סמן את העמוד ולחץ זהה מחדש.">שורות לא זוהו טוב</span>}
              </span>
              <span className="flex items-center gap-3 text-[14px] text-muted max-md:col-start-3 max-md:col-end-5">
                {p.recognized && <>
                  <span className="bar bar-ok flex-1" aria-hidden="true"><span style={{ width: `${share}%` }} /></span>
                  <span className="num whitespace-nowrap">{p.approved}/{p.lines}</span>
                </>}
              </span>
              <span className="flex items-center justify-end gap-2 max-md:hidden">
                {p.recognized && (
                  <>
                    <button type="button" className="btn btn-icon btn-quiet min-h-9 min-w-9 px-1.5"
                            onClick={() => setExportTarget({ pageNo: p.page })}
                            title={`ייצוא עמוד ${p.page} בלבד`} aria-label={`ייצוא עמוד ${p.page}`}>
                      <Download size={16} strokeWidth={1.5} />
                    </button>
                    <AheadLink href={href} className="link">{st === "done" ? "פתח" : "הגה"}</AheadLink>
                  </>
                )}
              </span>
            </li>
          );
        })}
        </ul>
      </div>
      )}
      {exportTarget && (
        <ExportDialog slug={slug} pageNo={exportTarget.pageNo} initialPages={exportTarget.pages}
                      totalPages={present.length} onClose={() => setExportTarget(null)} />
      )}
      {ask && (
        <div className="scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) setAsk(false); }}>
          <div className="dialog max-w-[520px]" role="dialog" aria-modal="true" aria-labelledby="del-title">
            <header className="flex items-center gap-3 border-b border-line px-7 pb-3 pt-5 phone:px-4">
              <h2 id="del-title" className="title m-0 flex-1">
                {chosen.length === 1 ? <>למחוק את עמוד <span className="num">{chosen[0].page}</span>?</> : <>למחוק <span className="num">{chosen.length}</span> עמודים?</>}
              </h2>
              <button className="btn btn-icon" onClick={() => setAsk(false)} aria-label="סגור"><X {...ICON} /></button>
            </header>
            <div className="grid gap-4 px-7 pb-7 pt-5 phone:px-4">
              <p className="m-0">
                העמודים <span className="num">{chosen.map((p) => p.page).join(", ")}</span> יוצאים מכתב היד: מהרשימה, מהייצוא, מהאימון ומהמדידה.
                הסריקות וכל מה שנעשה בהן נשמרים בצד, ואפשר להחזיר כל עמוד מ"עמודים שנמחקו" שבתחתית הדף.
              </p>
              {approvedIn > 0 && <p className="m-0"><b className="num">{approvedIn}</b> שורות מאושרות לא ישמשו לאימון כל עוד העמודים מחוקים.</p>}
              {testIn > 0 && <p className="m-0">{testIn === 1 ? "אחד מהם עמוד בדיקה" : `${testIn} מהם עמודי בדיקה`}: המדידה של המודל תהיה על פחות שורות.</p>}
              <div className="flex flex-wrap gap-2">
                <button className="btn btn-danger border-danger phone:basis-full" onClick={remove}>
                  <Trash2 {...ICON} /> {chosen.length === 1 ? `מחק את עמוד ${chosen[0].page}` : `מחק ${chosen.length} עמודים`}
                </button>
                <button ref={cancelRef} className="btn phone:basis-full" onClick={() => setAsk(false)}>השאר אותם</button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
