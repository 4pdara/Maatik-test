"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AlertTriangle, ScanSearch } from "lucide-react";
import {
  getReviewBatchStatus, getReviewEstimate, startReviewAll,
  type ReviewBatchStatus, type ReviewEstimate, type ReviewScope,
} from "@/lib/api";
import { Modal } from "./Modal";

const ICON = { size: 18, strokeWidth: 1.5 } as const;
const money = (usd: number) => (usd < 0.01 ? "פחות מסנט" : usd < 1 ? `${Math.round(usd * 100)} סנט` : `${usd.toFixed(2)}$`);

/** "AI review on all pages" button for the manuscript main page (admin only).
 *  Always opens a confirmation dialog first with a real cost estimate from past logged runs and
 *  monthly AI review cap status — never starts running without explicit confirmation. While running,
 *  tracks live progress in the background with a status dot on the button (like TrainButton).
 *  Nothing goes into any page by itself: every suggestion waits for approval inside the editor. */
export function ReviewAllButton({ slug }: { slug: string }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [scope, setScope] = useState<ReviewScope>("unreviewed");
  const [est, setEst] = useState<ReviewEstimate | null>(null);
  const [loadingEst, setLoadingEst] = useState(false);
  const [batch, setBatch] = useState<ReviewBatchStatus | null>(null);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [seenDone, setSeenDone] = useState(true);

  // Check if a batch is already running when the page opens (so a refresh keeps tracking it).
  useEffect(() => {
    let alive = true;
    getReviewBatchStatus(slug).then((r) => {
      if (alive && r.batch) setBatch(r.batch);
    }).catch(() => {});
    return () => { alive = false; };
  }, [slug]);

  // Poll live progress while a batch is running.
  const running = batch?.status === "running";
  useEffect(() => {
    if (!running) return;
    let alive = true;
    const t = setInterval(() => {
      getReviewBatchStatus(slug).then((r) => {
        if (!alive || !r.batch) return;
        setBatch(r.batch);
        if (r.batch.status !== "running") {
          setSeenDone(open);
          router.refresh();
        }
      }).catch(() => {});
    }, 5000);
    return () => { alive = false; clearInterval(t); };
  }, [running, slug, open, router]);

  // Load real cost estimate whenever the dialog opens or the scope changes.
  useEffect(() => {
    if (!open) return;
    let alive = true;
    setLoadingEst(true);
    setError(null);
    getReviewEstimate(slug, scope)
      .then((d) => { if (alive) setEst(d); })
      .catch((e) => { if (alive) setError((e as Error).message); })
      .finally(() => { if (alive) setLoadingEst(false); });
    return () => { alive = false; };
  }, [open, scope, slug]);

  function openModal() {
    setOpen(true);
    setSeenDone(true);
    setError(null);
    getReviewBatchStatus(slug).then((r) => { if (r.batch) setBatch(r.batch); }).catch(() => {});
  }

  async function confirmRun() {
    if (!est || est.page_count === 0) return;
    setStarting(true);
    setError(null);
    try {
      const r = await startReviewAll(slug, scope);
      setBatch({
        status: "running", job_id: r.job_id, total: r.pages.length, done: 0,
        done_pages: [], failed: [], suggestions: 0, usd: 0, current_pages: [],
        stopped_cap: false, error: null,
      });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setStarting(false);
    }
  }

  const radioCls = (on: boolean) =>
    `flex cursor-pointer items-start gap-3 border px-3 py-2.5 text-start transition-colors ${on ? "border-accent bg-accent-tint" : "border-line bg-surface hover:border-line-strong"}`;

  const capHit = est ? est.remaining_usd <= 0 : false;
  const pct = batch && batch.total ? Math.round((100 * (batch.done + batch.failed.length)) / batch.total) : 0;

  return (
    <>
      <button type="button" className="btn relative" onClick={openModal}
              title="בדיקת AI (Neon) על כל העמודים של כתב היד (מציג הערכת עלות ומבקש אישור לפני הפעלה)">
        <ScanSearch {...ICON} /> בדיקת AI לכל העמודים
        {running && <span className="train-dot train-dot-running" aria-label="בדיקת AI רצה ברקע" />}
        {!running && !seenDone && batch?.status === "done" && <span className="train-dot train-dot-done" aria-label="בדיקת AI הסתיימה" />}
        {!running && !seenDone && batch?.status === "failed" && <span className="train-dot train-dot-failed" aria-label="בדיקת AI נכשלה" />}
      </button>

      {open && (
        <Modal title="בדיקת AI לכל העמודים" wide onClose={() => setOpen(false)}>
          <p className="m-0 text-[15px] text-muted">
            ה-AI (Neon) בודק כל עמוד מול הסריקה ושומר את ההצעות בתוך כל עמוד.{" "}
            <b className="text-ink">שום תיקון לא נכנס לשורות לפני שמאשרים אותו בעורך</b> — גם לא תיקונים ברורים, ושום שורה לא מאושרת לבד.
          </p>

          {running && batch ? (
            <div className="grid gap-3 border border-accent bg-accent-tint p-4" role="status">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="font-semibold">בודק עמודים ברקע…</span>
                <span className="num text-[14px]">
                  {batch.done} מתוך {batch.total} עמודים
                  {batch.usd > 0 ? ` · ${money(batch.usd)} עד כה` : ""}
                </span>
              </div>
              <span className="bar" aria-hidden="true"><span style={{ width: `${pct}%` }} /></span>
              <p className="m-0 text-[14px] text-muted">
                {batch.current_pages.length > 0 && <>עמודים בבדיקה כרגע: <span className="num">{batch.current_pages.join(", ")}</span>. </>}
                {batch.suggestions > 0 && <>נמצאו עד כה <span className="num">{batch.suggestions}</span> הצעות תיקון. </>}
                {batch.failed.length > 0 && <span className="text-danger"><span className="num">{batch.failed.length}</span> עמודים נכשלו. </span>}
                אפשר לסגור את החלון ולהמשיך לעבוד — הנקודה הצהובה על הכפתור תישאר עד לסיום.
              </p>
            </div>
          ) : (
            <>
              {batch && (batch.status === "done" || batch.status === "failed") && (
                <div className={`alert ${batch.status === "failed" || batch.stopped_cap ? "alert-danger" : "alert-ok"}`} role="status">
                  {batch.status === "done" ? (
                    <>
                      <b>הבדיקה האחרונה הסתיימה:</b> נבדקו <span className="num">{batch.done}</span> מתוך <span className="num">{batch.total}</span> עמודים,
                      נמצאו <span className="num">{batch.suggestions}</span> הצעות תיקון (מחכות לאישור בתוך כל עמוד), עלות <span className="num">{money(batch.usd)}</span>.
                      {batch.stopped_cap && " הריצה נעצרה אוטומטית כי הגעת לתקרה החודשית של בדיקות ה-AI."}
                      {batch.failed.length > 0 && ` (${batch.failed.length} עמודים נכשלו: ${batch.failed.map((f) => f.page).join(", ")})`}
                    </>
                  ) : (
                    <>הבדיקה האחרונה נכשלה: {batch.error ?? "שגיאה לא ידועה"}</>
                  )}
                </div>
              )}

              <fieldset className="m-0 grid gap-2 border-0 p-0">
                <legend className="mb-1 text-[15px] font-semibold">אילו עמודים לבדוק</legend>
                <label className={radioCls(scope === "unreviewed")}>
                  <input type="radio" name="rv-scope" className="mt-1 h-4 w-4 accent-[var(--accent)]"
                         checked={scope === "unreviewed"} onChange={() => setScope("unreviewed")} />
                  <span className="grid gap-0.5">
                    <span className="font-medium">
                      עמודים שעוד לא הוגהו ועוד לא נבדקו ב-<span dir="ltr">AI</span>
                      {est && <> (<span className="num">{est.counts.unreviewed}</span>)</>}
                    </span>
                    <span className="text-[13.5px] text-muted">מדלג על עמודים שכבר הוגהו עד הסוף ועל עמודים שכבר יש להם בדיקת AI שמורה.</span>
                  </span>
                </label>
                <label className={radioCls(scope === "unapproved")}>
                  <input type="radio" name="rv-scope" className="mt-1 h-4 w-4 accent-[var(--accent)]"
                         checked={scope === "unapproved"} onChange={() => setScope("unapproved")} />
                  <span className="grid gap-0.5">
                    <span className="font-medium">
                      כל העמודים שעוד לא הוגהו עד הסוף
                      {est && <> (<span className="num">{est.counts.unapproved}</span>)</>}
                    </span>
                    <span className="text-[13.5px] text-muted">כולל עמודים שכבר נבדקו בעבר ב-AI (יבדוק אותם מחדש).</span>
                  </span>
                </label>
                <label className={radioCls(scope === "all")}>
                  <input type="radio" name="rv-scope" className="mt-1 h-4 w-4 accent-[var(--accent)]"
                         checked={scope === "all"} onChange={() => setScope("all")} />
                  <span className="grid gap-0.5">
                    <span className="font-medium">
                      כל העמודים המזוהים בכתב היד
                      {est && <> (<span className="num">{est.counts.total}</span>)</>}
                    </span>
                    <span className="text-[13.5px] text-muted">כולל עמודים שכבר אושרו במלואם (שורות מאושרות לא ישתנו בלי אישור).</span>
                  </span>
                </label>
              </fieldset>

              {loadingEst && <p className="m-0 text-muted">מחשב הערכת עלות לפי ההרצות הקודמות…</p>}
              {error && <p className="alert alert-danger" role="alert">{error}</p>}

              {est && !loadingEst && (
                <div className="grid gap-2 border border-line bg-surface p-3.5 text-[14.5px]">
                  <div className="font-semibold">הערכת עלות לפני אישור</div>
                  {est.page_count === 0 ? (
                    <p className="m-0 text-muted">אין עמודים לבדיקה בבחירה הזו.</p>
                  ) : est.usd == null || est.usd_per_page == null ? (
                    <p className="m-0 text-muted">
                      ייבדקו <b className="num text-ink">{est.page_count}</b> עמודים (מודל <span dir="ltr">{est.model}</span>, חשיבה <span dir="ltr">{est.effort}</span>).
                      אין עדיין הרצות בדיקת AI קודמות שאפשר להעריך מהן את העלות.
                    </p>
                  ) : (
                    <p className="m-0">
                      ייבדקו <b className="num">{est.page_count}</b> עמודים (מודל <span dir="ltr">{est.model}</span>, חשיבה <span dir="ltr">{est.effort}</span>).{" "}
                      {est.basis === "experiment"
                        ? <>עוד לא נבדקו עמודים באתר עם המודל הזה. לפי ניסוי הכללים (Neon, ליקוטי הלכות, 5 עמודים):{" "}</>
                        : <>לפי <span className="num">{est.based_on_pages}</span> עמודים שנבדקו עד היום{est.basis === "this manuscript" ? " בכתב היד הזה" : ""}:{" "}</>}
                      בערך <b className="num">{money(est.usd_per_page)}</b> לעמוד, סך הכול בערך <b className="num">{money(est.usd)}</b>
                      {est.minutes != null && est.minutes >= 0.5 ? <> (כ-<span className="num">{Math.max(1, Math.round(est.minutes))}</span> דקות)</> : null}.
                    </p>
                  )}
                  <p className="m-0 text-[13.5px] text-muted">
                    תקציב בדיקות ה-AI החודש: נוצלו <span className="num">{est.month_usd.toFixed(2)}$</span> מתוך <span className="num">{est.cap_usd.toFixed(0)}$</span>{" "}
                    (נותרו <span className="num">{est.remaining_usd.toFixed(2)}$</span>).
                  </p>
                  {capHit && (
                    <p className="alert alert-danger m-0 flex items-center gap-2 text-[14px]">
                      <AlertTriangle {...ICON} /> הגעת לתקרה החודשית של בדיקות ה-AI ({est.cap_usd.toFixed(0)}$). לא ניתן להפעיל בדיקה חדשה עד תחילת החודש הבא.
                    </p>
                  )}
                  {!capHit && (est.over_cap || (est.usd != null && est.usd > 2)) && (
                    <p className="alert alert-info m-0 flex items-start gap-2 text-[14px]">
                      <AlertTriangle {...ICON} className="mt-0.5 flex-none" />
                      <span>
                        {est.over_cap
                          ? `העלות המשוערת (${money(est.usd!)}) גבוהה מיתרת התקרה החודשית (${est.remaining_usd.toFixed(2)}$). הריצה תיעצר אוטומטית ברגע שתגיע לתקרה של ${est.cap_usd.toFixed(0)}$.`
                          : `הריצה צפויה לעלות יותר מ-2$ (${money(est.usd!)}). ודא שהעלות מתאימה לך לפני האישור.`}
                      </span>
                    </p>
                  )}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
                <button type="button" className="btn btn-primary phone:basis-full"
                        disabled={starting || loadingEst || !est || est.page_count === 0 || capHit}
                        onClick={confirmRun}>
                  <ScanSearch {...ICON} />{" "}
                  {starting ? "מתחיל בדיקה…" : est ? `אשר והתחל בדיקת AI (${est.page_count} עמודים)` : "אשר והתחל בדיקת AI"}
                </button>
                <button type="button" className="btn btn-quiet phone:basis-full" onClick={() => setOpen(false)}>ביטול</button>
              </div>
            </>
          )}
        </Modal>
      )}
    </>
  );
}
