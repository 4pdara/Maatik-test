"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { getTraining } from "@/lib/api";
import type { Training } from "@/lib/types";
import { TrainingDialog } from "./TrainingDialog";

type Dot = "running" | "done" | "failed" | null;

const KEY = (slug: string, what: "watch" | "seen") => `maatik-train-${what}-${slug}`;
function read(k: string): string | null { try { return localStorage.getItem(k); } catch { return null; } }
function write(k: string, v: string) { try { localStorage.setItem(k, v); } catch { /* no storage */ } }

/** "Improve the model", with the training's state on the button: a yellow dot while a run
 *  goes on in the background (the window can be closed), green when it finished and the
 *  result was not looked at yet, red when it failed. Asks the engine every 20 seconds while
 *  a run goes on. */
export function TrainButton({ slug, onOpenChange, onFinished }: {
  slug: string; onOpenChange?: (open: boolean) => void; onFinished?: (t: Training) => void;
}) {
  const [open, setOpen] = useState(false);
  const [t, setT] = useState<Training | null>(null);
  const wasRunning = useRef(false);
  // The callback may be a new function on every render of the parent: keep it in a ref so
  // asking the engine does not restart each time.
  const finished = useRef(onFinished);
  useEffect(() => { finished.current = onFinished; }, [onFinished]);

  const check = useCallback(async () => {
    try {
      const next = await getTraining(slug);
      const job = next.job;
      if (job?.status === "running") write(KEY(slug, "watch"), job.job_id);
      if (wasRunning.current && job && job.status !== "running") finished.current?.(next);
      wasRunning.current = job?.status === "running";
      setT(next);
    } catch { /* the button still works; the dialog shows the error */ }
  }, [slug]);

  // A moment after the screen, so its own text and scan are asked for first.
  useEffect(() => { const id = setTimeout(check, 1500); return () => clearTimeout(id); }, [check]);
  const running = t?.job?.status === "running";
  useEffect(() => {
    if (!running) return;
    const id = setInterval(check, 20000);
    return () => clearInterval(id);
  }, [running, check]);

  const job = t?.job;
  // A finished run lights up only if this browser saw it running (or started it) and the
  // result was not opened since, so an old run does not light up the button.
  const unseen = !!job && read(KEY(slug, "watch")) === job.job_id && read(KEY(slug, "seen")) !== job.job_id;
  const dot: Dot = running ? "running" : job?.status === "done" && unseen ? "done" : job?.status === "failed" && unseen ? "failed" : null;
  const label = dot === "running" ? "אימון רץ ברקע" : dot === "done" ? "האימון הסתיים: לחץ לתוצאה" : dot === "failed" ? "האימון נכשל: לחץ לפרטים" : undefined;

  // Stable, so the dialog does not reload on every render of this button.
  const onDialogState = useCallback((r: boolean) => {
    if (r) { wasRunning.current = true; void check(); }
  }, [check]);

  function show(on: boolean) {
    setOpen(on);
    onOpenChange?.(on);
    if (on && job && job.status !== "running") write(KEY(slug, "seen"), job.job_id);
    if (!on) void check();
  }

  return (
    <>
      <button className="btn relative" onClick={() => show(true)} title={label}
              aria-label={label ? `שפר את המודל · ${label}` : undefined}>
        שפר את המודל
        {dot && <span aria-hidden="true" className={`train-dot train-dot-${dot}`} />}
      </button>
      {open && (
        <TrainingDialog slug={slug} onClose={() => show(false)}
                        onTrainingChange={onDialogState} />
      )}
    </>
  );
}
