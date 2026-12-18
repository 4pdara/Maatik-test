"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { EllipsisVertical, X } from "lucide-react";

/** The phone header's ⋮: a sheet from the bottom with the screen's actions, one per row.
 *  It stays open while an action shows its own window (e.g. "improve the model"); a link
 *  closes it by leaving the page. */
export function MobileMenu({ title, children }: { title: string; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    close.current?.focus({ preventScroll: true });
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    addEventListener("keydown", esc);
    return () => removeEventListener("keydown", esc);
  }, [open]);
  return (
    <>
      <button type="button" className="mhead-btn" aria-label="פעולות" aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(true)}>
        <EllipsisVertical size={22} strokeWidth={1.5} aria-hidden="true" />
      </button>
      {open && <Sheet title={title} onClose={() => setOpen(false)} closeRef={close}>{children}</Sheet>}
    </>
  );
}

/** A sheet from the bottom of the phone screen, over a dimmed page. */
export function Sheet({ title, onClose, children, closeRef }: {
  title: React.ReactNode; onClose: () => void; children: React.ReactNode; closeRef?: React.RefObject<HTMLButtonElement | null>;
}) {
  // Rendered at the end of the page, so no header or bar can cover it.
  return createPortal(
    <>
      <div className="sheet-scrim" aria-hidden="true" onClick={onClose} />
      <div className="sheet" role="dialog" aria-modal="true" aria-label={typeof title === "string" ? title : undefined}>
        <div className="sheet-grab" aria-hidden="true" />
        <div className="sheet-head">
          <b>{title}</b>
          <button ref={closeRef} type="button" className="mhead-btn" onClick={onClose} aria-label="סגור"><X size={22} strokeWidth={1.5} aria-hidden="true" /></button>
        </div>
        <div className="sheet-list" onClick={(e) => { if ((e.target as HTMLElement).closest("a[href], [data-close]")) onClose(); }}>{children}</div>
      </div>
    </>,
    document.body,
  );
}
