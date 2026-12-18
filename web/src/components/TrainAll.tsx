"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Sparkles } from "lucide-react";
import { Modal } from "./Modal";

type Row = {
  slug: string; name: string | null; approved_train_lines: number; last_trained_lines: number;
  new_lines: number; will_train: boolean; why_not: "running" | "few_lines" | "few_new" | null; estimated_usd: number;
};
type Plan = { manuscripts: Row[]; chosen: number; estimated_usd: number; estimated_minutes: number; started: string[] };

const WHY: Record<string, string> = {
  running: "אימון כבר רץ",
  few_lines: "פחות מ-30 שורות מאושרות",
  few_new: "פחות מ-20 שורות חדשות מאז האימון הקודם",
};

async function post(body: object): Promise<Plan> {
  const r = await fetch("/api/engine/v1/calibrate-all", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `שגיאה ${r.status}`);
  return data as Plan;
}

/** "Improve all the models" on the list of manuscripts: each manuscript with enough new approved
 *  lines gets its own "improve the model", all at once. First a list with what it would cost. */
export function TrainAll({ startOpen = false }: {
  /** Opened from the phone's ⋮ menu (a link to /?train=1). */
  startOpen?: boolean } = {}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string[] | null>(null);

  async function show() {
    setOpen(true); setPlan(null); setError(null); setDone(null); setBusy(true);
    try { setPlan(await post({ dry_run: true })); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function start() {
    if (!plan) return;
    setBusy(true); setError(null);
    try {
      const r = await post({ dry_run: false, confirm_over_2: plan.estimated_usd > 2 });
      setDone(r.started);
      router.refresh();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { if (startOpen) void show(); }, [startOpen]);
  const name = (r: Row) => r.name ?? r.slug;
  return (
    <>
      <button type="button" className="btn" onClick={show}><Sparkles size={18} strokeWidth={1.5} aria-hidden="true" /> שפר את כל המודלים</button>
      {open && (
        <Modal title="שפר את כל המודלים" wide onClose={() => setOpen(false)}>
          <div className="grid gap-4">
            <p className="m-0 text-[16px] leading-relaxed">
              לכל כתב יד יש מודל משלו, שלומד מהשורות שאושרו בו (זה מה ש"שפר את המודל" עושה בתוך כתב יד). כאן מפעילים את זה
              בבת אחת לכל כתב יד שיש בו מספיק שורות חדשות. כל מודל חדש נבדק על עמודי הבדיקה של כתב היד, ונכנס לשימוש רק אם הוא
              קורא טוב יותר מהקודם.
            </p>
            {busy && !plan && <p className="m-0 text-muted">בודק כמה שורות חדשות יש בכל כתב יד…</p>}
            {error && <p className="m-0 text-danger" role="alert">{error}</p>}
            {plan && !done && (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-[15px]">
                    <thead>
                      <tr className="border-b border-line text-muted">
                        <th className="py-1.5 text-start font-medium">כתב יד</th>
                        <th className="py-1.5 text-start font-medium">שורות מאושרות</th>
                        <th className="py-1.5 text-start font-medium">חדשות מאז האימון</th>
                        <th className="py-1.5 text-start font-medium">יאומן?</th>
                      </tr>
                    </thead>
                    <tbody>
                      {plan.manuscripts.map((r) => (
                        <tr key={r.slug} className="border-b border-line">
                          <td className="py-1.5"><bdi>{name(r)}</bdi></td>
                          <td className="num py-1.5">{r.approved_train_lines}</td>
                          <td className="num py-1.5">{Math.max(0, r.new_lines)}</td>
                          <td className="py-1.5">{r.will_train ? <span className="font-medium">כן</span> : <span className="text-muted">לא: {WHY[r.why_not ?? ""]}</span>}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {plan.chosen > 0 ? (
                  <p className="m-0">
                    {plan.chosen === 1 ? "יאומן כתב יד אחד" : <>יאומנו <span className="num">{plan.chosen}</span> כתבי יד</>}. עלות משוערת: כ-<span className="num">{plan.estimated_usd}</span>$ מהקרדיט,
                    וכ-<span className="num">{Math.max(1, plan.estimated_minutes)}</span> דקות (כולם רצים במקביל).
                    {plan.estimated_usd > 2 && <strong> זה יותר מ-2$: לחיצה על הכפתור היא האישור.</strong>}
                  </p>
                ) : (
                  <p className="m-0 text-muted">אין כרגע כתב יד עם מספיק שורות חדשות. כדאי לחזור אחרי עוד הגהה.</p>
                )}
                <div className="flex flex-wrap gap-2">
                  <button className="btn btn-primary" disabled={busy || plan.chosen === 0} onClick={start}>
                    {busy ? "מתחיל…" : plan.chosen === 1 ? "התחל אימון לכתב היד" : `התחל אימון ל-${plan.chosen} כתבי יד`}
                  </button>
                  <button className="btn" onClick={() => setOpen(false)}>סגור</button>
                </div>
              </>
            )}
            {done && (
              <>
                <p className="m-0" role="status">
                  {done.length === 1 ? "התחיל אימון לכתב יד אחד" : <>התחיל אימון ל-<span className="num">{done.length}</span> כתבי יד</>}. אפשר לסגור ולהמשיך לעבוד: האימון רץ ברקע. בכל כתב יד
                  רואים את ההתקדמות ואת התוצאה ב"שפר את המודל".
                </p>
                <div><button className="btn" onClick={() => setOpen(false)}>סגור</button></div>
              </>
            )}
          </div>
        </Modal>
      )}
    </>
  );
}
