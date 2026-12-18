"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

interface Estimate { pages: number; usd: number | null; usd_billed: number | null; based_on_pages: number; basis: string | null }

const money = (usd: number) => (usd < 0.01 ? "פחות מסנט" : usd < 1 ? `${Math.round(usd * 100)} סנט` : `${usd.toFixed(2)}$`);

/** "Mark doubtful words" on the whole manuscript (admin only since 15.12.2026): the engine scores
 *  every word it read on every page (two pages to a worker, the workers in parallel:
 *  modal_app.doubt_all). First the cost, worked out from the runs logged so far, then the run on
 *  the admin's word. Pages are not marked by themselves when they are read (15.12.2026). */
export function DoubtRun({ slug, pages }: { slug: string; pages: number }) {
  const [state, setState] = useState<{ busy: boolean; msg: string | null; error?: boolean }>({ busy: false, msg: null });
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const router = useRouter();

  async function ask() {
    setState({ busy: true, msg: "מחשב כמה זה יעלה…" });
    try {
      const r = await fetch(`/api/engine/v1/manuscripts/${slug}/doubt/estimate`);
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `שגיאה ${r.status}`);
      setEstimate(data as Estimate);
      setState({ busy: false, msg: null });
    } catch (e) {
      setState({ busy: false, msg: (e as Error).message, error: true });
    }
  }

  async function run() {
    setEstimate(null);
    setState({ busy: true, msg: `מסמן מילים מסופקות ב-${pages} עמודים. זה לוקח בערך ${pages > 2 ? 7 : 4} דקות.` });
    try {
      const r = await fetch(`/api/engine/v1/manuscripts/${slug}/doubt`, { method: "POST" });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `שגיאה ${r.status}`);
      for (let i = 0; i < 240; i++) {
        await new Promise((ok) => setTimeout(ok, 10000));
        const s = await (await fetch(`/api/engine/v1/jobs/${data.job_id}`)).json().catch(() => ({ status: "running" }));
        if (s.status === "done") { setState({ busy: false, msg: "הסימון הסתיים. המילים מסומנות בעורך." }); router.refresh(); return; }
        if (s.status === "failed") throw new Error(s.error ?? "הסימון נכשל");
      }
      throw new Error("זה לוקח יותר מהרגיל. רענן בעוד כמה דקות.");
    } catch (e) {
      setState({ busy: false, msg: (e as Error).message, error: true });
    }
  }

  const costLine = (e: Estimate) =>
    e.usd == null || e.usd_billed == null
      ? `${e.pages} עמודים. אין עדיין הרצות קודמות שאפשר להעריך מהן את העלות.`
      : `${e.pages} עמודים. לפי ${e.based_on_pages} עמודים שסומנו עד היום${e.basis === "this manuscript" ? " בכתב היד הזה" : ""}: בערך ${money(e.usd)} לפי היומן, ועד ${money(e.usd_billed)} לפי החיוב של Modal בדצמבר.`;

  return (
    <span className="inline-flex flex-wrap items-center gap-3">
      {!estimate && (
        <button className="link" onClick={ask} disabled={state.busy}
                title="מסמן בכל העמודים: באדום מילים שכנראה שגויות, ובצהוב מילים שכדאי לבדוק. עמוד חדש לא מסומן לבד: מסמנים כאן, או עמוד אחד בעורך.">
          סמן מילים מסופקות
        </button>
      )}
      {estimate && (
        <span className="inline-flex flex-wrap items-center gap-3" role="group" aria-label="אישור הסימון">
          <span className="eyebrow">{costLine(estimate)}</span>
          <button className="btn btn-primary" onClick={run}>סמן</button>
          <button className="btn btn-quiet" onClick={() => setEstimate(null)}>ביטול</button>
        </span>
      )}
      {state.msg && <span className={state.error ? "text-danger" : "eyebrow"} role="status">{state.msg}</span>}
    </span>
  );
}
