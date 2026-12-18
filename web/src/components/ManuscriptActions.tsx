"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Download } from "lucide-react";
import { recognizeAll } from "@/lib/api";
import { ExportDialog } from "./ExportDialog";
import { ReviewAllButton } from "./ReviewAllButton";
import { TrainButton } from "./TrainButton";
import { TranscriptionImport } from "./TranscriptionImport";
import { Toast, useToast } from "./Toast";

export function ManuscriptActions({ slug, unrecognized, canAiAll = false }: {
  slug: string; unrecognized: number; canAiAll?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const toast = useToast();
  const router = useRouter();

  async function recognize() {
    setBusy(true);
    try {
      const r = await recognizeAll(slug);
      toast.show(r.pages.length
        ? `מזהה ${r.pages.length} עמודים ברקע. רענן בעוד כמה דקות.`
        : "אין עמודים לזהות: כל העמודים כבר זוהו ויש בהם עבודה.");
      setTimeout(() => router.refresh(), 90000);
    } catch (e) {
      toast.show((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button type="button" className="btn" onClick={() => setExportOpen(true)}
              title="ייצוא ל-Word או לטקסט: כל כתב היד, עמודים נפרדים (ZIP) או קריאת המודל">
        <Download size={18} strokeWidth={1.5} /> ייצוא
      </button>
      <a className="btn" href={`/m/${slug}/capture`}>הוסף עמודים</a>
      <TranscriptionImport slug={slug} />
      <button className="btn" onClick={recognize} disabled={busy}
              title="מזהה עם המודל הפעיל את כל העמודים שאין בהם עדיין עבודה שלך">
        {unrecognized === 1 ? "זהה את העמוד שלא זוהה" : unrecognized ? `זהה ${unrecognized} עמודים שלא זוהו` : "זהה עמודים שלא הוגהו"}
      </button>
      {canAiAll && <ReviewAllButton slug={slug} />}
      <TrainButton slug={slug} onOpenChange={(o) => { if (!o) router.refresh(); }}
                   onFinished={() => router.refresh()} />
      {exportOpen && <ExportDialog slug={slug} onClose={() => setExportOpen(false)} />}
      <Toast state={toast} />
    </>
  );
}
