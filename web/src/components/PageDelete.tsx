"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { RotateCcw } from "lucide-react";
import type { DeletedPage } from "@/lib/types";

const ICON = { size: 18, strokeWidth: 1.5 } as const;

async function call(url: string, method: string): Promise<string | null> {
  const r = await fetch(url, { method });
  if (r.ok) return null;
  const data = await r.json().catch(() => ({}));
  return typeof data.detail === "string" ? data.detail : `שגיאה ${r.status}`;
}

/** The pages that were deleted, each with "restore". */
export function DeletedPages({ slug, pages, inline = false, onDone }: { slug: string; pages: DeletedPage[]; inline?: boolean; onDone?: (restored: number) => void }) {
  const router = useRouter();
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (pages.length === 0) return inline ? <p className="m-0 text-muted">אין עמודים שנמחקו בכתב היד הזה.</p> : null;

  async function restore(n: number) {
    setBusy(n); setError(null);
    const err = await call(`/api/engine/v1/manuscripts/${slug}/pages/${n}/restore`, "POST");
    setBusy(null);
    if (err) { setError(err); return; }
    onDone?.(n);
    router.refresh();
  }

  const list = (
    <>
      <ul className={`m-0 grid list-none gap-2 p-0 ${inline ? "" : "mt-3"}`}>
        {[...pages].sort((a, b) => a.page - b.page).map((d) => (
          <li key={`${d.page}-${d.deleted_at}`} className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="font-text text-[19px] font-medium">עמוד <span className="num">{d.page}</span></span>
            {d.label && <bdi className="eyebrow">{d.label}</bdi>}
            <span className="eyebrow num">
              נמחק {new Date(d.deleted_at).toLocaleString("he-IL", { timeZone: "Asia/Jerusalem", dateStyle: "short", timeStyle: "short" })}
              {d.approved > 0 ? ` · ${d.approved} שורות מאושרות` : ""}
            </span>
            <button className="btn btn-quiet" onClick={() => restore(d.page)} disabled={busy !== null}>
              <RotateCcw {...ICON} /> {busy === d.page ? "מחזיר…" : "החזר את העמוד"}
            </button>
          </li>
        ))}
      </ul>
      {error && <p className="m-0 mt-2 text-danger" role="alert">{error}</p>}
    </>
  );
  if (inline) return list;
  return (
    <details className="mt-10 border-t border-line pt-4">
      <summary className="cursor-pointer">
        <span className="font-medium">עמודים שנמחקו</span> <span className="eyebrow num">· {pages.length}</span>
      </summary>
      {list}
    </details>
  );
}
