"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { X } from "lucide-react";
import { replaceInManuscript, searchManuscript, type SearchHit, type SearchResult } from "@/lib/api";

const key = (h: { page: number; line_id: string }) => `${h.page}:${h.line_id}`;

/** Search the whole manuscript, and correct a recurring misreading everywhere at once.
 *  The person sees every line before it changes, and can leave any of them out. */
export function SearchDialog({ slug, pageNo, initial, onClose, beforeReplace, afterReplace, onPickHere }: {
  slug: string; pageNo: number; initial: string; onClose: () => void;
  /** Saves the open page first; false if it could not be saved. */
  beforeReplace: () => Promise<boolean>;
  afterReplace: (revisions: Record<string, number>) => Promise<void>;
  onPickHere: (lineId: string) => void;
}) {
  const [find, setFind] = useState(initial);
  const [repl, setRepl] = useState("");
  const [whole, setWhole] = useState(true);
  const [result, setResult] = useState<SearchResult | null>(null);
  const [searched, setSearched] = useState<{ find: string; whole: boolean } | null>(null);
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const findRef = useRef<HTMLInputElement>(null);

  useEffect(() => { findRef.current?.focus(); findRef.current?.select(); }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [onClose]);

  async function run(e?: React.FormEvent) {
    e?.preventDefault();
    const q = find.trim();
    if (!q) return;
    setBusy(true); setMsg(null);
    try {
      const r = await searchManuscript(slug, q, whole);
      setResult(r);
      setSearched({ find: q, whole });
      setChosen(new Set(r.hits.map(key)));
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  async function replaceChosen() {
    if (!result || !searched || !chosen.size) return;
    setBusy(true); setMsg(null);
    try {
      if (!(await beforeReplace())) {
        setMsg({ ok: false, text: "העמוד הפתוח לא נשמר, ולכן לא החלפתי. נסה שוב אחרי שהשמירה מצליחה." });
        return;
      }
      const targets = result.hits.filter((h) => chosen.has(key(h))).map((h) => ({ page: h.page, line_id: h.line_id }));
      const r = await replaceInManuscript(slug, { find: searched.find, replace: repl, whole: searched.whole, targets });
      await afterReplace(r.revisions);
      setMsg({ ok: true, text: `הוחלף ב-${r.lines_changed} שורות, ב-${r.pages_changed} עמודים. שורות שאושרו נשארו מאושרות.` });
      const again = await searchManuscript(slug, searched.find, searched.whole);
      setResult(again);
      setChosen(new Set(again.hits.map(key)));
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  const byPage = useMemo(() => {
    const m = new Map<number, SearchHit[]>();
    for (const h of result?.hits ?? []) m.set(h.page, [...(m.get(h.page) ?? []), h]);
    return [...m.entries()];
  }, [result]);
  const toggle = (k: string) => setChosen((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });

  return (
    <div className="scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="dialog flex flex-col" role="dialog" aria-modal="true" aria-labelledby="search-title">
        <header className="flex items-center gap-3 border-b border-line px-7 pb-3 pt-5 phone:px-4">
          <h2 id="search-title" className="title m-0 flex-1">חיפוש והחלפה בכל כתב היד</h2>
          <button className="btn btn-icon" onClick={onClose} aria-label="סגור"><X size={18} strokeWidth={1.5} /></button>
        </header>
        <form onSubmit={run} className="grid gap-3 border-b border-line px-7 py-4 phone:px-4">
          <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-3 phone:grid-cols-1">
            <label className="grid gap-1">
              <span className="eyebrow">מה לחפש</span>
              <input ref={findRef} className="field" dir="rtl" lang="he" autoComplete="off" spellCheck={false}
                     style={{ fontSize: 20 }} value={find} onChange={(e) => setFind(e.target.value)} maxLength={200} />
            </label>
            <label className="grid gap-1">
              <span className="eyebrow">להחליף ב (ריק: למחוק)</span>
              <input className="field" dir="rtl" lang="he" autoComplete="off" spellCheck={false}
                     style={{ fontSize: 20 }} value={repl} onChange={(e) => setRepl(e.target.value)} maxLength={200} />
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <label className="inline-flex cursor-pointer items-center gap-2 text-[15px]">
              <input type="checkbox" className="h-[18px] w-[18px] accent-[var(--accent)]" checked={whole} onChange={(e) => setWhole(e.target.checked)} />
              מילה שלמה בלבד
            </label>
            <span className="flex-1" />
            <button className="btn" type="submit" disabled={busy || !find.trim()}>חפש</button>
          </div>
        </form>

        <div className="grid gap-4 px-7 py-4 phone:px-4">
          {msg && <p className={`m-0 ${msg.ok ? "" : "text-danger"}`} role="status">{msg.text}</p>}
          {result && (
            <>
              <div className="flex flex-wrap items-baseline gap-x-4 gap-y-2">
                <span className="num">
                  {result.total === 0 ? "לא נמצא." : `נמצא ב-${result.total} שורות, ב-${byPage.length} עמודים`}
                  {result.truncated ? ` (מוצגות ${result.hits.length} הראשונות)` : ""}
                </span>
                {result.hits.length > 0 && (
                  <>
                    <button className="link" type="button" onClick={() => setChosen(new Set(result.hits.map(key)))}>סמן הכול</button>
                    <button className="link" type="button" onClick={() => setChosen(new Set())}>נקה סימון</button>
                    <span className="flex-1" />
                    <button className="btn btn-primary" type="button" onClick={replaceChosen} disabled={busy || !chosen.size}>
                      החלף ב-<span className="num">{chosen.size}</span> שורות מסומנות
                    </button>
                  </>
                )}
              </div>
              {byPage.map(([page, hits]) => (
                <section key={page} className="grid gap-1">
                  <h3 className="subtitle m-0">עמוד <span className="num">{page}</span>{page === pageNo ? " (העמוד הפתוח)" : ""}</h3>
                  {hits.map((h) => (
                    <div key={key(h)} className="grid grid-cols-[24px_minmax(0,1fr)_auto] items-baseline gap-3 border-b border-line py-1.5">
                      <input type="checkbox" className="h-[18px] w-[18px] self-center accent-[var(--accent)]" checked={chosen.has(key(h))}
                             onChange={() => toggle(key(h))} aria-label={`להחליף בשורה ${h.order + 1} בעמוד ${page}`} />
                      <span className="font-text text-[19px] leading-[33px] [overflow-wrap:anywhere]">
                        <Marked text={h.text} spans={h.spans} />
                      </span>
                      <span className="flex items-baseline gap-2 text-[15px] text-muted">
                        <span className="num">שורה {h.order + 1}</span>
                        {h.status === "approved" && <span className="chip chip-ok">מאושרת</span>}
                        {page === pageNo
                          ? <button className="link" type="button" onClick={() => onPickHere(h.line_id)}>פתח</button>
                          : <Link className="link" href={`/m/${slug}/p/${page}?line=${h.line_id}`}>פתח</Link>}
                      </span>
                    </div>
                  ))}
                </section>
              ))}
            </>
          )}
          {!result && <p className="eyebrow m-0">מחפש בכל העמודים שזוהו. ההחלפה משנה רק את השורות שתסמן, ונרשמת כמו תיקון שלך.</p>}
        </div>
      </div>
    </div>
  );
}

function Marked({ text, spans }: { text: string; spans: [number, number][] }) {
  const out: React.ReactNode[] = [];
  let at = 0;
  spans.forEach(([a, b], i) => {
    if (a > at) out.push(<span key={`t${i}`}>{text.slice(at, a)}</span>);
    out.push(<mark key={`m${i}`} className="bg-accent-tint text-ink [border-block-end:2px_solid_var(--accent)]">{text.slice(a, b)}</mark>);
    at = b;
  });
  if (at < text.length) out.push(<span key="end">{text.slice(at)}</span>);
  return <>{out}</>;
}
