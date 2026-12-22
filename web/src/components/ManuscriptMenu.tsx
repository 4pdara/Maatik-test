"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowDownUp, Download, EllipsisVertical, FilePen, FileUp, RotateCcw, Tag, Trash2 } from "lucide-react";
import type { Manuscript } from "@/lib/types";
import { exportUrl } from "@/lib/api";
import { Modal } from "./Modal";
import { Sheet } from "./MobileMenu";
import { useNarrow } from "./StripView";
import { RenameForm, ScriptForm } from "./ManuscriptSettings";
import { DeletedPages } from "./PageDelete";
import { ManuscriptDelete } from "./ManuscriptDelete";
import { TranscriptionImport } from "./TranscriptionImport";
import { PageOrder } from "./PageOrder";
import { ExportDialog } from "./ExportDialog";

const ICON = { size: 20, strokeWidth: 1.5, "aria-hidden": true } as const;
type Panel = "rename" | "script" | "deleted" | "delete" | "import" | "order" | "export" | null;

/** The ⋮ on a manuscript in the list: rename, script type and permission, deleted pages,
 *  export, upload a transcription, delete. On a computer a small menu under the button; on a
 *  phone a sheet. Each item opens its own window. */
export function ManuscriptMenu({ slug, name, pages, canSetPermission }: { slug: string; name: string; pages: number; canSetPermission: boolean }) {
  const phone = useNarrow();
  const [open, setOpen] = useState(false);
  const [panel, setPanel] = useState<Panel>(null);
  const [ms, setMs] = useState<Manuscript | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const pop = useRef<HTMLDivElement>(null);
  const [at, setAt] = useState<{ top: number; end: number } | null>(null);

  // What the windows need (script type, permission, deleted pages), read afresh each time the
  // menu opens: a copy kept from an earlier opening would show settings from before a save.
  useEffect(() => {
    if (!open) return;
    let live = true;
    setLoadError(null);
    fetch(`/api/engine/v1/manuscripts/${slug}`, { cache: "no-store" }).then(async (r) => {
      if (!r.ok) throw new Error(`שגיאה ${r.status}`);
      const data = (await r.json()) as Manuscript;
      if (live) setMs(data);
    }).catch((e) => { if (live) setLoadError((e as Error).message); });
    return () => { live = false; };
  }, [open, slug]);

  // Placed over the page next to the button, and always inside the window: aligned with the
  // button's right edge, moved in if it would leave the screen; below it, or above if no room.
  useLayoutEffect(() => {
    if (!open || phone) { setAt(null); return; }
    const b = button.current?.getBoundingClientRect(), m = pop.current;
    if (!b || !m) return;
    const w = m.offsetWidth, h = m.offsetHeight;
    const left = Math.min(Math.max(8, b.right - w), innerWidth - w - 8);
    const top = b.bottom + 4 + h <= innerHeight - 8 ? b.bottom + 4 : Math.max(8, b.top - 4 - h);
    setAt({ top, end: left });
  }, [open, phone, ms]);
  useEffect(() => {
    if (!open || phone) return;
    const away = (e: MouseEvent) => { const t = e.target as Node; if (!pop.current?.contains(t) && !button.current?.contains(t)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); button.current?.focus(); } };
    const moved = (e: Event) => { if (!pop.current?.contains(e.target as Node)) setOpen(false); };
    addEventListener("mousedown", away); addEventListener("keydown", esc); addEventListener("scroll", moved, true); addEventListener("resize", moved);
    return () => { removeEventListener("mousedown", away); removeEventListener("keydown", esc); removeEventListener("scroll", moved, true); removeEventListener("resize", moved); };
  }, [open, phone]);

  const choose = (p: Panel) => { setOpen(false); setPanel(p); };
  const deleted = ms?.deleted_pages ?? [];
  const items = (
    <>
      <button role="menuitem" className="msmenu-item" onClick={() => choose("rename")}><FilePen {...ICON} /> שנה שם</button>
      <button role="menuitem" className="msmenu-item" onClick={() => choose("script")}><Tag {...ICON} /> סוג כתב והרשאת אימון</button>
      <button role="menuitem" className="msmenu-item" onClick={() => choose("deleted")}><RotateCcw {...ICON} /> עמודים שנמחקו <small className="ms-auto text-[13px] text-muted num">{ms ? (deleted.length || "אין") : ""}</small></button>
      <hr className="my-1 border-line" />
      <a role="menuitem" className="msmenu-item" href={exportUrl(slug, "docx")} onClick={() => setOpen(false)}><Download {...ICON} /> ייצוא ל-Word</a>
      <a role="menuitem" className="msmenu-item" href={exportUrl(slug, "txt")} target="_blank" rel="noreferrer" onClick={() => setOpen(false)}><Download {...ICON} /> ייצוא לטקסט</a>
      <button role="menuitem" className="msmenu-item" onClick={() => choose("export")}><Download {...ICON} /> אפשרויות ייצוא (לפי עמודים / קריאת המודל)</button>
      <button role="menuitem" className="msmenu-item" onClick={() => choose("import")}><FileUp {...ICON} /> העלה תעתוק</button>
      {ms?.has_transcription && <button role="menuitem" className="msmenu-item" onClick={() => choose("order")}><ArrowDownUp {...ICON} /> סדר את העמודים לפי התעתוק</button>}
      <hr className="my-1 border-line" /><button role="menuitem" className="msmenu-item text-danger" onClick={() => choose("delete")}><Trash2 {...ICON} /> מחק את כתב היד</button>
    </>
  );

  return (
    <>
      <button ref={button} type="button" className="mscard-kebab" aria-label={`פעולות על ${name}`} aria-haspopup="menu" aria-expanded={open}
              onClick={(e) => { e.preventDefault(); e.stopPropagation(); setOpen((o) => !o); }}>
        <EllipsisVertical size={20} strokeWidth={1.5} aria-hidden="true" />
      </button>
      {open && phone && <Sheet title={name} onClose={() => setOpen(false)}><div className="grid" role="menu">{items}</div></Sheet>}
      {open && !phone && createPortal(
        // In this right-to-left page the inline end is the left side: `end` is the distance from it.
        <div ref={pop} role="menu" className="fixed z-50 grid min-w-[280px] border border-line bg-surface p-1.5 shadow-[var(--pop-shadow)]"
             style={{ top: at?.top ?? -9999, insetInlineEnd: at?.end ?? 0, visibility: at ? "visible" : "hidden" }}>{items}</div>, document.body)}

      {panel === "rename" && <Modal title="שינוי שם" onClose={() => setPanel(null)}><RenameForm slug={slug} name={name} onDone={() => setPanel(null)} /></Modal>}
      {panel === "script" && (
        <Modal title="סוג כתב והרשאת אימון" onClose={() => setPanel(null)}>
          {ms ? <ScriptForm slug={slug} scriptType={ms.script_type ?? null} permission={ms.training_permission ?? "none"} isAdmin={canSetPermission} writer={ms.writer ?? null} rules={ms.review_rules ?? "v1"}
                            onSaved={(saved) => setMs((m) => (m ? { ...m, ...saved } : m))} />
              : <p className="m-0 text-muted">{loadError ? `לא הצלחתי לקרוא את ההגדרות: ${loadError}` : "טוען…"}</p>}
        </Modal>
      )}
      {panel === "deleted" && (
        <Modal title="עמודים שנמחקו" onClose={() => setPanel(null)}>
          {ms ? <DeletedPages slug={slug} pages={deleted} inline onDone={(n) => setMs((m) => (m ? { ...m, deleted_pages: (m.deleted_pages ?? []).filter((d) => d.page !== n) } : m))} />
              : <p className="m-0 text-muted">{loadError ? `לא הצלחתי לקרוא: ${loadError}` : "טוען…"}</p>}
        </Modal>
      )}
      {panel === "delete" && <Modal title="מחיקת כתב היד" onClose={() => setPanel(null)}><ManuscriptDelete slug={slug} name={name} pages={pages} inline /></Modal>}
      {panel === "order" && <Modal title="סידור העמודים לפי התעתוק" wide onClose={() => setPanel(null)}><PageOrder slug={slug} /></Modal>}
      {panel === "import" && <TranscriptionImport slug={slug} startOpen onClose={() => setPanel(null)} />}
      {panel === "export" && <ExportDialog slug={slug} name={name} totalPages={pages} onClose={() => setPanel(null)} />}
    </>
  );
}
