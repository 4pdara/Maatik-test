import Link from "next/link";
import { Fragment } from "react";
import { SignInAgain } from "@/components/SignInAgain";
import { TopBar } from "@/components/TopBar";
import { currentUser } from "@/lib/auth-server";
import { engineJson } from "@/lib/engine-server";

export const dynamic = "force-dynamic";

/** "ניסוי הגהה": what the AI proofreaders (Gemini Neon and Claude) did to each line in the test
 *  site's experiments, next to the line in the scan, what the engine read and the approved text.
 *  Read only: the engine reads the experiments' own files, and nothing is run or paid for. */

type Verdict = "right" | "harmful" | "neutral" | "not_applied";
interface Fix { from: string; to: string; kind: string | null; why: string | null; verdict: Verdict }
interface Score { cer: number | null; wer: number | null; lines: number }
type Counts = Partial<Record<Verdict, number>>;
interface Run {
  run: string; model: string | null; after: Score | null; verdicts: Counts | null; usd: number | null; answered_lines: number | null;
  label?: string | null; doubts?: Record<string, Counts> | null; without_gates?: { after: Score; verdicts: Counts } | null;
  with_preticked?: { after: Score; verdicts: Counts } | null;
  /** What is still wrong after the run, by class and kind (engine/maatik_engine/residual.py). */
  residual?: { wrong_words: number; word_accuracy_pct: number | null; classes: Record<string, number>;
    blocked_by_gate: Record<string, number>; by_kind: Record<string, Record<string, number>>; engine_marks: boolean } | null;
}
/** One span of a line still wrong after a run: what it reads, what was approved, why it is left. */
interface Wrong { got: string; want: string; words: number; class: string; kind: string; gate: string | null }
interface Doubt extends Fix { gate: string; preticked?: boolean }
interface Line {
  page: number; line_id: string; order: number; box: [number, number, number, number]; page_size: [number, number];
  approved: string; engine: string; ai: Record<string, { text: string; fixes: Fix[]; doubts?: Doubt[]; residual?: Wrong[] }>;
}
interface View {
  slug?: string; name?: string | null; set?: string; label?: string; slugs: string[]; sets: Record<string, string>;
  raw?: Score | null; runs?: Record<string, Run>; pages?: number[]; lines: Line[];
}

const SET_ORDER = ["base", "general", "calib", "silver"] as const;
const SET_SHORT: Record<string, string> = { base: "מודל הבסיס", general: "Maatik (הכללי)", calib: "מכויל לכתב היד", silver: "עמודי הכסף" };
const SHOWS = { all: "כל השורות", fixed: "שורות עם תיקון", harmful: "תיקון שקלקל", differ: "לא זהה לאישור", hidden: "טעות שאף אחד לא סימן" } as const;
/** Why a word is still wrong after the run (residual.py), in the order the editor meets them. */
const CLASS: Record<string, { label: string; cls: string }> = {
  hidden: { label: "מוסתרת: אף אחד לא סימן", cls: "chip xp-bad" },
  engine_marked: { label: "המנוע מסמן אותה", cls: "chip chip-test" },
  ai_changed: { label: "תיקון AI שנכנס ושגוי (מודגש בעורך)", cls: "chip" },
  flagged: { label: "ספק, וההצעה שלו לא נכונה", cls: "chip chip-test" },
  preticked: { label: "ספק מסומן מראש שקלקל", cls: "chip chip-test" },
  blocked: { label: "תיקון נכון שנעצר כספק", cls: "chip chip-ok" },
};
const CLASS_ORDER = ["hidden", "engine_marked", "ai_changed", "flagged", "preticked", "blocked"];
const KIND: Record<string, string> = {
  word_boundary: "גבול מילים", abbreviation_mark: "גרש או גרשיים", boundary_and_mark: "רווח וגרשיים", final_letter: "אות סופית",
  one_letter_swap: "אות שהתחלפה", one_letter_missing_or_extra: "אות חסרה או מיותרת", several_letters: "כמה אותיות",
  several_words: "כמה מילים", word_missing: "מילה חסרה", word_extra: "מילה מיותרת",
};
const kindName = (k: string) => (k.endsWith("+boundary") ? `${KIND[k.replace("+boundary", "")] ?? k} ורווח` : KIND[k] ?? k);
type Show = keyof typeof SHOWS;
/** Why a correction was held as a doubt and not taken (engine/maatik_engine/fix_gates.py). */
const GATE: Record<string, string> = {
  ai_doubt: "המודל עצמו סימן ספק",
  big_change: "שינוי של יותר מחצי האותיות",
  number: "מספר או מראה מקום",
  dictionary: "מילה מהטקסט שאישרת הופכת למילה שאינה בו",
  kind_off: "סוג תיקון שנכשל בעמודי הלימוד",
  engine_sure: "המנוע בטוח במילה",
  engine_score: "המנוע מוצא שהתיקון לא מתאים לתמונה",
  ambiguous: "המילה מופיעה בשורה יותר מפעם אחת",
  abbreviation: "סימן ראשי תיבות שונה ממה שבשאר כתב היד",
};
const VERDICT: Record<Verdict, { label: string; cls: string }> = {
  right: { label: "נכון", cls: "chip chip-ok" },
  harmful: { label: "קלקל", cls: "chip xp-bad" },
  neutral: { label: "בלי השפעה", cls: "chip" },
  not_applied: { label: "לא נמצא בשורה", cls: "chip" },
};

const aiName = (p: string, r?: Run) =>
  r?.label ? r.label : p === "claude_rules" ? "Claude עם כללים" : p.startsWith("claude") ? "Claude" : r?.model && r.model.includes("neon") ? "Neon" : "Gemini";
const sum = (c?: Record<string, Counts> | null, v: Verdict = "right") =>
  Object.values(c ?? {}).reduce((n, x) => n + (x[v] ?? 0), 0);
const pct = (v: number | null | undefined) => (v == null ? "—" : `${((1 - v) * 100).toFixed(1)}%`);
const same = (a: string, b: string) => a.replace(/\s+/g, " ").trim() === b.replace(/\s+/g, " ").trim();

function href(q: { slug?: string; set?: string; show?: string; page?: number | null }) {
  const p = new URLSearchParams();
  if (q.slug) p.set("slug", q.slug);
  if (q.set) p.set("set", q.set);
  if (q.show && q.show !== "all") p.set("show", q.show);
  if (q.page) p.set("page", String(q.page));
  return `/experiments?${p.toString()}`;
}

function LineImage({ slug, l }: { slug: string; l: Line }) {
  const [W, H] = l.page_size;
  const pad = Math.round((l.box[3] - l.box[1]) * 0.12);
  const x0 = Math.max(0, l.box[0] - pad), x1 = Math.min(W, l.box[2] + pad);
  const y0 = Math.max(0, l.box[1] - pad), y1 = Math.min(H, l.box[3] + pad);
  const w = Math.max(1, x1 - x0), h = Math.max(1, y1 - y0);
  return (
    <div role="img" aria-label={`השורה בסריקה, עמוד ${l.page}`} className="xp-crop"
         style={{
           aspectRatio: `${w} / ${h}`,
           backgroundImage: `url(/api/engine/v1/manuscripts/${slug}/pages/${l.page}/image)`,
           backgroundSize: `${(W / w) * 100}% ${(H / h) * 100}%`,
           backgroundPosition: `${W > w ? (x0 / (W - w)) * 100 : 0}% ${H > h ? (y0 / (H - h)) * 100 : 0}%`,
         }} />
  );
}

function Text({ t }: { t: string }) {
  return t ? <span className="font-text text-[19px] leading-8" dir="rtl">{t}</span> : <span className="text-muted">(ריק)</span>;
}

export default async function Experiments({ searchParams }: { searchParams: Promise<{ slug?: string; set?: string; show?: string; page?: string }> }) {
  const user = await currentUser();
  if (!user) return <SignInAgain />;
  const q = await searchParams;
  const set = SET_ORDER.includes(q.set as "base") ? q.set! : "base";
  const show: Show = q.show && q.show in SHOWS ? (q.show as Show) : "all";
  const pageFilter = q.page ? Number(q.page) || null : null;
  let data: View | null = null;
  let error: string | null = null;
  try {
    const p = new URLSearchParams({ set });
    if (q.slug) p.set("slug", q.slug);
    data = await engineJson<View>(`/v1/experiments/proofread?${p.toString()}`, user.username);
  } catch (e) { error = (e as Error).message; }

  const slug = data?.slug ?? "";
  const runs = data?.runs ?? {};
  const ais = Object.keys(runs);
  const all = data?.lines ?? [];
  const keep = (l: Line) => {
    if (pageFilter && l.page !== pageFilter) return false;
    const fixes = ais.flatMap((p) => l.ai[p]?.fixes ?? []);
    if (show === "fixed") return fixes.length > 0;
    if (show === "harmful") return fixes.some((f) => f.verdict === "harmful");
    if (show === "differ") return ais.some((p) => !same(l.ai[p]?.text ?? l.engine, l.approved));
    if (show === "hidden") return ais.some((p) => (l.ai[p]?.residual ?? []).some((w) => w.class === "hidden"));
    return true;
  };
  const lines = all.filter(keep);

  return (
    <>
      <TopBar user={user} back="/more" title="ניסוי הגהה" />
      <main className="gutter grid gap-6 py-8 phone:py-5">
        <div className="grid gap-1">
          <h1 className="title m-0">ניסוי הגהה</h1>
          <p className="eyebrow m-0">
            מה שהבינה המלאכותית תיקנה בכל שורה, מול מה שאושר. {data?.name ? `כתב היד: ${data.name}.` : ""} הדף רק מציג תוצאות שכבר נשמרו, ולא מריץ ולא עולה כסף.
          </p>
        </div>

        {error && <p className="alert alert-danger">לא הצלחתי לקרוא את תוצאות הניסוי. נסה לרענן בעוד דקה. <span className="eyebrow block" dir="auto">{error}</span></p>}
        {data && data.slugs.length === 0 && <p className="alert">אין עדיין תוצאות של ניסוי הגהה באתר הזה.</p>}

        {data && data.slugs.length > 0 && (
          <>
            <nav className="flex flex-wrap gap-2" aria-label="איזו קריאה">
              {SET_ORDER.map((k) => (
                <Link key={k} href={href({ slug: q.slug, set: k, show })} aria-pressed={k === set} className="pillchip no-underline">
                  {SET_SHORT[k]}
                </Link>
              ))}
              {data.slugs.length > 1 && data.slugs.map((s) => (
                <Link key={s} href={href({ slug: s, set, show })} aria-pressed={s === slug} className="pillchip no-underline">{s}</Link>
              ))}
            </nav>
            <p className="m-0 text-[16px] text-muted">{data.label}{data.pages?.length ? `, עמודים ${data.pages.join(", ")}` : ""}.</p>

            {ais.length === 0 ? (
              <p className="alert">לקריאה הזאת אין עדיין תוצאות הגהה.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="rv-table num w-full min-w-[640px] border-collapse text-[16px]">
                  <thead>
                    <tr>{["", "אותיות נכונות", "מילים נכונות", "תיקונים נכונים", "תיקונים שקלקלו", "בלי השפעה", "ספקות: נכונים / מקלקלים", "עלות", "מודל"].map((h) => <th key={h}>{h}</th>)}</tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td className="font-medium">המנוע לבד</td><td>{pct(data.raw?.cer)}</td><td>{pct(data.raw?.wer)}</td>
                      <td colSpan={6} className="text-muted">{data.raw?.lines ?? all.length} שורות מאושרות</td>
                    </tr>
                    {ais.map((p) => {
                      const r = runs[p];
                      const t = r.with_preticked;
                      return (
                        <Fragment key={p}>
                        <tr>
                          <td className="font-medium">אחרי {aiName(p, r)}</td>
                          <td>{pct(r.after?.cer)}</td><td>{pct(r.after?.wer)}</td>
                          <td>{r.verdicts?.right ?? 0}</td>
                          <td className={(r.verdicts?.harmful ?? 0) > 0 ? "text-danger" : ""}>{r.verdicts?.harmful ?? 0}</td>
                          <td>{r.verdicts?.neutral ?? 0}</td>
                          <td>{r.doubts ? `${sum(r.doubts, "right")} / ${sum(r.doubts, "harmful")}` : "—"}</td>
                          <td>{r.usd != null ? `${r.usd.toFixed(2)}$` : "—"}</td>
                          <td className="text-[14px] text-muted" dir="ltr">{r.model ?? "—"}</td>
                        </tr>
                        {t && (
                          <tr className="text-muted">
                            <td>עם הספקות המסומנים מראש</td>
                            <td>{pct(t.after?.cer)}</td><td>{pct(t.after?.wer)}</td>
                            <td>{t.verdicts?.right ?? 0}</td>
                            <td className={(t.verdicts?.harmful ?? 0) > 0 ? "text-danger" : ""}>{t.verdicts?.harmful ?? 0}</td>
                            <td>{t.verdicts?.neutral ?? 0}</td>
                            <td colSpan={3}>אם לא מבטלים אף ספק מסומן</td>
                          </tr>
                        )}
                        </Fragment>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            {ais.some((p) => runs[p].residual) && (
              <section className="grid gap-3" aria-labelledby="left-h">
                <h2 id="left-h" className="m-0 text-[19px] font-medium">מה נשאר שגוי אחרי כל הרצה</h2>
                <p className="m-0 text-[15px] text-muted">
                  כל מילה שעדיין שונה מהאישור, בטקסט שמתקבל באתר כברירת מחדל (ההצעות נלקחות והספקות המסומנים מראש), גרש וגרשיים כסימן אחד.
                  &quot;מוסתרת&quot; היא מה שמגיע ללקוח אם העורך לא מוצא אותה בעצמו.
                </p>
                {ais.filter((p) => runs[p].residual).map((p) => {
                  const r = runs[p].residual!;
                  const kinds = Object.entries(r.by_kind);
                  return (
                    <div key={p} className="grid gap-2 border border-line bg-surface p-4 phone:p-3">
                      <b className="font-medium">{aiName(p, runs[p])}: <span className="num">{r.wrong_words}</span> מילים שגויות ({r.word_accuracy_pct ?? "—"}% נכונות)</b>
                      <p className="m-0 flex flex-wrap gap-2">
                        {CLASS_ORDER.filter((c) => r.classes[c]).map((c) => (
                          <span key={c} className={CLASS[c].cls}>{CLASS[c].label}: <span className="num">{r.classes[c]}</span></span>
                        ))}
                      </p>
                      {!r.engine_marks && <p className="m-0 text-[14px] text-muted">סימוני הספק של המנוע עצמו עוד לא נמדדו להרצה הזאת, אז חלק מה&quot;מוסתרות&quot; אולי מסומנות בעורך.</p>}
                      <div className="overflow-x-auto">
                        <table className="rv-table num w-full min-w-[560px] border-collapse text-[15px]">
                          <thead><tr><th>סוג הטעות</th>{CLASS_ORDER.map((c) => <th key={c}>{CLASS[c].label.split(":")[0].split(",")[0]}</th>)}</tr></thead>
                          <tbody>
                            {kinds.map(([k, by]) => (
                              <tr key={k}><td>{kindName(k)}</td>{CLASS_ORDER.map((c) => <td key={c}>{by[c] ?? ""}</td>)}</tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  );
                })}
              </section>
            )}

            <div className="grid gap-2">
              <nav className="flex flex-wrap gap-2" aria-label="אילו שורות">
                {(Object.keys(SHOWS) as Show[]).map((k) => (
                  <Link key={k} href={href({ slug: q.slug, set, show: k, page: pageFilter })} aria-pressed={k === show} className="pillchip no-underline">
                    {SHOWS[k]}
                  </Link>
                ))}
              </nav>
              {(data.pages?.length ?? 0) > 1 && (
                <nav className="flex flex-wrap gap-2" aria-label="איזה עמוד">
                  <Link href={href({ slug: q.slug, set, show })} aria-pressed={!pageFilter} className="pillchip no-underline">כל העמודים</Link>
                  {data.pages!.map((n) => (
                    <Link key={n} href={href({ slug: q.slug, set, show, page: n })} aria-pressed={pageFilter === n} className="pillchip no-underline">עמוד {n}</Link>
                  ))}
                </nav>
              )}
              <p className="m-0 text-[15px] text-muted">
                {lines.length} מתוך {all.length} שורות. תיקון &quot;נכון&quot; קירב את השורה לטקסט שאישרת, &quot;קלקל&quot; הרחיק אותה, ו&quot;בלי השפעה&quot; לא שינה את המרחק.
              </p>
            </div>

            <ol className="m-0 grid list-none gap-4 p-0">
              {lines.map((l) => (
                <li key={`${l.page}-${l.line_id}`} className="grid gap-3 border border-line bg-surface p-4 phone:p-3">
                  <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                    <b className="font-medium">עמוד {l.page}, שורה {l.order}</b>
                    {ais.map((p) => {
                      const ok = same(l.ai[p]?.text ?? l.engine, l.approved);
                      return <span key={p} className={ok ? "chip chip-ok" : "chip"}>{aiName(p, runs[p])}: {ok ? "זהה לאישור" : "שונה מהאישור"}</span>;
                    })}
                  </div>
                  <LineImage slug={slug} l={l} />
                  <dl className="m-0 grid grid-cols-[120px_1fr] gap-x-4 gap-y-2 phone:grid-cols-1 phone:gap-y-0.5">
                    <dt className="text-[15px] text-muted">מה שאושר</dt>
                    <dd className="m-0 phone:mb-2"><Text t={l.approved} /></dd>
                    <dt className="text-[15px] text-muted">מה שהמנוע קרא</dt>
                    <dd className="m-0 phone:mb-2"><Text t={l.engine} /></dd>
                    {ais.map((p) => {
                      const a = l.ai[p] ?? { text: l.engine, fixes: [], doubts: [] };
                      return (
                        <div key={p} className="contents">
                          <dt className="text-[15px] text-muted">אחרי {aiName(p, runs[p])}</dt>
                          <dd className="m-0 grid gap-1.5 phone:mb-2">
                            {a.fixes.length === 0 ? <span className="text-[15px] text-muted">לא תיקן כלום בשורה</span> : <Text t={a.text} />}
                            {a.fixes.length > 0 && (
                              <ul className="m-0 grid list-none gap-1 p-0">
                                {a.fixes.map((f, i) => (
                                  <li key={i} className="flex flex-wrap items-baseline gap-x-2 text-[16px]">
                                    <span className={VERDICT[f.verdict]?.cls ?? "chip"}>{VERDICT[f.verdict]?.label ?? f.verdict}</span>
                                    <span className="font-text" dir="rtl">
                                      <span className="xp-from">{f.from || "(ריק)"}</span>{" ← "}<span className="xp-to">{f.to || "(ריק)"}</span>
                                    </span>
                                    {f.why && <span className="text-[14px] text-muted">{f.why}</span>}
                                  </li>
                                ))}
                              </ul>
                            )}
                            {(a.doubts?.length ?? 0) > 0 && (
                              <ul className="m-0 grid list-none gap-1 p-0" aria-label="ספקות שלא נלקחו">
                                {a.doubts!.map((f, i) => (
                                  <li key={i} className="flex flex-wrap items-baseline gap-x-2 text-[15px] text-muted">
                                    <span className={f.preticked ? "chip chip-ok" : "chip chip-test"}>{f.preticked ? "ספק מסומן מראש" : "ספק"}</span>
                                    <span className="font-text" dir="rtl">
                                      <span className="xp-from">{f.from || "(ריק)"}</span>{" ← "}<span className="xp-to">{f.to || "(ריק)"}</span>
                                    </span>
                                    <span>{GATE[f.gate] ?? f.gate}</span>
                                    <span className={VERDICT[f.verdict]?.cls ?? "chip"}>אילו נלקח: {VERDICT[f.verdict]?.label ?? f.verdict}</span>
                                  </li>
                                ))}
                              </ul>
                            )}
                            {(a.residual?.length ?? 0) > 0 && (
                              <ul className="m-0 grid list-none gap-1 p-0" aria-label="מה עוד שגוי בשורה">
                                {a.residual!.map((w, i) => (
                                  <li key={i} className="flex flex-wrap items-baseline gap-x-2 text-[15px]">
                                    <span className={CLASS[w.class]?.cls ?? "chip"}>{CLASS[w.class]?.label ?? w.class}</span>
                                    <span className="font-text" dir="rtl">
                                      <span className="xp-from">{w.got || "(חסר)"}</span>{" ← "}<span className="xp-to">{w.want || "(מיותר)"}</span>
                                    </span>
                                    <span className="text-muted">{kindName(w.kind)}{w.gate ? ` · ${GATE[w.gate] ?? w.gate}` : ""}</span>
                                  </li>
                                ))}
                              </ul>
                            )}
                          </dd>
                        </div>
                      );
                    })}
                  </dl>
                </li>
              ))}
            </ol>
            {lines.length === 0 && <p className="alert">אין שורות שמתאימות לבחירה הזאת.</p>}
          </>
        )}
      </main>
    </>
  );
}
