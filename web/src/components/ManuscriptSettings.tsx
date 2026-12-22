"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { PERMISSIONS, SCRIPT_TYPES } from "@/lib/labels";

export { PERMISSIONS, SCRIPT_TYPES };

type Saved = { name?: string; script_type?: string | null; training_permission?: string; writer?: string | null; review_rules?: "v1" | "v2" };

/** Saves and returns what the engine now holds, or the error text. */
async function saveMeta(slug: string, patch: Record<string, unknown>): Promise<{ saved: Saved } | { error: string }> {
  const r = await fetch(`/api/engine/v1/manuscripts/${slug}/meta`, {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch),
  });
  const data = await r.json().catch(() => ({}));
  if (r.ok) return { saved: data as Saved };
  return { error: typeof data.detail === "string" ? data.detail : `שגיאה ${r.status}` };
}

/** The manuscript's display name (from its ⋮ menu). The address, pages and models stay. */
export function RenameForm({ slug, name, onDone }: { slug: string; name: string; onDone: () => void }) {
  const router = useRouter();
  const [draft, setDraft] = useState(name);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const clean = draft.trim().replace(/\s+/g, " ");
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!clean || clean === name) return;
    setBusy(true); setError(null);
    const res = await saveMeta(slug, { name: clean });
    setBusy(false);
    if ("error" in res) { setError(res.error); return; }
    router.refresh();
    onDone();
  }
  return (
    <form className="grid gap-3" onSubmit={submit}>
      <label className="grid gap-1.5">
        <span className="font-medium">השם שמופיע ברשימה, בראש הדף ובייצוא</span>
        <input className="min-h-12 border border-line-strong bg-white px-3 text-[17px]" value={draft} maxLength={200} dir="auto" autoFocus
               onChange={(e) => setDraft(e.target.value)} disabled={busy} />
        <span className="eyebrow">הכתובת של כתב היד, העמודים והמודלים לא משתנים.</span>
      </label>
      {error && <p className="m-0 text-danger" role="alert">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="btn btn-primary phone:flex-1" disabled={!clean || clean === name || busy}>{busy ? "שומר…" : "שמור"}</button>
        <button type="button" className="btn phone:flex-1" onClick={onDone} disabled={busy}>ביטול</button>
      </div>
    </form>
  );
}

/** Script type (which shared model reads it) and whether it may teach the shared models.
 *  Each change is saved at once. */
export function ScriptForm({ slug, scriptType, permission, isAdmin, onSaved, writer = null, rules = "v1" }: {
  slug: string; scriptType: string | null; permission: string; isAdmin: boolean; onSaved?: (saved: Saved) => void;
  /** Test site: the rules of the AI check (v1 the default until the A/B on ליקוטי הלכות). */
  rules?: "v1" | "v2";
  /** Who wrote it (the hand on the pages); teaches the writer finder. */
  writer?: string | null;
}) {
  const [wr, setWr] = useState(writer ?? "");
  const router = useRouter();
  const [st, setSt] = useState(scriptType ?? "");
  const [perm, setPerm] = useState(permission);
  const [rv, setRv] = useState(rules);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  async function save(patch: Record<string, unknown>) {
    const res = await saveMeta(slug, patch);
    if ("error" in res) { setMsg({ ok: false, text: res.error }); return false; }
    // What the engine answers it now holds, so a save that did not take is not shown as saved.
    const got = res.saved;
    const took = Object.entries(patch).every(([k, v]) => (got as Record<string, unknown>)[k] === (v === "" ? null : v));
    setMsg(took ? { ok: true, text: "נשמר." } : { ok: false, text: "השמירה לא נקלטה. נסה שוב." });
    if (got.script_type !== undefined) setSt(got.script_type ?? "");
    if (got.training_permission !== undefined) setPerm(got.training_permission);
    if (got.writer !== undefined) setWr(got.writer ?? "");
    if (got.review_rules !== undefined) setRv(got.review_rules);
    onSaved?.(got);
    router.refresh();
    return took;
  }
  return (
    <div className="grid gap-4">
      <label className="grid gap-1.5">
        <span className="font-medium">סוג הכתב</span>
        <select className="min-h-12 border border-line-strong bg-white px-3" value={st}
                onChange={(e) => { void save({ script_type: e.target.value || null }); }}>
          <option value="">לא נקבע</option>
          {Object.entries(SCRIPT_TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <span className="eyebrow">קובע איזה מודל קורא את כתב היד כל עוד אין לו מודל מכויל משלו.</span>
      </label>
      <label className="grid gap-1.5">
        <span className="font-medium">מותר ללמד ממנו את המודל הכללי ואת מודל סוג הכתב?</span>
        <select className="min-h-12 border border-line-strong bg-white px-3 disabled:opacity-60" value={perm} disabled={!isAdmin}
                onChange={(e) => { void save({ training_permission: e.target.value }); }}>
          {Object.entries(PERMISSIONS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <span className="eyebrow">
          {isAdmin ? "רק מנהל קובע. הטקסט עצמו לא מוצג לאף לקוח אחר: רק המודל לומד ממנו." : "רק מנהל יכול לשנות."}
        </span>
      </label>
      <label className="grid gap-1.5">
        <span className="font-medium">מי כתב את כתב היד</span>
        <input className="field text-[17px]" value={wr} maxLength={200} placeholder="למשל: ר' יוסף בירדוגו"
               onChange={(e) => setWr(e.target.value)}
               onBlur={() => { if (wr.trim() !== (writer ?? "")) void save({ writer: wr.trim() }); }} />
        <span className="eyebrow">היד שכתבה את הדפים, לא תמיד המחבר: מעתיק שכתב ספר של אחר הוא הכותב. ממנו המודל לומד לזהות כותבים. ריק: לא ידוע.</span>
      </label>
      <label className="grid gap-1.5">
        <span className="font-medium">הכללים של בדיקת ה-AI</span>
        <select className="min-h-12 border border-line-strong bg-white px-3" value={rv}
                onChange={(e) => { void save({ review_rules: e.target.value }); }}>
          <option value="v1">v1: הכללים הנוכחיים (ברירת מחדל)</option>
          <option value="v2">v2: נוסח חדש, מחיקות וגרש מול גרשיים (בניסוי)</option>
        </select>
        <span className="eyebrow">חל על בדיקות AI הבאות של כתב היד הזה. v1 נשאר ברירת המחדל עד שתוצאת ההשוואה בליקוטי הלכות תראה אחרת.</span>
      </label>
      {msg && <p className={`m-0 ${msg.ok ? "text-muted" : "text-danger"}`} role="status">{msg.text}</p>}
    </div>
  );
}
