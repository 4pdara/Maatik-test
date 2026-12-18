"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Trash2 } from "lucide-react";

const ICON = { size: 18, strokeWidth: 1.5 } as const;

/** Erase the whole manuscript from the server (any signed-in user, editors too). Asks for its name, since it cannot be undone. */
export function ManuscriptDelete({ slug, name, pages, inline = false }: { slug: string; name: string; pages: number; inline?: boolean }) {
  const router = useRouter();
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const match = typed.trim() === name.trim();

  async function remove() {
    setBusy(true); setError(null);
    const r = await fetch(`/api/engine/v1/manuscripts/${slug}/delete`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ confirm: typed }),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      setBusy(false);
      setError(typeof data.detail === "string" ? data.detail : `שגיאה ${r.status}`);
      return;
    }
    router.push(`/?deleted=${encodeURIComponent(name)}`);
    router.refresh();
  }

  const body = (
    <div className={`grid max-w-[620px] gap-3 ${inline ? "" : "mt-3"}`}>
        <p className="m-0">
          נמחקים מהשרת כל <span className="num">{pages}</span> העמודים: הסריקות, התעתוקים, השורות שאושרו והמודל שכויל לכתב היד הזה.
          המקום שהם תופסים מתפנה. <b>אי אפשר לשחזר.</b>
        </p>
        <p className="m-0 eyebrow">
          אם המודל הכללי או מודל סוג הכתב כבר למדו ממנו, הם נשארים כמו שהם. נשמר רק יומן העלויות של ההרצות, בלי שום טקסט.
        </p>
        <label className="grid gap-1">
          <span>כדי לאשר, הקלד את שם כתב היד: <bdi className="font-medium">{name}</bdi></span>
          <input className="border border-line bg-paper px-2 py-2" value={typed} dir="auto" autoComplete="off"
                 onChange={(e) => setTyped(e.target.value)} disabled={busy} />
        </label>
        <div>
          <button className="btn btn-danger border-danger bg-paper phone:w-full" onClick={remove} disabled={!match || busy}>
            <Trash2 {...ICON} /> {busy ? "מוחק…" : "מחק את כתב היד לצמיתות"}
          </button>
        </div>
        {error && <p className="m-0 text-danger" role="alert">{error}</p>}
    </div>
  );
  if (inline) return body;
  return (
    <details className="mt-10 border-t border-line pt-4">
      <summary className="cursor-pointer">
        <span className="font-medium">מחיקת כתב היד</span> <span className="eyebrow">· מוחק אותו מהשרת לצמיתות</span>
      </summary>
      {body}
    </details>
  );
}
