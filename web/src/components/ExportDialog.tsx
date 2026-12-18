"use client";

import { useState } from "react";
import { Download, ExternalLink, FileText, FolderArchive } from "lucide-react";
import { exportUrl, type ExportSource } from "@/lib/api";
import { Modal } from "./Modal";

const ICON = { size: 18, strokeWidth: 1.5 } as const;

type Scope = "single" | "picked" | "all" | "custom";
type Split = "merged" | "separate";

/** Export options dialog: whole manuscript or specific pages, one file or each page separately
 *  (ZIP), and current proofread text vs the OCR model's original reading (engine_text). */
export function ExportDialog({ slug, name, pageNo, initialPages, totalPages, onClose }: {
  slug: string;
  name?: string;
  /** When opened from a specific page (Editor or one page row): pre-selects that page. */
  pageNo?: number;
  /** When opened with pages ticked in PageGrid: pre-selects those pages. */
  initialPages?: number[];
  totalPages?: number;
  onClose: () => void;
}) {
  const picked = initialPages && initialPages.length > 0 ? [...initialPages].sort((a, b) => a - b) : null;
  const defaultScope: Scope = picked ? (picked.length === 1 ? "single" : "picked") : pageNo ? "single" : "all";
  const singlePage = pageNo ?? (picked?.length === 1 ? picked[0] : undefined);

  const [scope, setScope] = useState<Scope>(defaultScope);
  const [custom, setCustom] = useState(picked ? picked.join(", ") : singlePage ? String(singlePage) : "");
  const [split, setSplit] = useState<Split>("merged");
  const [source, setSource] = useState<ExportSource>("current");
  const [approvedOnly, setApprovedOnly] = useState(false);

  const customValid = scope !== "custom" || /^\s*\d{1,4}(\s*-\s*\d{1,4})?(\s*,\s*\d{1,4}(\s*-\s*\d{1,4})?)*\s*$/.test(custom);
  const pagesParam = scope === "single" && singlePage ? String(singlePage)
    : scope === "picked" && picked ? picked.join(",")
    : scope === "custom" ? custom.trim()
    : undefined;

  const canSplit = scope !== "single";
  const isSeparate = canSplit && split === "separate";
  const baseOpts = {
    source,
    pages: pagesParam,
    approvedOnly: source === "current" && approvedOnly,
  };

  const docxHref = isSeparate
    ? exportUrl(slug, "zip", { ...baseOpts, perPageKind: "docx" })
    : exportUrl(slug, "docx", baseOpts);
  const txtDownloadHref = isSeparate
    ? exportUrl(slug, "zip", { ...baseOpts, perPageKind: "txt" })
    : exportUrl(slug, "txt", { ...baseOpts, download: true });
  const txtViewHref = exportUrl(slug, "txt", baseOpts);

  const radioCls = (on: boolean) =>
    `flex cursor-pointer items-start gap-3 border px-3 py-2.5 text-start transition-colors ${on ? "border-accent bg-accent-tint" : "border-line bg-surface hover:border-line-strong"}`;

  const title = singlePage && scope === "single" ? `ייצוא עמוד ${singlePage}` : name ? `ייצוא · ${name}` : "ייצוא";

  return (
    <Modal title={title} onClose={onClose}>
      <fieldset className="m-0 grid gap-2 border-0 p-0">
        <legend className="mb-1 text-[15px] font-semibold">אילו עמודים לייצא</legend>
        {singlePage && (
          <label className={radioCls(scope === "single")}>
            <input type="radio" name="export-scope" className="mt-1 h-4 w-4 accent-[var(--accent)]"
                   checked={scope === "single"} onChange={() => setScope("single")} />
            <span className="grid gap-0.5">
              <span className="font-medium">רק עמוד <span className="num">{singlePage}</span></span>
              <span className="text-[13.5px] text-muted">קובץ אחד לעמוד הזה בלבד.</span>
            </span>
          </label>
        )}
        {picked && picked.length > 1 && (
          <label className={radioCls(scope === "picked")}>
            <input type="radio" name="export-scope" className="mt-1 h-4 w-4 accent-[var(--accent)]"
                   checked={scope === "picked"} onChange={() => setScope("picked")} />
            <span className="grid gap-0.5">
              <span className="font-medium"><span className="num">{picked.length}</span> העמודים שנבחרו</span>
              <span className="num text-[13.5px] text-muted">עמודים {picked.join(", ")}</span>
            </span>
          </label>
        )}
        <label className={radioCls(scope === "all")}>
          <input type="radio" name="export-scope" className="mt-1 h-4 w-4 accent-[var(--accent)]"
                 checked={scope === "all"} onChange={() => setScope("all")} />
          <span className="grid gap-0.5">
            <span className="font-medium">כל כתב היד{totalPages ? (totalPages === 1 ? " (עמוד אחד)" : <> (<span className="num">{totalPages}</span> עמודים)</>) : ""}</span>
            <span className="text-[13.5px] text-muted">כל העמודים לפי הסדר.</span>
          </span>
        </label>
        <label className={radioCls(scope === "custom")}>
          <input type="radio" name="export-scope" className="mt-1 h-4 w-4 accent-[var(--accent)]"
                 checked={scope === "custom"} onChange={() => setScope("custom")} />
          <span className="grid flex-1 gap-1.5">
            <span className="font-medium">עמודים מסוימים</span>
            {scope === "custom" && (
              <>
                <input type="text" dir="ltr" className="field text-start text-[16px]" value={custom}
                       onChange={(e) => setCustom(e.target.value)} placeholder="למשל: 1, 3, 5-10"
                       aria-label="מספרי עמודים לייצוא" />
                {!customValid && <span className="text-[13px] text-danger">כתוב מספרי עמודים או טווחים מופרדים בפסיק, למשל: 1, 3, 5-10</span>}
              </>
            )}
          </span>
        </label>
      </fieldset>

      {canSplit && (
        <fieldset className="m-0 grid gap-2 border-0 p-0">
          <legend className="mb-1 text-[15px] font-semibold">חלוקה לקבצים</legend>
          <div className="grid grid-cols-2 gap-2 phone:grid-cols-1">
            <label className={radioCls(split === "merged")}>
              <input type="radio" name="export-split" className="mt-1 h-4 w-4 accent-[var(--accent)]"
                     checked={split === "merged"} onChange={() => setSplit("merged")} />
              <span className="grid gap-0.5">
                <span className="font-medium">קובץ אחד משותף</span>
                <span className="text-[13px] text-muted">כל העמודים ברצף עם כותרת לכל עמוד.</span>
              </span>
            </label>
            <label className={radioCls(split === "separate")}>
              <input type="radio" name="export-split" className="mt-1 h-4 w-4 accent-[var(--accent)]"
                     checked={split === "separate"} onChange={() => setSplit("separate")} />
              <span className="grid gap-0.5">
                <span className="font-medium">כל עמוד בקובץ נפרד (ZIP)</span>
                <span className="text-[13px] text-muted">קובץ משלו לכל עמוד (<span dir="ltr">0001</span>, <span dir="ltr">0002</span>…).</span>
              </span>
            </label>
          </div>
        </fieldset>
      )}

      <fieldset className="m-0 grid gap-2 border-0 p-0">
        <legend className="mb-1 text-[15px] font-semibold">איזה טקסט לייצא</legend>
        <label className={radioCls(source === "current")}>
          <input type="radio" name="export-source" className="mt-1 h-4 w-4 accent-[var(--accent)]"
                 checked={source === "current"} onChange={() => setSource("current")} />
          <span className="grid gap-0.5">
            <span className="font-medium">הטקסט הנוכחי (כולל תיקונים ואישורים)</span>
            <span className="text-[13.5px] text-muted">מה שמופיע עכשיו בעורך, כולל שורות שתיקנת ואישרת.</span>
          </span>
        </label>
        <label className={radioCls(source === "model")}>
          <input type="radio" name="export-source" className="mt-1 h-4 w-4 accent-[var(--accent)]"
                 checked={source === "model"} onChange={() => setSource("model")} />
          <span className="grid gap-0.5">
            <span className="font-medium">קריאת המודל המקורית (לפני הגהה)</span>
            <span className="text-[13.5px] text-muted">מה שהמודל שלך קרא במקור, גם בשורות שכבר תיקנת ואישרת.</span>
          </span>
        </label>
        {source === "current" && (
          <label className="mt-1 inline-flex cursor-pointer items-center gap-2 text-[14.5px]">
            <input type="checkbox" className="h-[18px] w-[18px] accent-[var(--accent)]"
                   checked={approvedOnly} onChange={(e) => setApprovedOnly(e.target.checked)} />
            רק שורות שאושרו
          </label>
        )}
      </fieldset>

      <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
        {customValid ? (
          <>
            <a className="btn btn-primary phone:basis-full" href={docxHref}>
              {isSeparate ? <FolderArchive {...ICON} /> : <Download {...ICON} />}
              {isSeparate ? "הורד קובצי Word (ZIP)" : "הורד Word (.docx)"}
            </a>
            <a className="btn phone:basis-full" href={txtDownloadHref}>
              {isSeparate ? <FolderArchive {...ICON} /> : <FileText {...ICON} />}
              {isSeparate ? "הורד קובצי טקסט (ZIP)" : "הורד טקסט (.txt)"}
            </a>
            {!isSeparate && (
              <a className="btn btn-quiet text-[14px]" href={txtViewHref} target="_blank" rel="noreferrer">
                <ExternalLink size={16} strokeWidth={1.5} /> פתח טקסט בדפדפן
              </a>
            )}
          </>
        ) : (
          <button type="button" className="btn btn-primary" disabled>
            <Download {...ICON} /> הורד
          </button>
        )}
      </div>
    </Modal>
  );
}
