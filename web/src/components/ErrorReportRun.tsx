"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

/** Makes a new report: the active model reads the approved test lines again (about a minute). */
export function ErrorReportRun({ slug, hasReport }: { slug: string; hasReport: boolean }) {
  const [state, setState] = useState<{ busy: boolean; msg: string | null }>({ busy: false, msg: null });
  const router = useRouter();

  async function run() {
    setState({ busy: true, msg: "המודל קורא את עמודי הבדיקה. זה לוקח בערך דקה." });
    try {
      const r = await fetch(`/api/engine/v1/manuscripts/${slug}/error-report`, { method: "POST" });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `שגיאה ${r.status}`);
      for (let i = 0; i < 80; i++) {
        await new Promise((ok) => setTimeout(ok, 8000));
        const s = await (await fetch(`/api/engine/v1/jobs/${data.job_id}`)).json().catch(() => ({ status: "running" }));
        if (s.status === "done") { setState({ busy: false, msg: null }); router.refresh(); return; }
        if (s.status === "failed") throw new Error(s.error ?? "הדוח נכשל");
      }
      throw new Error("זה לוקח יותר מהרגיל. רענן את העמוד בעוד כמה דקות.");
    } catch (e) {
      setState({ busy: false, msg: (e as Error).message });
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-3">
      <button className={`btn ${hasReport ? "" : "btn-primary"}`} onClick={run} disabled={state.busy}>
        {hasReport ? "הפק דוח מחדש" : "הפק דוח"}
      </button>
      {state.msg && <span className={state.busy ? "eyebrow" : "text-danger"} role="status">{state.msg}</span>}
    </div>
  );
}
