"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowDownUp } from "lucide-react";

interface Plan { order: number[]; map: Record<string, number>; not_found: number[]; dry_run: boolean }

const ask = (slug: string, dryRun: boolean) =>
  fetch(`/api/engine/v1/manuscripts/${slug}/pages/order-from-transcription`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dry_run: dryRun }),
  }).then(async (r) => {
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `שגיאה ${r.status}`);
    return data as Plan;
  });

/** "Put the pages in the order of the transcription": first shows which page gets which number
 *  (nothing changes yet), then renumbers them in the engine. */
export function PageOrder({ slug, onDone }: { slug: string; onDone?: () => void }) {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const router = useRouter();

  useEffect(() => {
    ask(slug, true).then(setPlan).catch((e) => setError((e as Error).message)).finally(() => setBusy(false));
  }, [slug]);

  async function apply() {
    setBusy(true); setError(null);
    try {
      await ask(slug, false);
      setDone(true);
      router.refresh();
      onDone?.();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const moves = plan ? Object.entries(plan.map).map(([from, to]) => [Number(from), to] as const).sort((a, b) => a[1] - b[1]) : [];
  return (
    <div className="grid gap-3">
      {busy && !plan && <p className="eyebrow m-0" role="status">בודק את הסדר לפי התעתוק…</p>}
      {error && <p className="alert alert-danger" role="alert">{error}</p>}
      {done && <p className="m-0 border border-accent bg-accent-tint p-3" role="status">העמודים סודרו לפי התעתוק. גם הייצוא ל-Word יוצא עכשיו בסדר הזה.</p>}
      {plan && !done && (moves.length === 0 ? (
        <p className="m-0">העמודים כבר מסודרים לפי התעתוק. אין מה לשנות.</p>
      ) : (
        <>
          <p className="m-0">
            העמודים יקבלו מספרים חדשים לפי המקום של הטקסט שלהם בתעתוק. כל מה ששייך לעמוד עובר איתו: הסריקה, השורות, מה שאושר והתעתוק.
            עמודי הבדיקה של המודל נשארים אותם עמודים.
          </p>
          <ul className="num m-0 grid max-h-[240px] list-none grid-cols-[repeat(auto-fill,minmax(150px,1fr))] gap-x-4 gap-y-1 overflow-auto border border-line p-3">
            {moves.map(([from, to]) => <li key={from}>עמוד {from} ← יהיה {to}</li>)}
          </ul>
          {plan.not_found.length > 0 && (
            <p className="m-0 text-[15px]">
              את המקום של עמודים <span className="num">{plan.not_found.join(", ")}</span> לא מצאתי בוודאות. הם נשארים אחרי העמוד שלפניהם.
            </p>
          )}
          <p className="eyebrow m-0">אם עמוד פתוח עכשיו בעורך בחלון אחר, רענן אותו אחרי הסידור.</p>
          <div>
            <button className="btn btn-primary" onClick={apply} disabled={busy}>
              <ArrowDownUp size={18} strokeWidth={1.5} /> {busy ? "מסדר…" : `סדר ${moves.length} עמודים`}
            </button>
          </div>
        </>
      ))}
    </div>
  );
}
