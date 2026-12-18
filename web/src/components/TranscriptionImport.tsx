"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowDownUp, ClipboardPaste, FileUp, X } from "lucide-react";
import { PageOrder } from "./PageOrder";

interface Score { cer: number | null; wer: number | null; lines: number; chars: number; words: number }
interface PageRep {
  page: number; written: boolean; protected: boolean; lines: number; approved: number; suggested: number;
  unmatched: number; heading: number; folio: number; catchword: number; model_alone: Score | null;
  /** Lines before the start of the transcription or after its end: left as the engine read them. */
  outside?: number;
}
interface Where { page: number; line: number }
export interface ImportReport {
  file: string; at: string; dry_run: boolean;
  transcription: {
    chars: number; words: number; notes_in_brackets: number; unused_tail_chars: number; unused_tail_start: string;
    /** What was taken out before the alignment (maatik_engine/transcription.clean). */
    paragraphs?: { i: number; start: string; letters: number; suggest_skip: boolean; skipped: boolean }[];
    page_numbers?: number; numbering?: number; marks_removed?: number; skipped?: number[];
  };
  pages: PageRep[];
  totals: { lines: number; approved: number; suggested: number; likely?: number; unmatched: number; heading: number; folio: number; catchword: number };
  pages_written: number; pages_protected: number[];
  /** The pages in the order their text comes in the transcription; reordered: not by page number. */
  page_order?: number[]; reordered?: boolean; pages_not_found?: number[];
  /** Pages whose text is not in the file at all: left as they are. */
  pages_absent?: number[];
  /** Which lines the transcription covers, and how each end was set. */
  span?: { start: Where | null; end: Where | null; start_how: "marked" | "found" | "all"; end_how: "marked" | "found" | "all";
           conflict: boolean; outside_lines: number } | null;
  model_alone: (Score & { models: string[] }) | null;
}

const pct = (v: number | null | undefined) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);

/** "Upload a transcription": a Word or text file with the whole manuscript, split over the
 *  recognised lines. First a preview (nothing is saved), then the person applies it. */
export function TranscriptionImport({ slug, startOpen = false, onClose }: {
  slug: string;
  /** Opened from elsewhere (the manuscript's ⋮ menu): no button of its own; closing calls onClose. */
  startOpen?: boolean; onClose?: () => void;
}) {
  const [open, setOpenState] = useState(startOpen);
  const setOpen = (o: boolean) => { setOpenState(o); if (!o) onClose?.(); };
  /** The file to split: one chosen or pasted now, or "last": the transcription uploaded before. */
  const [file, setFile] = useState<File | "last" | null>(null);
  /** The name of the transcription uploaded before, if there is one. */
  const [lastFile, setLastFile] = useState<string | null>(null);
  const [rep, setRep] = useState<ImportReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** Paragraphs left out of the alignment (not on the pages). Null until the first preview. */
  const [skip, setSkip] = useState<number[] | null>(null);
  /** Text pasted instead of a file (sent as a text file). */
  const [pasting, setPasting] = useState(false);
  const [pasted, setPasted] = useState("");
  const [ordering, setOrdering] = useState(false);
  const router = useRouter();
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    fetch(`/api/engine/v1/manuscripts/${slug}/transcription`).then((r) => (r.ok ? r.json() : null))
      .then((d) => setLastFile(d?.file ?? null)).catch(() => setLastFile(null));
  }, [open, slug]);
  useEffect(() => {
    if (!open) return;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !busy) setOpen(false); };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [open, busy]);

  async function send(f: File | "last", dryRun: boolean, leaveOut: number[] | null) {
    setBusy(true); setError(null);
    try {
      const post = (out: number[]) => f === "last"
        ? fetch(`/api/engine/v1/manuscripts/${slug}/transcription?from_last=true&dry_run=${dryRun}&skip=${out.join(",")}`, { method: "POST" })
        : fetch(`/api/engine/v1/manuscripts/${slug}/transcription?filename=${encodeURIComponent(f.name)}&dry_run=${dryRun}&skip=${out.join(",")}`, {
          method: "POST", headers: { "Content-Type": f.type || "application/octet-stream" }, body: f,
        });
      let r = await post(leaveOut ?? []);
      let data = await r.json().catch(() => ({}));
      // The first preview: leave out at once what looks like it is not on the pages, and show
      // the preview without it (the person can bring any of it back).
      const suggested = (data as ImportReport).transcription?.paragraphs?.filter((p) => p.suggest_skip).map((p) => p.i) ?? [];
      if (r.ok && leaveOut === null && suggested.length) {
        r = await post(suggested);
        data = await r.json().catch(() => ({}));
        leaveOut = suggested;
      }
      if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `שגיאה ${r.status}`);
      setSkip(leaveOut ?? []);
      setRep(data as ImportReport);
      if (!dryRun) router.refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function reset() { setFile(null); setRep(null); setError(null); setSkip(null); setPasting(false); setPasted(""); setOrdering(false); }
  function previewPasted() {
    if (!pasted.trim() || busy) return;
    const f = new File([pasted], "תעתוק-מודבק.txt", { type: "text/plain;charset=utf-8" });
    setFile(f); setRep(null); setError(null); setSkip(null);
    void send(f, true, null);
  }
  function toggle(i: number) {
    if (!file || busy || !skip) return;
    const next = skip.includes(i) ? skip.filter((x) => x !== i) : [...skip, i];
    void send(file, true, next);
  }

  if (!open && startOpen) return null;
  if (!open) return <button className="btn" onClick={() => { reset(); setOpen(true); }}><FileUp size={18} strokeWidth={1.5} /> העלה תעתוק</button>;

  const t = rep?.totals;
  return (
    <div className="scrim" onMouseDown={(e) => { if (e.target === e.currentTarget && !busy) setOpen(false); }}>
      <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="tr-title">
        <header className="flex items-center gap-3 border-b border-line px-7 pb-3 pt-5 phone:px-4">
          <h2 id="tr-title" className="title m-0 flex-1">העלאת תעתוק</h2>
          <button ref={closeRef} className="btn btn-icon" onClick={() => setOpen(false)} disabled={busy} aria-label="סגור"><X size={18} strokeWidth={1.5} /></button>
        </header>
        <div className="grid gap-5 px-7 pb-7 pt-5 phone:px-4">
          <p className="m-0">
            קובץ Word או טקסט עם התעתוק של כתב היד, או טקסט שמדביקים, בלי צורך בסימון עמודים או שורות. התעתוק מתחלק לשורות שזוהו בכל העמודים.
            גם אם הסריקות עלו לא לפי הסדר, כל עמוד מקבל את החלק של התעתוק שלו. ואם התעתוק מתחיל באמצע עמוד, או נגמר לפני הסוף, השורות שמחוץ לו לא מקבלות טקסט.
            שורה שהחלוקה בה ודאית מאושרת ונכנסת לאימון. שורה לא ודאית מקבלת את הטקסט כהצעה, ומחכה שתאשר אותה בעורך.
          </p>
          <p className="eyebrow m-0">
            לפני השיבוץ יורדים מהטקסט: פיסוק שהוספת (פסיק, נקודה, נקודה-פסיק, סימני שאלה וקריאה, סוגריים עגולים ו-·), מספרי עמודים בשורה לבד,
            מספור בתחילת פסקה (א., ב.), מה שבסוגריים מרובעים והערות שוליים. גרש וגרשיים נשארים. הקובץ שלך לא משתנה.
          </p>
          <div className="flex flex-wrap items-center gap-3">
            <label className={`btn ${file || pasting ? "" : "btn-primary"} cursor-pointer focus-within:outline focus-within:outline-2 focus-within:outline-accent`}>
              <FileUp size={18} strokeWidth={1.5} /> {file && !pasting ? "בחר קובץ אחר" : "בחר קובץ Word או טקסט"}
              <input type="file" className="sr-only" accept=".docx,.txt,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
                     disabled={busy} onChange={(e) => { const f = e.target.files?.[0] ?? null; setPasting(false); setFile(f); setRep(null); setError(null); setSkip(null); if (f) void send(f, true, null); e.target.value = ""; }} />
            </label>
            {!pasting && (
              <button className="btn" disabled={busy} onClick={() => { setPasting(true); setFile(null); setRep(null); setError(null); setSkip(null); }}>
                <ClipboardPaste size={18} strokeWidth={1.5} /> הדבק טקסט
              </button>
            )}
            {lastFile && !pasting && file !== "last" && (
              <button className="btn" disabled={busy} title="אחרי שסימנת בעורך איפה התעתוק מתחיל או נגמר"
                      onClick={() => { setFile("last"); setRep(null); setError(null); setSkip(null); void send("last", true, null); }}>
                שבץ שוב את התעתוק שהועלה
              </button>
            )}
            {file && !pasting && <span className="font-medium [overflow-wrap:anywhere]" dir="auto">{file === "last" ? `התעתוק שהועלה: ${lastFile ?? ""}` : file.name}</span>}
          </div>
          {pasting && (
            <div className="grid gap-3">
              <textarea className="field min-h-[200px] w-full font-text text-[19px] leading-8" dir="rtl" autoFocus
                        value={pasted} onChange={(e) => setPasted(e.target.value)} disabled={busy}
                        aria-label="התעתוק של כתב היד" placeholder="הדבק כאן את התעתוק של כל כתב היד (Ctrl+V)" />
              <div className="flex flex-wrap items-center gap-3">
                <button className="btn btn-primary" disabled={busy || !pasted.trim()} onClick={previewPasted}>
                  {rep ? "הצג שוב עם הטקסט הזה" : "הצג תצוגה מקדימה"}
                </button>
                <span className="eyebrow">לתעתוק של עמוד אחד: "הדבק תעתוק לעמוד" בעורך.</span>
              </div>
            </div>
          )}
          {busy && <p className="eyebrow m-0" role="status">{rep && !rep.dry_run ? "שומר…" : "משבץ את התעתוק בשורות…"}</p>}
          {error && <p className="alert alert-danger" role="alert">{error}</p>}

          {rep && t && (
            <>
              <section className="grid gap-2 border-y border-line py-4">
                <h3 className="subtitle m-0">{rep.dry_run ? "תצוגה מקדימה: עדיין לא נשמר דבר" : "נשמר"}</h3>
                <p className="num m-0">
                  {t.approved} שורות {rep.dry_run ? "יאושרו" : "אושרו"} · {t.suggested} עם הצעה לבדיקה{t.likely ? ` (מהן ${t.likely} "כנראה נכון": אפשר לבחור את כולן ולאשר יחד)` : ""} · {t.unmatched} בלי טקסט מהתעתוק
                  {" "}· מתוך {t.lines} שורות ב-{rep.pages.length} עמודים
                </p>
                <p className="num eyebrow m-0">
                  סומנו לבד: {t.heading} כותרות, {t.folio} מספרי עמוד, {t.catchword} מילות קישור. הן לא נכנסות לתעתוק הרציף, ואפשר לשנות כל אחת בעורך.
                  {rep.transcription.notes_in_brackets > 0 && ` ${rep.transcription.notes_in_brackets} קטעים בסוגריים מרובעים נשארו מחוץ לשורות.`}
                </p>
                {rep.model_alone && (
                  <p className="num m-0">
                    <b>המודל לבד, לפני התעתוק:</b> {pct(rep.model_alone.cer)} שגיאות באותיות, {pct(rep.model_alone.wer)} במילים,
                    {" "}על {rep.model_alone.lines} השורות שאושרו ({rep.model_alone.models.join(", ")}).
                  </p>
                )}
                {rep.span && (rep.span.start_how !== "all" || rep.span.end_how !== "all") && rep.span.start && rep.span.end && (
                  <p className="m-0">
                    התעתוק מתחיל בעמוד <span className="num">{rep.span.start.page}</span>, שורה <span className="num">{rep.span.start.line}</span>
                    {" "}({rep.span.start_how === "marked" ? "סימנת" : rep.span.start_how === "found" ? "נמצא לבד" : "מההתחלה"})
                    {" "}ונגמר בעמוד <span className="num">{rep.span.end.page}</span>, שורה <span className="num">{rep.span.end.line}</span>
                    {" "}({rep.span.end_how === "marked" ? "סימנת" : rep.span.end_how === "found" ? "נמצא לבד" : "עד הסוף"}).
                    {" "}<span className="num">{rep.span.outside_lines}</span> שורות מחוץ לתעתוק נשארות כמו שהמנוע קרא.
                    {" "}<span className="eyebrow">לא נכון? בעורך, ב"עוד פעולות" של השורה: "התעתוק מתחיל בשורה הזו", ואז "שבץ שוב את התעתוק שהועלה".</span>
                  </p>
                )}
                {rep.span?.conflict && (
                  <p className="m-0 text-danger">הסימון של תחילת התעתוק בא אחרי הסימון של סופו, ולכן לא נלקח בחשבון. בדוק את הסימונים בעורך.</p>
                )}
                {rep.reordered && rep.page_order && (
                  <p className="m-0">
                    העמודים לא מסודרים לפי התעתוק. כל עמוד שובץ לפי המקום של הטקסט שלו בתעתוק, בסדר הזה:
                    {" "}<span className="num">{rep.page_order.join(", ")}</span>.
                  </p>
                )}
                {rep.pages_absent && rep.pages_absent.length > 0 && (
                  <p className="m-0">
                    הטקסט של עמודים <span className="num">{rep.pages_absent.join(", ")}</span> לא נמצא בתעתוק, ולכן הם לא משתנים.
                    {" "}אם יש לך את התעתוק שלהם, אפשר להדביק אותו לכל עמוד בעורך ("הדבק תעתוק לעמוד").
                  </p>
                )}
                {rep.pages_not_found && rep.pages_not_found.length > 0 && (
                  <p className="m-0">
                    לא מצאתי בוודאות את המקום בתעתוק של עמודים <span className="num">{rep.pages_not_found.join(", ")}</span>.
                    הם שובצו אחרי העמוד שלפניהם במספור. כדאי לבדוק אותם, או להדביק להם את התעתוק בעורך ("הדבק תעתוק לעמוד").
                  </p>
                )}
                {rep.pages_protected.length > 0 && (
                  <p className="m-0">עמודים שכבר עבדת עליהם בעורך לא ישתנו: <span className="num">{rep.pages_protected.join(", ")}</span>.</p>
                )}
                {rep.transcription.unused_tail_chars > 200 && (
                  <p className="m-0 text-danger">
                    סוף התעתוק (<span className="num">{rep.transcription.unused_tail_chars.toLocaleString("he-IL")}</span> אותיות) לא שובץ באף שורה. אולי חסרים עמודים בסריקה.
                    {" "}מתחיל ב: <span className="font-text">{rep.transcription.unused_tail_start}…</span>
                  </p>
                )}
              </section>
              {rep.transcription.paragraphs && rep.transcription.paragraphs.length > 0 && (
                <section className="grid gap-2">
                  <h3 className="subtitle m-0">פסקאות שלא כתובות בכתב היד</h3>
                  <p className="m-0 text-[15px]">
                    סמן כותרת, פרטי קטלוג או הערה שלך שלא מופיעים בסריקות. הן יישארו מחוץ לשיבוץ, והתצוגה מתעדכנת.
                    {rep.transcription.paragraphs.some((p) => p.suggest_skip) && " מה שנראה כזה כבר סומן."}
                  </p>
                  <p className="num eyebrow m-0">
                    ירדו מהטקסט: {rep.transcription.marks_removed ?? 0} סימני פיסוק · {rep.transcription.page_numbers ?? 0} מספרי עמודים · {rep.transcription.numbering ?? 0} מספורים בתחילת פסקה
                  </p>
                  <ul className="m-0 grid max-h-[260px] list-none grid-cols-[minmax(0,1fr)] overflow-y-auto overflow-x-hidden border border-line p-0">
                    {rep.transcription.paragraphs.map((p) => {
                      const out = skip?.includes(p.i) ?? false;
                      return (
                        <li key={p.i} className="border-b border-line last:border-b-0">
                          <label className={`flex cursor-pointer items-baseline gap-3 px-3 py-2 ${out ? "bg-surface text-muted" : ""}`}>
                            <input type="checkbox" className="h-[18px] w-[18px] shrink-0 translate-y-[3px] accent-[var(--accent)]" checked={out}
                                   disabled={busy} onChange={() => toggle(p.i)} aria-label={`לא בכתב היד: ${p.start.slice(0, 40)}`} />
                            <span className={`min-w-0 flex-1 truncate font-text text-[17px] ${out ? "line-through" : ""}`} dir="auto">{p.start}</span>
                            <span className="num shrink-0 text-[13px] text-muted">{p.letters} אותיות</span>
                          </label>
                        </li>
                      );
                    })}
                  </ul>
                </section>
              )}
              <div className="overflow-x-auto">
                <table className="num w-full min-w-[560px] border-collapse text-[16px]">
                  <thead><tr className="text-[15px] text-muted">
                    {["עמוד", "שורות", "אושרו", "הצעות", "בלי טקסט", "מחוץ לתעתוק", "כותרת · מס׳ עמוד · קישור", "המודל לבד"].map((h) => <th key={h} className="border-b border-line p-2 text-start font-medium">{h}</th>)}
                  </tr></thead>
                  <tbody>{rep.pages.map((p) => (
                    <tr key={p.page} className={p.protected ? "text-muted" : ""}>
                      <td className="border-b border-line p-2">{p.page}</td>
                      {p.protected ? <td className="border-b border-line p-2" colSpan={7}>לא משתנה: יש בו עבודה שלך</td> : (
                        <>
                          <td className="border-b border-line p-2">{p.lines}</td>
                          <td className="border-b border-line p-2">{p.approved}</td>
                          <td className="border-b border-line p-2">{p.suggested}</td>
                          <td className="border-b border-line p-2">{p.unmatched}</td>
                          <td className="border-b border-line p-2">{p.outside ?? 0}</td>
                          <td className="border-b border-line p-2">{p.heading} · {p.folio} · {p.catchword}</td>
                          <td className="border-b border-line p-2">{pct(p.model_alone?.cer)}</td>
                        </>
                      )}
                    </tr>
                  ))}</tbody>
                </table>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                {rep.dry_run ? (
                  <>
                    <button className="btn btn-primary" disabled={busy || !file || rep.pages_written === 0} onClick={() => file && void send(file, false, skip ?? [])}>
                      שמור את השיבוץ ב-<span className="num">{rep.pages_written}</span> עמודים
                    </button>
                    <button className="btn btn-quiet" disabled={busy} onClick={() => setOpen(false)}>ביטול</button>
                  </>
                ) : (
                  <>
                    {rep.reordered && (
                      <section className="grid w-full gap-2 border border-line p-3">
                        <p className="m-0">
                          מספרי העמודים לא לפי הסדר של התעתוק, ולכן גם הייצוא ל-Word יוצא לא לפי הסדר. אפשר לתת לעמודים מספרים חדשים לפי התעתוק.
                        </p>
                        {ordering ? <PageOrder slug={slug} /> : (
                          <div><button className="btn" onClick={() => setOrdering(true)}><ArrowDownUp size={18} strokeWidth={1.5} /> סדר את העמודים לפי התעתוק</button></div>
                        )}
                      </section>
                    )}
                    <span>עכשיו כדאי לעבור על השורות עם ההצעות בעורך, ואחר כך ללחוץ "שפר את המודל".</span>
                    <button className="btn" onClick={() => setOpen(false)}>סגור</button>
                  </>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
