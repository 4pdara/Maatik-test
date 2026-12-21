"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { PERMISSIONS, SCRIPT_TYPES } from "./ManuscriptSettings";
import { BASE_NAME, layerName } from "@/lib/modelName";

interface Score { cer: number | null; wer: number | null; lines: number; chars: number }
interface SharedVersion {
  layer: string; version: string; trained_from: string; created_at: string; started_by: string | null;
  train_manuscripts?: string[]; holdout?: string[]; train_lines?: number; train_pages?: number;
  before?: Score; after: Score | null; promoted: boolean; seconds: number;
}
interface Layer {
  layer: string; label: string; active: string | null; versions: SharedVersion[]; eligible: string[];
  estimate_all: { lines: number; epochs: number; seconds: number; usd: number };
  job: null | { status: string; started_at: string; holdout: string[]; estimate: { usd: number; seconds: number }; error?: string };
}
interface LineCounts { lines: number; right: number; cut: number; merged: number; split: number; missing: number; extra: number }
interface SigCounts { signatures: number; found: number; missing: number; extra: number; swallowed: number }
interface LineFinderVersion {
  version: string; created_at: string | null; started_by: string | null; train_pages: number | null; test_pages: number | null;
  seconds: number | null; promoted: boolean | null;
  before: { all: LineCounts | null; signatures: SigCounts | null } | null;
  after: { all: LineCounts | null; signatures: SigCounts | null } | null;
}
export interface SharedSummary {
  layers: Layer[];
  line_finder?: { active: string | null; since: string | null; reason: string | null; versions: LineFinderVersion[] };
  manuscripts: { slug: string; name: string | null; script_type: string | null; training_permission: string }[];
}

const pct = (v: number | null | undefined) => (v == null ? "—" : `${(v * 100).toFixed(2)}%`);
const hours = (s: number) => (s < 3600 ? `${Math.round(s / 60)} דקות` : `${(s / 3600).toFixed(1)} שעות`);

export function SharedModels({ data }: { data: SharedSummary }) {
  const names = Object.fromEntries(data.manuscripts.map((m) => [m.slug, m.name ?? m.slug]));
  const permitted = data.manuscripts.filter((m) => m.training_permission !== "none");
  return (
    <div className="grid gap-8">
      <section className="grid gap-2">
        <h2 className="subtitle m-0">כתבי יד שיכולים ללמד את המודלים</h2>
        {permitted.length === 0 ? (
          <p className="m-0 text-muted">
            עדיין אף כתב יד. בדף של כל כתב יד, ב"הגדרות כתב היד", קובעים את סוג הכתב ואת הרשאת האימון.
          </p>
        ) : (
          <ul className="m-0 grid gap-1 ps-5">
            {permitted.map((m) => (
              <li key={m.slug}>{m.name ?? m.slug} · {m.script_type ? SCRIPT_TYPES[m.script_type] : "סוג כתב לא נקבע"} · {PERMISSIONS[m.training_permission]}</li>
            ))}
          </ul>
        )}
      </section>
      {data.layers.map((l) => <LayerCard key={l.layer} layer={l} names={names} />)}
      {data.line_finder && <LineFinderCard lf={data.line_finder} />}
    </div>
  );
}

function LayerCard({ layer, names }: { layer: Layer; names: Record<string, string> }) {
  const router = useRouter();
  const [holdout, setHoldout] = useState<string[]>([]);
  const [epochs, setEpochs] = useState(6);
  const [approve, setApprove] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const running = layer.job?.status === "running";
  const canTrain = layer.eligible.length >= 2 && holdout.length >= 1 && holdout.length < layer.eligible.length;
  // A rough estimate shown before starting; the engine computes the real one without the holdout.
  const est = layer.estimate_all;
  const usd = Math.round(est.usd * (epochs / est.epochs) * 100) / 100;

  async function start() {
    setBusy(true); setMsg(null);
    const q = new URLSearchParams({ holdout: holdout.join(","), epochs: String(epochs), approved_usd: approve ? String(usd * 1.5 + 0.01) : "0" });
    const r = await fetch(`/api/engine/v1/shared-models/${layer.layer}/train?${q}`, { method: "POST" });
    const data = await r.json().catch(() => ({}));
    setBusy(false);
    if (!r.ok) {
      const d = data.detail;
      setMsg({ ok: false, text: typeof d === "string" ? d : d?.message ?? `שגיאה ${r.status}` });
      return;
    }
    setMsg({ ok: true, text: `האימון התחיל. הערכה: ${hours(data.estimate.seconds)}, בערך ${data.estimate.usd}$.` });
    router.refresh();
  }

  return (
    <section className="grid gap-3 border border-line bg-surface p-5">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <h2 className="subtitle m-0">{layerName(layer.layer)}</h2>
        <span className="eyebrow">{layer.active ? `גרסה פעילה: ${layerName(layer.layer)} ${layer.active}` : `עדיין אין גרסה פעילה. משתמשים ב${BASE_NAME}`}</span>
      </div>

      {layer.versions.length > 0 && (
        <div className="overflow-x-auto">
          <table className="vtable num w-full min-w-[640px] border-collapse text-[16px] phone:min-w-0">
            <thead>
              <tr className="text-[15px] text-muted">
                {["גרסה", "למד מ-", "המבחן (כתב יד בצד)", "שגיאות לפני", "שגיאות אחרי", "מצב"].map((h) => <th key={h} className="border-b border-line p-2 text-start font-medium">{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {layer.versions.map((v) => (
                <tr key={v.version} className={v.version === layer.active ? "bg-accent-tint" : ""}>
                  <td data-k="גרסה" className="border-b border-line p-2">{layerName(layer.layer)} {v.version}</td>
                  <td data-k="למד מ-" className="border-b border-line p-2">{v.train_manuscripts ? `${v.train_manuscripts.length} כתבי יד, ` : ""}{v.train_lines ?? "—"} שורות</td>
                  <td data-k="המבחן (כתב יד בצד)" className="border-b border-line p-2">{v.holdout?.length ? v.holdout.map((h) => names[h] ?? h).join(", ") : "—"}</td>
                  <td data-k="שגיאות לפני" className="border-b border-line p-2">{pct(v.before?.cer)}</td>
                  <td data-k="שגיאות אחרי" className={`border-b border-line p-2 ${v.promoted ? "" : "text-danger"}`}>{pct(v.after?.cer)}</td>
                  <td data-k="מצב" className="border-b border-line p-2">{v.version === layer.active ? <b>פעילה</b> : v.promoted ? "הוחלפה" : "לא שיפרה"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {running && <p className="m-0 border border-line bg-paper p-3" aria-live="polite">
        אימון רץ מאז {new Date(layer.job!.started_at).toLocaleString("he-IL", { timeZone: "Asia/Jerusalem" })}. הערכה: {hours(layer.job!.estimate.seconds)}.
      </p>}
      {layer.job?.status === "failed" && <p className="m-0 text-danger">האימון האחרון נכשל: {layer.job.error}</p>}

      {!running && (
        layer.eligible.length < 2 ? (
          <p className="m-0 text-muted">
            כדי לאמן צריך לפחות שני כתבי יד עם הרשאה{layer.layer !== "general" ? " מהסוג הזה" : ""}: אחד ללמוד ממנו, ואחד בצד
            כדי למדוד. כרגע: {layer.eligible.length}.
          </p>
        ) : (
          <div className="grid gap-3">
            <span>כתבי יד בצד, למדידה (לא ילמד מהם):</span>
            <div className="flex flex-wrap gap-x-5 gap-y-2">
              {layer.eligible.map((s) => (
                <label key={s} className="inline-flex items-center gap-2">
                  <input type="checkbox" className="h-[18px] w-[18px] accent-[var(--accent)]" checked={holdout.includes(s)}
                         onChange={(e) => setHoldout((h) => (e.target.checked ? [...h, s] : h.filter((x) => x !== s)))} />
                  {names[s] ?? s}
                </label>
              ))}
            </div>
            <label className="inline-flex items-center gap-2">
              סבבי אימון
              <input type="number" min={1} max={30} value={epochs} onChange={(e) => setEpochs(Number(e.target.value) || 6)}
                     className="w-20 border border-line bg-paper px-2 py-1" />
            </label>
            <p className="m-0 eyebrow">
              הערכה על כל כתבי היד שיש להם הרשאה: {est.lines} שורות, {hours(est.seconds * (epochs / est.epochs))}, בערך {usd}$.
            </p>
            {usd > 2 && (
              <label className="inline-flex items-center gap-2">
                <input type="checkbox" className="h-[18px] w-[18px] accent-[var(--accent)]" checked={approve} onChange={(e) => setApprove(e.target.checked)} />
                אני מאשר עלות של כ-{usd}$ (יותר מ-2$)
              </label>
            )}
            <button className="btn btn-primary justify-self-start" disabled={!canTrain || busy || (usd > 2 && !approve)} onClick={start}>
              {busy ? "מתחיל…" : "אמן גרסה חדשה"}
            </button>
          </div>
        )
      )}
      {msg && <p className={`m-0 ${msg.ok ? "" : "text-danger"}`} role="status">{msg.text}</p>}
    </section>
  );
}

/** The line finder: the model that finds where each line is on the scan and frames it (and,
 *  from v5, the signatures). Separate from the reading models above, which read the letters. */
function LineFinderCard({ lf }: { lf: NonNullable<SharedSummary["line_finder"]> }) {
  const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString("he-IL") : "—");
  const share = (c: LineCounts | null | undefined) => (c && c.lines ? `${Math.round((100 * c.right) / c.lines)}%` : "—");
  return (
    <section className="grid gap-3 border border-line bg-surface p-5 phone:p-4" aria-labelledby="lf-title">
      <h2 id="lf-title" className="subtitle m-0">מוצא השורות</h2>
      <p className="m-0 max-w-[75ch]">
        המודל שמוצא איפה כל שורה בסריקה ומשרטט סביבה מסגרת. מגרסה 5 הוא מוצא גם חתימות. מודל הקריאה (למעלה) קורא את האותיות בתוך כל שורה.
      </p>
      <p className="m-0">
        בשימוש: <b>{lf.active ?? "ברירת המחדל של Kraken"}</b>{lf.since ? <> · מ-<span className="num">{day(lf.since)}</span></> : null}
        {lf.reason ? <span className="eyebrow block">{lf.reason}</span> : null}
      </p>
      {lf.versions.length > 0 && (
        <div className="overflow-x-auto phone:overflow-visible">
          <table className="vtable num w-full border-collapse text-[16px]">
            <thead>
              <tr className="text-[15px] text-muted">
                {["גרסה", "נוצרה", "עמודי אימון", "עמודי מבחן", "שורות נכונות לפני", "אחרי", "חתימות שנמצאו", "הוחלפה"].map((h) => <th key={h} className="border-b border-line p-2 text-start font-medium">{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {[...lf.versions].reverse().map((v) => (
                <tr key={v.version} className={v.version === lf.active ? "bg-[var(--approved-bg)]" : ""}>
                  <td data-k="גרסה" className="border-b border-line p-2 font-semibold">{v.version}{v.version === lf.active ? " · בשימוש" : ""}</td>
                  <td data-k="נוצרה" className="border-b border-line p-2">{day(v.created_at)}</td>
                  <td data-k="עמודי אימון" className="border-b border-line p-2">{v.train_pages ?? "—"}</td>
                  <td data-k="עמודי מבחן" className="border-b border-line p-2">{v.test_pages ?? "—"}</td>
                  <td data-k="שורות נכונות לפני" className="border-b border-line p-2">{share(v.before?.all)}{v.before?.all ? ` (${v.before.all.right} מ-${v.before.all.lines})` : ""}</td>
                  <td data-k="אחרי" className="border-b border-line p-2">{share(v.after?.all)}{v.after?.all ? ` (${v.after.all.right} מ-${v.after.all.lines})` : ""}</td>
                  <td data-k="חתימות שנמצאו" className="border-b border-line p-2">{v.after?.signatures?.signatures ? `${v.after.signatures.found} מ-${v.after.signatures.signatures}` : "—"}</td>
                  <td data-k="הוחלפה" className="border-b border-line p-2">{v.promoted ? "כן, לבד" : v.version === lf.active ? "ידנית" : "לא"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
