"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { Download, FileText, FileUp, PenLine } from "lucide-react";
import { exportUrl } from "@/lib/api";
import { readyPages } from "@/lib/ready-pages";
import { PERMISSIONS, SCRIPT_TYPES } from "./ManuscriptSettings";

const ICON = { size: 18, strokeWidth: 1.5 } as const;
const UPLOADS_AT_ONCE = 3;

type Phase = "form" | "preparing" | "working" | "done" | "error";
type PageState = "waiting" | "uploading" | "reading" | "ready" | "failed";

async function json<T>(r: Promise<Response>): Promise<T> {
  const res = await r;
  const d = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof d.detail === "string" ? d.detail : `שגיאה ${res.status}`);
  return d as T;
}

/** A manuscript in, a transcription out: name and files, then every page is uploaded and read
 *  at once, and the machine transcription can be downloaded (Word or text) a few minutes later.
 *  Proofreading in the editor stays possible afterwards. */
export function QuickTranscribe({ isAdmin }: { isAdmin: boolean }) {
  const [phase, setPhase] = useState<Phase>("form");
  const [files, setFiles] = useState<File[]>([]);
  const [prep, setPrep] = useState("");
  const [pages, setPages] = useState<PageState[]>([]);
  const [slug, setSlug] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const started = useRef<number>(0);
  const [took, setTook] = useState<number | null>(null);

  const setPage = (i: number, s: PageState) => setPages((p) => p.map((x, j) => (j === i ? s : x)));

  async function start(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!files.length) { setError("בחר קבצים: סריקות (תמונות) או PDF."); return; }
    const f = new FormData(e.currentTarget);
    setError(null);
    setPhase("preparing");
    started.current = Date.now();
    try {
      const ms = await json<{ slug: string }>(fetch("/api/engine/v1/manuscripts", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: f.get("name"), source: f.get("source") }),
      }));
      setSlug(ms.slug);
      const meta: Record<string, unknown> = { script_type: f.get("script_type") || null };
      if (isAdmin) meta.training_permission = f.get("permission");
      await json(fetch(`/api/engine/v1/manuscripts/${ms.slug}/meta`, {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(meta),
      }));
      const blobs = await readyPages(files, setPrep);
      if (!blobs.length) throw new Error("לא נמצאו בקבצים תמונות או עמודי PDF.");
      setPages(blobs.map(() => "waiting"));
      setPhase("working");

      // Upload a few pages at a time; each starts its recognition as soon as it is in.
      const jobs: (string | null)[] = blobs.map(() => null);
      let next = 0;
      const worker = async () => {
        while (next < blobs.length) {
          const i = next++;
          setPage(i, "uploading");
          try {
            const put = await fetch(`/api/engine/v1/manuscripts/${ms.slug}/pages/${i + 1}/image`, {
              method: "PUT", headers: { "Content-Type": "image/jpeg" }, body: blobs[i],
            });
            if (!put.ok) throw new Error(String(put.status));
            const job = await json<{ job_id: string }>(fetch(`/api/engine/v1/manuscripts/${ms.slug}/pages/${i + 1}/recognize`, { method: "POST" }));
            jobs[i] = job.job_id;
            setPage(i, "reading");
          } catch { setPage(i, "failed"); }
        }
      };
      await Promise.all(Array.from({ length: UPLOADS_AT_ONCE }, worker));

      // Wait for every page to be read.
      const open = new Set(jobs.map((j, i) => (j ? i : -1)).filter((i) => i >= 0));
      for (let round = 0; open.size && round < 240; round++) {
        await new Promise((ok) => setTimeout(ok, 4000));
        await Promise.all([...open].map(async (i) => {
          try {
            const s = await json<{ status: string }>(fetch(`/api/engine/v1/jobs/${jobs[i]}`));
            if (s.status === "done") { setPage(i, "ready"); open.delete(i); }
            if (s.status === "failed") { setPage(i, "failed"); open.delete(i); }
          } catch { /* ask again next round */ }
        }));
      }
      setTook(Math.round((Date.now() - started.current) / 1000));
      setPhase("done");
    } catch (err) {
      setError((err as Error).message);
      setPhase("error");
    }
  }

  const ready = pages.filter((p) => p === "ready").length;
  const failed = pages.filter((p) => p === "failed").length;
  const uploaded = pages.filter((p) => p === "reading" || p === "ready").length;

  if (phase === "form" || phase === "error") {
    return (
      <form onSubmit={start} className="grid max-w-[640px] gap-5">
        <label className="grid gap-1"><span>שם כתב היד</span><input name="name" required maxLength={200} autoFocus className="field text-[19px]" /></label>
        <label className="grid gap-1"><span>מקור / לקוח (לא חובה)</span><input name="source" maxLength={500} className="field text-[17px]" /></label>
        <div className="flex flex-wrap gap-4">
          <label className="grid min-w-[200px] flex-1 gap-1">
            <span>סוג הכתב</span>
            <select name="script_type" defaultValue="" className="select">
              <option value="">לא ידוע</option>
              {Object.entries(SCRIPT_TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          {isAdmin && (
            <label className="grid min-w-[260px] flex-[2] gap-1">
              <span>מותר ללמד ממנו את המודל הכללי?</span>
              <select name="permission" defaultValue="none" className="select">
                {Object.entries(PERMISSIONS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
          )}
        </div>
        <label className="grid cursor-pointer place-items-center gap-2 border-2 border-dashed border-line-strong bg-surface px-4 py-8 text-center focus-within:outline focus-within:outline-2 focus-within:outline-accent"
               onDragOver={(e) => e.preventDefault()}
               onDrop={(e) => { e.preventDefault(); setFiles([...e.dataTransfer.files]); }}>
          <FileUp size={28} strokeWidth={1.5} aria-hidden="true" />
          <span className="font-medium">{files.length ? `${files.length} קבצים נבחרו` : "בחר או גרור לכאן את הסריקות"}</span>
          <span className="eyebrow">תמונות או PDF. העמודים לפי סדר שמות הקבצים (2 לפני 10); כל עמוד ב-PDF נעשה עמוד.</span>
          <input type="file" multiple accept="image/*,application/pdf" className="sr-only"
                 onChange={(e) => { setFiles([...(e.target.files ?? [])]); e.target.value = ""; }} />
        </label>
        {error && <p className="m-0 text-danger" role="alert">{error}</p>}
        <button className="btn btn-primary btn-big justify-self-start" type="submit">התחל לתעתק</button>
      </form>
    );
  }

  return (
    <div className="grid max-w-[720px] gap-5" aria-live="polite">
      {phase === "preparing" && <p className="m-0">מכין את הקבצים… {prep}</p>}
      {(phase === "working" || phase === "done") && (
        <>
          <div className="grid gap-2">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <b className="text-[19px]">{phase === "done" ? "התעתוק מוכן" : "קורא את העמודים…"}</b>
              <span className="num eyebrow">הועלו {uploaded} מתוך {pages.length} · נקראו {ready} מתוך {pages.length}{failed ? ` · נכשלו ${failed}` : ""}</span>
            </div>
            <div className="bar" role="progressbar" aria-valuemin={0} aria-valuemax={pages.length} aria-valuenow={ready}>
              <div className="transition-[width]" style={{ width: `${pages.length ? (100 * ready) / pages.length : 0}%` }} />
            </div>
            <div className="flex flex-wrap gap-1" aria-hidden="true">
              {pages.map((p, i) => (
                <span key={i} title={`עמוד ${i + 1}`}
                      className={`h-3 w-3 ${p === "ready" ? "bg-accent" : p === "failed" ? "bg-danger" : p === "reading" ? "bg-accent-tint outline outline-1 outline-accent" : "bg-line"}`} />
              ))}
            </div>
          </div>
          {phase === "working" && <p className="eyebrow m-0">אפשר לעבור לחלון אחר; העמודים נקראים בשרת. אל תסגור את הדף עד שההעלאה נגמרת.</p>}
        </>
      )}
      {phase === "done" && slug && (
        <div className="grid gap-4 border border-line bg-surface p-5">
          <p className="m-0">
            {ready} עמודים נקראו{took ? <span className="num"> תוך {Math.max(1, Math.round(took / 60))} דקות</span> : ""}.
            זה תעתוק המכונה, לפני הגהה: כדאי לעבור עליו לפני שמוסרים אותו.
          </p>
          <div className="flex flex-wrap gap-2">
            <a className="btn btn-primary" href={exportUrl(slug, "docx")}><Download {...ICON} /> הורד Word</a>
            <a className="btn" href={exportUrl(slug, "txt")} target="_blank" rel="noreferrer"><FileText {...ICON} /> הורד טקסט</a>
            <Link className="btn" href={`/m/${slug}/p/1`}><PenLine {...ICON} /> פתח להגהה</Link>
            <Link className="link self-center" href={`/m/${slug}`}>לעמוד כתב היד</Link>
          </div>
          {failed > 0 && <p className="m-0 text-danger">{failed} עמודים לא נקראו. בעמוד כתב היד אפשר ללחוץ "זהה עמודים שלא זוהו".</p>}
        </div>
      )}
    </div>
  );
}
