"use client";

import { useEffect, useRef, useState } from "react";
import { History, Plus, Sparkles } from "lucide-react";
import {
  askAssistant, assistantUsage, fixTranscription, getConversation, listConversations, undoFixTranscription, waitForJob,
  type AssistantAction, type AssistantReply, type ConversationSummary, type FixResult,
} from "@/lib/api";
import { Modal } from "./Modal";

const QUICK = [
  "מה הבעיה בעמוד הזה?",
  "למה השיבוץ של התעתוק לא נכון כאן?",
  "האם השורות בעמוד מזוהות ומסודרות נכון?",
];

/** page: the page the question was about (a conversation can go over several pages). */
type Turn = { q: string; reply: AssistantReply; page: number };

const WHEN = new Intl.DateTimeFormat("he-IL", { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit" });

/** Actions that change lines at once: the dialog asks first (each also has Ctrl+Z). */
function confirmText(a: AssistantAction): string | null {
  const n = a.lines;
  switch (a.action) {
    case "delete_line": return `${n.length === 1 ? `שורה ${n[0]} תימחק` : `${n.length} שורות יימחקו (${n.join(", ")})`}. Ctrl+Z מחזיר.`;
    case "merge": return `שורה ${n[0] ?? ""} תאוחד עם השורה שאחריה. Ctrl+Z מבטל.`;
    case "merge_windows": return "חלקי השורה שנחתכה יאוחדו לשורה אחת. Ctrl+Z מבטל.";
    case "split_across": return "כל שורה שחוצה את הרווח בין הטורים תפוצל, והעמוד יסודר לפי הטורים. שורה מאושרת שתפוצל תחזור לבדיקה. Ctrl+Z מבטל.";
    case "order_columns": return "השורות יסודרו: הטור הימני ואחריו השמאלי. הטקסטים והאישורים נשארים. Ctrl+Z מבטל.";
    case "recognize_again": return "המנוע יזהה את העמוד מחדש. אם כבר עבדת על העמוד, הוא נשאר כמו שהוא.";
    default: return null;
  }
}

/** The owner's assistant for one page. It looks at the page and the whole transcription file
 *  and explains; every action it suggests has a button that runs the editor's own tool. */
export function AssistantDialog({ slug, pageNo, onClose, onPickLine, onDo, beforeFix, afterFix }: {
  slug: string; pageNo: number; onClose: () => void; onPickLine: (n: number) => void;
  /** Run an action on this page (the dialog closes first). */
  onDo: (a: AssistantAction) => void;
  /** Save the page before a whole-file fix; false: it could not be saved. */
  beforeFix: () => Promise<boolean>;
  /** After a fix or its undo: the new revision of each page changed. */
  afterFix: (revisions: Record<string, number>) => Promise<void>;
}) {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [usage, setUsage] = useState<{ month_usd: number; cap_usd: number } | null>(null);
  const [fixing, setFixing] = useState(false);
  // The conversation the questions go to (null: a new one starts with the next question).
  const [conv, setConv] = useState<string | null>(null);
  const [past, setPast] = useState<ConversationSummary[] | null>(null);
  const [pastOpen, setPastOpen] = useState(false);
  const [pastError, setPastError] = useState<string | null>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    assistantUsage().then(setUsage).catch(() => {});
    listConversations(slug).then((r) => setPast(r.conversations)).catch(() => setPast([]));
    field.current?.focus();
  }, [slug]);

  async function openConversation(id: string) {
    setPastError(null);
    try {
      const c = await getConversation(slug, id);
      setTurns(c.turns.map((t) => ({ q: t.q, reply: t.reply, page: t.page })));
      setConv(c.id);
      setPastOpen(false);
      field.current?.focus();
    } catch (e) {
      setPastError(`השיחה לא נפתחה: ${(e as Error).message}`);
    }
  }
  function newConversation() {
    setTurns([]);
    setConv(null);
    setPastOpen(false);
    field.current?.focus();
  }

  async function send(text: string) {
    const question = text.trim();
    if (!question || busy) return;
    setBusy(true);
    try {
      const { job_id } = await askAssistant(slug, pageNo, question, conv);
      const reply = await waitForJob<AssistantReply>(job_id, 3 * 60_000);
      setTurns((t) => [...t, { q: question, reply, page: pageNo }]);
      if (reply.conversation) {
        const id = reply.conversation;
        setConv(id);
        setPast((ps) => {
          const was = ps?.find((p) => p.id === id);
          const me: ConversationSummary = { id, updated: new Date().toISOString(), pages: [...new Set([...(was?.pages ?? []), pageNo])].sort((a, b) => a - b),
            first: was?.first ?? question, last: question, turns: (was?.turns ?? 0) + 1 };
          return [me, ...(ps ?? []).filter((p) => p.id !== id)];
        });
      }
      if (reply.month_usd !== undefined && reply.cap_usd !== undefined) setUsage({ month_usd: reply.month_usd, cap_usd: reply.cap_usd });
      if (!reply.error) setQ("");
    } catch (e) {
      setTurns((t) => [...t, { q: question, reply: { error: (e as Error).message }, page: pageNo }]);
    } finally {
      setBusy(false);
    }
  }

  const capped = usage !== null && usage.month_usd >= usage.cap_usd;
  return (
    <Modal title={`עוזר לעמוד ${pageNo}`} wide onClose={() => { if (!busy && !fixing) onClose(); }}>
      <p className="m-0 text-[15px] text-muted">
        העוזר מסתכל על הסריקה, על השורות של העמוד ועל כל קובץ התעתוק. ליד כל פעולה שהוא מציע יש כפתור שמבצע אותה.
        פעולה שמשנה כמה שורות שואלת קודם, ואפשר לבטל אותה. שורות שאישרת לא משתנות בתיקון של כל הקובץ.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className="btn phone:min-h-12 phone:flex-1" aria-expanded={pastOpen} disabled={busy}
                onClick={() => setPastOpen((o) => !o)}>
          <History size={18} strokeWidth={1.5} /> שיחות קודמות{past && past.length > 0 ? <span className="num"> ({past.length})</span> : ""}
        </button>
        {(turns.length > 0 || conv) && (
          <button type="button" className="btn phone:min-h-12 phone:flex-1" disabled={busy} onClick={newConversation}>
            <Plus size={18} strokeWidth={1.5} /> שיחה חדשה
          </button>
        )}
      </div>
      {pastOpen && (
        <section className="grid gap-2 border border-line bg-surface px-3 py-2" aria-label="שיחות קודמות">
          {pastError && <p className="m-0 text-danger" role="alert">{pastError}</p>}
          {past === null ? <p className="m-0 text-muted">טוען…</p>
            : past.length === 0 ? <p className="m-0 text-muted">עוד אין שיחות קודמות בכתב היד הזה.</p> : (
            <ul className="m-0 grid list-none gap-1 p-0">
              {past.map((c) => (
                <li key={c.id}>
                  <button type="button" className={`grid w-full gap-0.5 border border-transparent px-2 py-2 text-start hover:border-line ${c.id === conv ? "bg-accent-tint" : ""}`}
                          aria-current={c.id === conv ? "true" : undefined} onClick={() => openConversation(c.id)}>
                    <span className="line-clamp-2 font-medium">{c.first}</span>
                    <span className="text-[14px] text-muted">
                      <span className="num">{WHEN.format(new Date(c.updated))}</span>
                      {" · "}{c.pages.length === 1 ? "עמוד" : "עמודים"} <span className="num">{c.pages.join(", ")}</span>
                      {" · "}<span className="num">{c.turns}</span> {c.turns === 1 ? "שאלה" : "שאלות"}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      {turns.map((t, i) => (
        <section key={i} className="grid gap-2 border-t border-line pt-3">
          <p className="m-0 font-medium">{t.q}{t.page !== pageNo && <span className="eyebrow ms-2">(על עמוד <span className="num">{t.page}</span>)</span>}</p>
          {t.reply.error ? (
            <p className="alert alert-danger" role="alert">{t.reply.error}</p>
          ) : (
            <>
              <p className="m-0 whitespace-pre-line leading-7">{t.reply.answer}</p>
              {(t.reply.actions ?? []).length > 0 && (
                <ul className="m-0 grid list-none gap-2 p-0">
                  {t.reply.actions!.map((a, k) => t.page !== pageNo && a.action !== "fix_file" ? (
                    <li key={k} className="border border-line bg-surface px-3 py-2 text-[15px]">
                      <b>{a.label}</b>{a.lines.length > 0 && <> · {a.lines.length === 1 ? "שורה" : "שורות"} <span className="num">{a.lines.join(", ")}</span></>}
                      <span className="block text-muted">בעמוד <span className="num">{t.page}</span>. כדי לבצע, פתח את העמוד ההוא ואת השיחה הזו.</span>
                    </li>
                  ) : (
                    <ActionItem key={k} slug={slug} a={a} onPickLine={(n) => { onPickLine(n); onClose(); }}
                                onDo={() => { onClose(); onDo(a); }}
                                beforeFix={beforeFix} afterFix={afterFix} setFixing={setFixing} />
                  ))}
                </ul>
              )}
            </>
          )}
          {t.reply.usd !== undefined && <span className="eyebrow num text-[13px]">עלה {(t.reply.usd * 100).toFixed(1)} סנט</span>}
        </section>
      ))}
      <div className="grid gap-2 border-t border-line pt-3">
        <div className="flex flex-wrap gap-2">
          {QUICK.map((x) => (
            <button key={x} type="button" className="pillchip" disabled={busy || capped} onClick={() => send(x)}>{x}</button>
          ))}
        </div>
        <label className="grid gap-1">
          <span className="text-[15px]">{turns.length > 0 ? "המשך את השיחה" : "שאלה משלך"}</span>
          <textarea ref={field} className="field min-h-[84px] resize-y" maxLength={1000} value={q} disabled={busy || capped}
                    onChange={(e) => setQ(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) send(q); }}
                    placeholder="למשל: למה שורה 12 קיבלה טקסט של שורה אחרת?" />
        </label>
        <div className="flex flex-wrap items-center gap-3">
          <button className="btn btn-primary" onClick={() => send(q)} disabled={busy || capped || !q.trim()}>
            <Sparkles size={18} strokeWidth={1.5} /> {busy ? "העוזר מסתכל על העמוד… (עד דקה)" : "שאל"}
          </button>
          {usage && (
            <span className={`num text-[14px] ${capped ? "text-danger" : "text-muted"}`}>
              {capped ? "הגיע לתקרה החודשית. " : ""}החודש: {usage.month_usd.toFixed(2)}$ מתוך {usage.cap_usd.toFixed(0)}$
            </span>
          )}
        </div>
      </div>
    </Modal>
  );
}

const ROW = "flex flex-wrap gap-2";
const BTN = "btn phone:min-h-12 phone:flex-1";

function ActionItem({ slug, a, onPickLine, onDo, beforeFix, afterFix, setFixing }: {
  slug: string; a: AssistantAction; onPickLine: (n: number) => void; onDo: () => void;
  beforeFix: () => Promise<boolean>; afterFix: (revisions: Record<string, number>) => Promise<void>;
  setFixing: (b: boolean) => void;
}) {
  const [asking, setAsking] = useState(false);
  const ask = confirmText(a);
  const pages = a.pages ?? [];
  return (
    <li className="grid gap-2 border border-line bg-surface px-3 py-2 text-[15px]">
      <div>
        <b>{a.label}</b>
        {a.lines.length > 0 && <>
          {" · "}{a.lines.length === 1 ? "שורה" : "שורות"}{" "}
          {a.lines.map((n, j) => (
            <span key={n}>{j > 0 && ", "}<button className="link link-inline num" onClick={() => onPickLine(n)}>{n}</button></span>
          ))}
        </>}
        {a.action === "fix_file" && pages.length > 0 && <> · {pages.length === 1 ? "עמוד" : "עמודים"} <span className="num">{pages.join(", ")}</span></>}
        {a.why && <span className="block text-muted">{a.why}</span>}
      </div>
      {a.action === "fix_file" ? (
        <FixPanel slug={slug} a={a} beforeFix={beforeFix} afterFix={afterFix} setFixing={setFixing} />
      ) : asking && ask ? (
        <div className="grid gap-2">
          <p className="m-0">{ask}</p>
          <div className={ROW}>
            <button className={`${BTN} btn-primary`} onClick={onDo}>כן, בצע</button>
            <button className={BTN} onClick={() => setAsking(false)}>לא עכשיו</button>
          </div>
        </div>
      ) : (
        <div className={ROW}>
          <button className={BTN} onClick={() => (ask ? setAsking(true) : onDo())}>בצע</button>
        </div>
      )}
    </li>
  );
}

type FixState =
  | { kind: "idle" } | { kind: "busy"; what: string } | { kind: "error"; text: string }
  | { kind: "preview"; r: FixResult } | { kind: "applied"; r: FixResult }
  | { kind: "undone"; restored: number[]; kept: number[] };

/** fix_file: first what would change on each page (nothing is written), then apply, then undo. */
function FixPanel({ slug, a, beforeFix, afterFix, setFixing }: {
  slug: string; a: AssistantAction; beforeFix: () => Promise<boolean>;
  afterFix: (revisions: Record<string, number>) => Promise<void>; setFixing: (b: boolean) => void;
}) {
  const [s, setS] = useState<FixState>({ kind: "idle" });
  const pages = a.pages ?? [], paragraphs = a.paragraphs ?? [];
  const unsaved = "לא הצלחתי לשמור קודם את השינויים בעמוד. נסה שוב.";

  async function run(what: string, step: () => Promise<void>) {
    setS({ kind: "busy", what });
    setFixing(true);
    try { await step(); } catch (e) { setS({ kind: "error", text: (e as Error).message }); } finally { setFixing(false); }
  }
  const preview = () => run("בודק מה ישתנה… (עד חצי דקה)", async () => {
    if (!(await beforeFix())) { setS({ kind: "error", text: unsaved }); return; }
    const { job_id } = await fixTranscription(slug, { pages, paragraphs, dry_run: true });
    const r = await waitForJob<FixResult>(job_id, 3 * 60_000);
    setS(r.error ? { kind: "error", text: r.error } : { kind: "preview", r });
  });
  const apply = (r: FixResult) => run("מתקן… (עד חצי דקה)", async () => {
    if (!(await beforeFix())) { setS({ kind: "error", text: unsaved }); return; }
    const { job_id } = await fixTranscription(slug, { pages, paragraphs, dry_run: false, revisions: r.revisions });
    const out = await waitForJob<FixResult>(job_id, 3 * 60_000);
    if (out.error) { setS({ kind: "error", text: out.error }); return; }
    await afterFix(out.revisions ?? {});
    setS({ kind: "applied", r: out });
  });
  const undo = (name: string) => run("מבטל…", async () => {
    const { job_id } = await undoFixTranscription(slug, name);
    const out = await waitForJob<{ error?: string; restored?: number[]; kept?: number[]; revisions?: Record<string, number> }>(job_id);
    if (out.error) { setS({ kind: "error", text: out.error }); return; }
    await afterFix(out.revisions ?? {});
    setS({ kind: "undone", restored: out.restored ?? [], kept: out.kept ?? [] });
  });

  if (!pages.length) return <p className="m-0 text-muted">העוזר לא ציין עמודים לתקן. שאל אותו שוב על הבעיה.</p>;
  if (s.kind === "busy") return <p className="m-0 text-muted" role="status">{s.what}</p>;
  if (s.kind === "error") return (
    <div className="grid gap-2">
      <p className="m-0 text-danger" role="alert">{s.text}</p>
      <div className={ROW}><button className={BTN} onClick={preview}>הצג שוב מה ישתנה</button></div>
    </div>
  );
  if (s.kind === "idle") return (
    <div className="grid gap-2">
      {paragraphs.length > 0 && <p className="m-0 text-muted">יוחזרו לתעתוק פסקאות שסימנת בהעלאה כלא שייכות: <span className="num">{paragraphs.join(", ")}</span>.</p>}
      <div className={ROW}><button className={BTN} onClick={preview}>הצג מה ישתנה</button></div>
    </div>
  );
  if (s.kind === "undone") return (
    <p className="m-0" role="status">
      התיקון בוטל{s.restored.length ? <>: עמודים <span className="num">{s.restored.join(", ")}</span> חזרו למה שהיו</> : ""}.
      {s.kept.length > 0 && <> עמודים <span className="num">{s.kept.join(", ")}</span> השתנו מאז ולכן נשארו כמו שהם.</>}
    </p>
  );
  const r = s.r;
  const report = r.pages ?? [];
  const lines = report.reduce((n, p) => n + p.changed, 0);
  const touched = report.filter((p) => p.changed > 0);
  if (s.kind === "applied") return (
    <div className="grid gap-2">
      <p className="m-0" role="status">
        התיקון הוחל: <span className="num">{lines}</span> שורות ב-<span className="num">{touched.length}</span> עמודים קיבלו טקסט חדש, והן מחכות לבדיקה שלך.
      </p>
      {r.undo && <div className={ROW}><button className={BTN} onClick={() => undo(r.undo!)}>בטל את התיקון</button></div>}
    </div>
  );
  return (
    <div className="grid gap-2">
      {lines === 0 ? <p className="m-0">שום שורה לא תשתנה. השיבוץ בעמודים האלה כבר מתאים לקובץ.</p> : (
        <>
          <p className="m-0">זה מה שישתנה. שורות שאישרת לא משתנות.</p>
          <ul className="m-0 grid list-none gap-2 p-0">
            {report.map((p) => (
              <li key={p.page} className="grid gap-1 border-t border-line pt-2">
                <span>
                  <b>עמוד <span className="num">{p.page}</span></b>{": "}
                  {p.changed === 0 ? "לא משתנה" : <><span className="num">{p.changed}</span> שורות יקבלו טקסט אחר</>}
                  {p.held_back_before > 0 && <>, ושורות בלי תעתוק יירדו מ-<span className="num">{p.held_back_before}</span> ל-<span className="num">{p.held_back_after}</span></>}
                  {p.kept > 0 && <>. <span className="num">{p.kept}</span> שורות שתיקנת נשארות כמו שהן</>}
                </span>
                {p.examples.slice(0, 3).map((x) => (
                  <span key={x.line} className="grid text-[14px]">
                    <span>שורה <span className="num">{x.line}</span>: <span className="font-text text-[17px]">{x.after}</span></span>
                    <span className="text-muted">עכשיו: <span className="font-text">{x.before || "(ריקה)"}</span></span>
                  </span>
                ))}
              </li>
            ))}
          </ul>
        </>
      )}
      <div className={ROW}>
        {lines > 0 && <button className={`${BTN} btn-primary`} onClick={() => apply(r)}>החל את התיקון</button>}
        <button className={BTN} onClick={() => setS({ kind: "idle" })}>לא עכשיו</button>
      </div>
    </div>
  );
}
