"use client";

import { useEffect, useMemo, useState } from "react";
import { Check, RotateCcw, ScanSearch } from "lucide-react";
import { EngineError, decideReview, getPage, getReview, startReview, waitForJob, type Review, type ReviewItem } from "@/lib/api";
import type { Line } from "@/lib/types";
import { Modal } from "./Modal";
import { LineCrop, WordCrop, useNarrow, type Scan } from "./StripView";
import { findWords, GATE_LABEL, plainOf, spanBox, ToText } from "./doubt";

const ICON = { size: 18, strokeWidth: 1.5 } as const;
type Box = [number, number, number, number];

/** Why a code gate held a correction back as a doubt (engine/maatik_engine/fix_gates.py). */
const GATE = GATE_LABEL;
/** Comes ticked: a clear one (only a space or quote marks moved) that no gate held, or a doubt
 *  of the image-fit check (the owner's pick, 20.12.2026). Never on an approved line. */
const ticked = (i: ReviewItem) => i.status === "suggested" && !i.approved_line && (i.preticked || (i.mechanical && !i.doubt));

/** The AI review of a page (engine/maatik_engine/review.py), as a comparison table made before
 *  anything goes in (the owner, 15.12.2026): for each place the AI reads otherwise, the word in
 *  the scan, what our model read (before), what the AI reads (after), the kind of mistake, and
 *  the whole line of the scan under it with the word underlined. Nothing goes into the page by
 *  itself: the clear ones (only a space or quote marks moved, the same letters) come ticked, the
 *  rest are ticked by hand, and "אשר את המסומנים" puts them in. Every correction can be taken back.
 *  The offered corrections are marked in the lines themselves too (doubt.tsx, level "ai"). */
export function ReviewDialog({ slug, pageNo, lines, img, onClose, beforeRun, afterChange, onPickLine, onReview }: {
  slug: string; pageNo: number; lines: Line[]; onClose: () => void;
  /** The page's scan, loaded (null while it loads). */
  img: Scan | null;
  /** Save the editor's work before the engine changes the page. True when all is saved. */
  beforeRun: () => Promise<boolean>;
  /** Load the page again after the engine changed it. */
  afterChange: () => Promise<void>;
  onPickLine: (n: number) => void;
  /** The review as it is now (after a check, or a choice), for the marks in the lines. */
  onReview?: (r: Review) => void;
}) {
  const [review, setReview] = useState<Review | null>(null);
  const [busy, setBusy] = useState<"load" | "run" | "save" | null>("load");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [all, setAll] = useState(false);
  const phone = useNarrow();
  const clearOnes = (r: Review) => new Set(r.items.filter(ticked).map((i) => i.id));
  const show = (r: Review) => { setReview(r); onReview?.(r); };

  useEffect(() => {
    getReview(slug, pageNo).then((r) => { show(r); setPicked(clearOnes(r)); }).catch(() => setReview(null)).finally(() => setBusy(null));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slug, pageNo]);

  async function run() {
    setBusy("run"); setMsg(null);
    try {
      if (!(await beforeRun())) { setMsg({ ok: false, text: "לא הצלחתי לשמור קודם את השינויים בעמוד. נסה שוב." }); return; }
      const { job_id } = await startReview(slug, pageNo);
      const r = await waitForJob<{ review?: Review; error?: string; usd?: number; month_usd?: number; cap_usd?: number }>(job_id, 8 * 60_000);
      if (r.error || !r.review) { setMsg({ ok: false, text: r.error ?? "הבדיקה לא החזירה תשובה." }); return; }
      show(r.review);
      const clear = clearOnes(r.review);
      setPicked(clear);
      // The AI's offers went into the lines on the engine (23.12.2026: "להכניס מיד עם ביטול"): the
      // editor loads the page again, or it would go on showing (and saving over) the text before.
      const auto = r.review.items.filter((i) => i.status === "auto").length;
      if (auto) await afterChange();
      const n = r.review.items.filter((i) => i.status === "suggested").length;
      setMsg({ ok: true, text: `הבדיקה הסתיימה. עלתה ${((r.usd ?? 0) * 100).toFixed(1)} סנט; החודש ${(r.month_usd ?? 0).toFixed(2)}$ מתוך ${(r.cap_usd ?? 50).toFixed(0)}$.`
        + (auto ? ` ${auto} תיקונים של ה-AI נכנסו לשורות, ואפשר לבטל כל אחד בהקשה על המילה.` : "")
        + (n ? ` ${n} ספקות מחכים להחלטה${clear.size ? `, ${clear.size} מהם כבר מסומנים` : ""}.` : "") });
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(null);
    }
  }

  async function decide(accept: string[], reject: string[]) {
    if (!review || (!accept.length && !reject.length)) return;
    setBusy("save"); setMsg(null);
    try {
      if (!(await beforeRun())) { setMsg({ ok: false, text: "לא הצלחתי לשמור קודם את השינויים בעמוד. נסה שוב." }); return; }
      const page = await getPage(slug, pageNo);  // the revision the engine has now
      const r = await decideReview(slug, pageNo, page.revision, accept, reject);
      show(r.review);
      setPicked((p) => new Set([...p].filter((id) => r.review.items.some((i) => i.id === id && i.status === "suggested"))));
      await afterChange();
      const parts = [];
      if (r.result.accepted) parts.push(`${r.result.accepted} תיקונים נכנסו לעמוד`);
      if (r.result.undone) parts.push(`${r.result.undone} תיקונים בוטלו`);
      if (r.result.rejected) parts.push(`${r.result.rejected} הצעות נדחו`);
      if (r.result.missing.length) parts.push(`${r.result.missing.length} לא נמצאו עוד בשורה (הטקסט השתנה בינתיים)`);
      setMsg({ ok: !r.result.missing.length, text: parts.join(". ") + (r.result.accepted ? ". השורות עצמן עוד לא אושרו." : ".") });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof EngineError && e.status === 409 ? "העמוד השתנה בינתיים. נסה שוב." : (e as Error).message });
    } finally {
      setBusy(null);
    }
  }

  const items = review?.items ?? [];
  const offered = items.filter((i) => i.status === "suggested");
  const clearOffered = offered.filter(ticked);
  const doubts = offered.filter((i) => i.doubt).length;
  const counts = useMemo(() => ({
    applied: items.filter((i) => i.status === "applied").length,
    auto: items.filter((i) => i.status === "auto").length,
    accepted: items.filter((i) => i.status === "accepted").length,
    suggested: offered.length,
    rejected: items.filter((i) => i.status === "rejected").length,
  }), [items, offered.length]);
  const toggle = (id: string) => setPicked((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const byId = useMemo(() => new Map(lines.map((l) => [l.id, l])), [lines]);
  /** The line of a correction, and where its words are on the scan (the words as the line reads
   *  now: before, while offered; after, once in. Failing that, in the text the model read). */
  const place = (it: ReviewItem): { line: Line | undefined; box: Box | null } => {
    const line = byId.get(it.line_id);
    if (!line) return { line, box: null };
    const words = it.status === "applied" || it.status === "accepted" ? plainOf(it.to) : it.from;
    const span = findWords(line.text, words);
    let box = span ? spanBox(line, span[0], span[1]) : null;
    if (!box && line.engine_text) {
      const was = { ...line, text: line.engine_text };
      const s2 = findWords(was.text, it.from);
      box = s2 ? spanBox(was, s2[0], s2[1]) : null;
    }
    return { line, box: box as Box | null };
  };
  const pick = (n: number) => { onPickLine(n); onClose(); };

  return (
    <Modal title={`בדיקת AI לעמוד ${pageNo}`} full onClose={() => { if (!busy || busy === "load") onClose(); }}>
      <p className="m-0 text-[14px] leading-5 text-muted">
        ה-AI (Gemini Neon, חשיבה נמוכה) בודק כל שורה מול הסריקה, עם הכללים שלך ועם מה שלמד מהשורות שאישרת בכתב היד הזה.
        {" "}<b className="text-ink">התיקונים של ה-AI נכנסים לשורות שלא אושרו מיד, במסגרת כחולה, ואפשר לבטל כל אחד בהקשה על המילה.</b>
        תיקון שבדיקה בקוד עצרה, או שה-AI עצמו לא בטוח בו, נשאר &quot;ספק&quot; עם הסיבה ומחכה להחלטה; בשורה מאושרת לא נכנס כלום לבד.
        לכל תיקון רואים כאן את המילה בסריקה, מה המודל קרא ומה ה-AI קורא שם. ראשי תיבות לא נפתחים, ותיקון לא מאשר את השורה.
        {" "}<a className="link link-inline" href={`/m/${slug}/learning`}>מה ה-AI למד על כתב היד הזה</a>
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <button className="btn btn-primary" onClick={run} disabled={!!busy}>
          <ScanSearch {...ICON} /> {busy === "run" ? "ה-AI בודק את העמוד… (עד כמה דקות)" : review ? "בדוק שוב" : "בדוק את העמוד"}
        </button>
        {review && (
          <span className="num text-[14px] text-muted">
            בדיקה מ-{new Date(review.at).toLocaleString("he-IL", { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Jerusalem" })}
            {" · "}{(review.usd * 100).toFixed(1)} סנט
          </span>
        )}
      </div>
      {msg && <p className={`alert ${msg.ok ? "alert-ok" : "alert-danger"}`} role="status">{msg.text}</p>}
      {busy === "load" && <p className="m-0 text-muted">טוען…</p>}
      {review && !items.length && <p className="m-0">ה-AI לא מצא בעמוד הזה מקומות שלא מתאימים לסריקה.</p>}
      {review && review.errors.length > 0 && (
        <p className="m-0 text-[14px] text-danger">{review.errors.length} מתוך {review.bands} קטעים לא נבדקו ({review.errors[0]}). אפשר לבדוק שוב.</p>
      )}

      {items.length > 0 && (
        <>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-[14px]">
            {counts.suggested > 0 && <span><b className="num">{counts.suggested}</b> מחכים לאישור{doubts > 0 && <>, <span className="num">{doubts}</span> מהם ספקות</>}</span>}
            {counts.accepted > 0 && <span><span className="rv-ok px-1.5">{counts.accepted}</span> אושרו ונכנסו</span>}
            {counts.applied > 0 && <span><span className="rv-ok px-1.5">{counts.applied}</span> נכנסו לבד (בדיקה ישנה)</span>}
            {counts.auto > 0 && <span><span className="rv-ok px-1.5">{counts.auto}</span> הצעות של ה-AI נכנסו לבד, אפשר לבטל כל אחת</span>}
            {counts.rejected > 0 && <span className="text-muted"><span className="num">{counts.rejected}</span> נדחו</span>}
          </div>
          {phone ? (
            <ul className="m-0 grid list-none gap-2 p-0">
              {items.map((it) => <Card key={it.id} it={it} img={img} {...place(it)} picked={picked.has(it.id)} onToggle={() => toggle(it.id)}
                                       busy={!!busy} onDecide={decide} onPickLine={pick} />)}
            </ul>
          ) : (
          <div className="min-h-[280px] flex-1 overflow-auto border border-line">
            <table className="rv-table w-full border-collapse text-[15px]">
              <thead className="relative z-[1]">
                <tr className="text-[13px] text-muted">
                  <th className="w-8"><span className="sr-only">בחירה</span></th>
                  <th>שורה</th><th>בסריקה</th><th className="whitespace-nowrap">לפני<span className="block font-normal">המודל קרא</span></th><th className="whitespace-nowrap">אחרי<span className="block font-normal">ה-AI קורא</span></th><th>סוג הטעות</th><th>מצב</th>
                </tr>
              </thead>
              {items.map((it) => <Row key={it.id} it={it} img={img} {...place(it)} picked={picked.has(it.id)} onToggle={() => toggle(it.id)}
                                      busy={!!busy} onDecide={decide} onPickLine={pick} />)}
            </table>
          </div>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <button className="btn btn-primary" disabled={!!busy || !picked.size} onClick={() => decide([...picked], [])}>
              <Check {...ICON} /> {busy === "save" ? "שומר…" : `אשר את המסומנים (${picked.size})`}
            </button>
            <button className="btn" disabled={!!busy || !picked.size} onClick={() => decide([], [...picked])}>דחה את המסומנים</button>
            <span className="flex-1" />
            <button className="btn btn-quiet" disabled={!!busy || !offered.length}
                    onClick={() => setPicked(picked.size === offered.length ? new Set() : new Set(offered.map((i) => i.id)))}>
              {picked.size === offered.length && offered.length ? "בטל את הסימון" : `סמן את כל ההצעות (${offered.length})`}
            </button>
            {clearOffered.length > 0 && clearOffered.length < offered.length && (
              <button className="btn btn-quiet" disabled={!!busy} onClick={() => setPicked(new Set(clearOffered.map((i) => i.id)))}>
                סמן רק את הברורים והספקות המסומנים מראש ({clearOffered.length})
              </button>
            )}
          </div>
        </>
      )}

      {review && (
        <details open={all} onToggle={(e) => setAll((e.target as HTMLDetailsElement).open)} className="border-t border-line pt-2">
          <summary className="cursor-pointer text-[15px]">השוואה של כל השורות בעמוד: מה המודל קרא מול הטקסט עכשיו</summary>
          {all && <AllLines lines={lines} items={items} />}
        </details>
      )}
    </Modal>
  );
}

type ItemProps = {
  it: ReviewItem; img: Scan | null; line: Line | undefined; box: Box | null; picked: boolean; onToggle: () => void; busy: boolean;
  onDecide: (accept: string[], reject: string[]) => void; onPickLine: (n: number) => void;
};

function State({ it, busy, onDecide }: Pick<ItemProps, "it" | "busy" | "onDecide">) {
  const done = it.status === "applied" || it.status === "accepted" || it.status === "auto";
  return (
    <>
      {it.status === "applied" && <span className="rv-ok px-1.5 py-0.5 text-[13px]">נכנס לבד</span>}
      {it.status === "auto" && <span className="rv-ok px-1.5 py-0.5 text-[13px]">נכנס לבד</span>}
      {it.status === "accepted" && <span className="rv-ok px-1.5 py-0.5 text-[13px]">אושר</span>}
      {it.status === "suggested" && <span className="text-[13px] text-muted">{it.doubt ? (it.preticked && !it.approved_line ? "ספק מסומן מראש" : "ספק, מחכה להחלטה") : it.mechanical && !it.approved_line ? "ברור, מחכה לאישור" : "מחכה לאישור"}</span>}
      {it.status === "rejected" && <span className="text-[13px]">נדחה</span>}
      {done && <button className="link link-inline ms-2 text-[13px]" disabled={busy} onClick={() => onDecide([], [it.id])}><RotateCcw size={13} strokeWidth={1.5} /> בטל</button>}
      {it.status === "rejected" && <button className="link link-inline ms-2 text-[13px]" disabled={busy} onClick={() => onDecide([it.id], [])}>החזר</button>}
    </>
  );
}

const Before = ({ it }: { it: ReviewItem }) => <bdi className={it.status === "rejected" ? "" : "line-through decoration-[var(--danger)] decoration-1"}>{it.from}</bdi>;
const After = ({ it }: { it: ReviewItem }) => <bdi className={it.status === "rejected" ? "line-through" : "rv-after"}><ToText to={it.to} /></bdi>;

function Row({ it, img, line, box, picked, onToggle, busy, onDecide, onPickLine }: ItemProps) {
  const done = it.status === "applied" || it.status === "accepted" || it.status === "auto";
  const cls = done ? "rv-ok-row" : it.status === "rejected" ? "text-muted" : "";
  return (
    <tbody className="rv-item">
      <tr className={cls}>
        <td className="text-center" rowSpan={2}>
          {it.status === "suggested" && (
            <input type="checkbox" className="h-[18px] w-[18px] accent-[var(--accent)]" checked={picked} onChange={onToggle}
                   aria-label={`סמן את התיקון בשורה ${it.line_no}: ${it.from} ← ${it.to}`} />
          )}
        </td>
        <td className="num" rowSpan={2}>{it.line_no ? <button className="link link-inline" onClick={() => onPickLine(it.line_no!)}>{it.line_no}</button> : "—"}</td>
        <td className="bg-scan">
          {img && line && box ? <WordCrop img={img} line={line} box={box} height={64} label={`"${it.from}" בסריקה`} /> : <span className="text-[13px] text-muted">—</span>}
        </td>
        <td className="font-text text-[19px] whitespace-nowrap"><Before it={it} /></td>
        <td className="font-text text-[19px] whitespace-nowrap"><After it={it} /></td>
        <td>
          <span className="block">{it.kind_label}</span>
          {it.why && <span className="block text-[13px] text-muted">{it.why}</span>}
          {it.doubt && <span className="chip chip-test mt-1 inline-block whitespace-normal text-[13px]">ספק: {GATE[it.gate ?? ""] ?? it.gate}</span>}
          {it.approved_line && <span className="block text-[13px] text-muted">שורה מאושרת</span>}
        </td>
        <td className="whitespace-nowrap"><State it={it} busy={busy} onDecide={onDecide} /></td>
      </tr>
      <tr className={`${cls} rv-scanrow`}>
        <td colSpan={5} className="bg-scan">
          {img && line ? <LineCrop img={img} line={line} maxHeight={96} marks={false} highlight={box} label={`שורה ${it.line_no} בסריקה`} />
            : <span className="text-[13px] text-muted">{line ? "הסריקה נטענת…" : "השורה כבר לא בעמוד"}</span>}
        </td>
      </tr>
    </tbody>
  );
}

/** One correction as a card (phone): the line of the scan, then the word, before and after. */
function Card({ it, img, line, box, picked, onToggle, busy, onDecide, onPickLine }: ItemProps) {
  const done = it.status === "applied" || it.status === "accepted";
  return (
    <li className={`grid gap-1.5 border border-line px-3 py-2 ${done ? "rv-ok-row bg-[rgba(46,138,79,0.07)]" : it.status === "rejected" ? "text-muted" : "bg-surface"}`}>
      <div className="flex items-center gap-2">
        {it.status === "suggested" && (
          <input type="checkbox" className="h-[22px] w-[22px] accent-[var(--accent)]" checked={picked} onChange={onToggle}
                 aria-label={`סמן את התיקון בשורה ${it.line_no}: ${it.from} ← ${it.to}`} />
        )}
        <span className="text-[14px] text-muted">שורה {it.line_no ? <button className="link link-inline num" onClick={() => onPickLine(it.line_no!)}>{it.line_no}</button> : "—"}</span>
        <span className="flex-1" />
        <State it={it} busy={busy} onDecide={onDecide} />
      </div>
      {img && line && (
        <div className="bg-scan p-1"><LineCrop img={img} line={line} maxHeight={40} minHeight={30} marks={false} highlight={box} label={`שורה ${it.line_no} בסריקה`} /></div>
      )}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-text text-[20px]">
        {img && line && box && <span className="bg-scan p-0.5"><WordCrop img={img} line={line} box={box} height={42} label={`"${it.from}" בסריקה`} /></span>}
        <Before it={it} />
        <span className="font-ui text-muted">←</span>
        <After it={it} />
      </div>
      <div className="text-[14px]">{it.kind_label}{it.why ? <span className="text-muted"> · {it.why}</span> : null}{it.approved_line ? <span className="text-muted"> · שורה מאושרת</span> : null}
        {it.doubt && <span className="chip chip-test ms-1 whitespace-normal text-[13px]">ספק: {GATE[it.gate ?? ""] ?? it.gate}</span>}</div>
    </li>
  );
}

/** Every line of the page: what our model read, and the text now with the AI's corrections in green. */
function AllLines({ lines, items }: { lines: Line[]; items: ReviewItem[] }) {
  const byLine = new Map<string, ReviewItem[]>();
  for (const it of items) byLine.set(it.line_id, [...(byLine.get(it.line_id) ?? []), it]);
  const body = lines.filter((l) => l.region !== "decoration" && (l.text || l.engine_text));
  return (
    <div className="mt-2 max-h-[45dvh] overflow-auto border border-line">
      <table className="rv-table w-full border-collapse text-[15px]">
        <thead><tr className="text-[13px] text-muted"><th>שורה</th><th>המודל קרא</th><th>הטקסט עכשיו</th></tr></thead>
        <tbody>
          {body.map((l) => {
            const its = byLine.get(l.id) ?? [];
            const fixed = its.filter((i) => i.status === "applied" || i.status === "accepted").map((i) => plainOf(i.to));
            return (
              <tr key={l.id} className={l.status === "approved" ? "bg-[var(--approved-bg)]" : ""}>
                <td className="num">{lines.indexOf(l) + 1}</td>
                <td className="font-text text-[17px]"><bdi>{l.engine_text || "—"}</bdi></td>
                <td className="font-text text-[17px]"><bdi><Marked text={l.text} marks={fixed} /></bdi>
                  {its.some((i) => i.status === "suggested") && <span className="block text-[13px] text-muted">{its.filter((i) => i.status === "suggested").length} הצעות בטבלה למעלה</span>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** The text with each of `marks` (words the AI put in) in green. */
function Marked({ text, marks }: { text: string; marks: string[] }) {
  if (!marks.length) return <>{text}</>;
  const parts: React.ReactNode[] = [];
  let rest = text, k = 0;
  while (rest) {
    let at = -1, which = "";
    for (const m of marks) { const i = rest.indexOf(m); if (i >= 0 && (at < 0 || i < at)) { at = i; which = m; } }
    if (at < 0) { parts.push(rest); break; }
    if (at > 0) parts.push(rest.slice(0, at));
    parts.push(<span key={k++} className="rv-ok">{which}</span>);
    rest = rest.slice(at + which.length);
  }
  return <>{parts}</>;
}
