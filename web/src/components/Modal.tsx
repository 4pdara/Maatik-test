"use client";

import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { Sheet } from "./MobileMenu";
import { useNarrow } from "./StripView";

/** A window over the page: in the middle of a computer screen, a sheet from the bottom on a phone.
 *  Escape, the dimmed page or ✕ closes it. */
export function Modal({ title, onClose, children, wide = false, full = false }: {
  title: string; onClose: () => void; children: React.ReactNode; wide?: boolean; full?: boolean;
}) {
  const phone = useNarrow();
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    addEventListener("keydown", esc);
    return () => removeEventListener("keydown", esc);
  }, [onClose]);
  if (phone) return <Sheet title={title} onClose={onClose}><div className="grid gap-3 px-1 pb-1">{children}</div></Sheet>;
  return createPortal(
    <div className={`scrim ${full ? "scrim-full" : ""}`} onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={`dialog ${full ? "dialog-full" : wide ? "max-w-[680px]" : "max-w-[520px]"}`} role="dialog" aria-modal="true" aria-label={title}>
        <header className={`flex flex-none items-center gap-3 border-b border-line px-6 ${full ? "py-3" : "pb-3 pt-5"}`}>
          <h2 className="title m-0 flex-1 text-[24px] leading-8">{title}</h2>
          <button ref={close} className="btn btn-icon btn-quiet" onClick={onClose} aria-label="סגור"><X size={20} strokeWidth={1.5} /></button>
        </header>
        <div className={full ? "flex min-h-0 flex-1 flex-col gap-3 overflow-auto px-6 pb-4 pt-3" : "grid gap-4 px-6 pb-6 pt-5"}>{children}</div>
      </div>
    </div>,
    document.body,
  );
}
