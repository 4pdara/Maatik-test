import { notFound } from "next/navigation";
import Link from "next/link";
import { ErrorReportRun } from "@/components/ErrorReportRun";
import { SignInAgain } from "@/components/SignInAgain";
import { TopBar } from "@/components/TopBar";
import { currentUser } from "@/lib/auth-server";
import { engineFetch, engineJson } from "@/lib/engine-server";
import type { Manuscript } from "@/lib/types";
import { modelName } from "@/lib/modelName";

export const dynamic = "force-dynamic";

interface Where { page: number; line_id: string; order: number }
interface Score { cer: number | null; wer: number | null; lines: number; chars: number; words: number }
interface Segment { t: "same" | "diff"; ref: string; hyp: string }
interface Report {
  model: string; created_at: string; test_pages: number[]; seconds: number;
  score: Score; original?: (Score & { models: string[] }) | null; errors: { total: number; substituted: number; missed: number; added: number };
  pages: (Score & { page: number })[];
  confusions: { ref: string; hyp: string; count: number; share: number; example: Where }[];
  missed: { char: string; count: number; share: number; example: Where }[];
  added: { char: string; count: number; share: number; example: Where }[];
  words: { word: string; count: number; read_as: { text: string; count: number }[] }[];
  lines: (Where & { ref: string; hyp: string; cer: number | null; errors: number; segments: Segment[] })[];
  lines_total: number; lines_perfect: number;
}

const pct = (v: number | null | undefined, d = 1) => (v == null ? "—" : `${(v * 100).toFixed(d)}%`);
const NAMES: Record<string, string> = { " ": "רווח", '"': "גרשיים", "'": "גרש", ".": "נקודה", ",": "פסיק", ":": "נקודתיים", "/": "לוכסן", "-": "מקף", "״": "גרשיים", "׳": "גרש" };
const SHOWN_LINES = 25;

/** One character, in the transcription font, with a name for the invisible and the tiny ones. */
function Ch({ c }: { c: string }) {
  const name = NAMES[c];
  return (
    <span className="inline-flex items-baseline gap-1.5">
      <span className="inline-block min-w-[1.6em] border border-line bg-surface px-1 text-center font-text text-[22px] leading-8">{c === " " ? "␣" : c}</span>
      {name && <span className="eyebrow">{name}</span>}
    </span>
  );
}

function Example({ slug, w }: { slug: string; w: Where }) {
  return <Link className="link num text-[15px]" href={`/m/${slug}/p/${w.page}?line=${w.line_id}`}>עמ׳ {w.page}, שורה {w.order + 1}</Link>;
}

function Diff({ segs, side }: { segs: Segment[]; side: "ref" | "hyp" }) {
  return (
    <>
      {segs.map((s, i) => {
        const text = s[side];
        if (s.t === "same") return <span key={i}>{text}</span>;
        if (!text) return <span key={i} className="mx-px inline-block w-[3px] self-stretch bg-danger align-middle" style={{ height: "1.1em" }} title={side === "ref" ? "המודל הוסיף כאן" : "המודל השמיט כאן"} />;
        return <mark key={i} className={side === "ref" ? "doubt-word text-ink" : "bg-transparent text-danger [border-block-end:2px_solid_var(--danger)]"}>{text}</mark>;
      })}
    </>
  );
}


export default async function ErrorsPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  // Only a real slug reaches the engine (security review, 15.12.2026).
  if (!/^[a-z0-9][a-z0-9-]{0,63}$/.test(slug)) notFound();
  const user = await currentUser();
  if (!user) return <SignInAgain />;
  let ms: Manuscript | null = null;
  let rep: Report | null = null;
  let error: string | null = null;
  try {
    ms = await engineJson<Manuscript>(`/v1/manuscripts/${slug}`);
    const r = await engineFetch(`/v1/manuscripts/${slug}/error-report`, {});
    if (r.ok) rep = (await r.json()) as Report;
    else if (r.status !== 404) error = `המנוע החזיר שגיאה ${r.status}`;
  } catch (e) {
    error = (e as Error).message;
  }
  const name = ms?.name ?? slug;
  const when = rep ? new Date(rep.created_at).toLocaleString("he-IL", { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Jerusalem" }) : "";

  return (
    <>
      <TopBar user={user} crumbs={<><Link href={`/m/${slug}`} className="font-medium text-ink">{name}</Link><span>איפה המודל טועה</span></>}
              back={`/m/${slug}`} title="איפה המודל טועה" subtitle={name} />
      <main className="gutter grid gap-10 py-8">
        <header className="grid gap-3">
          <h1 className="title m-0 phone:hidden">איפה המודל טועה</h1>
          <p className="m-0 max-w-[760px]">
            המודל קורא מחדש את השורות המאושרות של עמודי הבדיקה, שהוא לא ראה באימון, ומשווים את הקריאה שלו לטקסט שאישרת.
            כך רואים מה הוא באמת קורא לבד, ובמה כדאי לחזק אותו.
          </p>
          <ErrorReportRun slug={slug} hasReport={!!rep} />
          {error && <p className="alert alert-danger">{error}</p>}
          {!rep && !error && <p className="eyebrow m-0">אין עדיין דוח לכתב היד הזה. הדוח לוקח בערך דקה ועולה פחות מסנט.</p>}
        </header>

        {rep && (
          <>
            <section className="grid gap-4" aria-labelledby="sum">
              <h2 id="sum" className="subtitle m-0">בקצרה</h2>
              <p className="eyebrow m-0 num">
                המודל: {rep.model} · עמודי בדיקה {rep.test_pages.join(", ")} · {rep.score.lines} שורות, {rep.score.chars.toLocaleString("he-IL")} אותיות · הופק {when}
              </p>
              <dl className="num m-0 grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-x-8 gap-y-4 border-y border-line py-4">
                <div><dt className="eyebrow">שגיאות באותיות ({rep.model})</dt><dd className="m-0 font-text text-[30px] leading-10">{pct(rep.score.cer, 2)}</dd><dd className="eyebrow m-0">בערך אחת מכל {rep.score.cer ? Math.round(1 / rep.score.cer) : "—"} אותיות</dd></div>
                {rep.original && (
                  <div><dt className="eyebrow">לפני האימון: מה שהמודל קרא כשזיהה את העמוד</dt><dd className="m-0 font-text text-[30px] leading-10 text-muted">{pct(rep.original.cer, 2)}</dd><dd className="eyebrow m-0">{rep.original.models.map(modelName).join(", ")} · אותן שורות</dd></div>
                )}
                <div><dt className="eyebrow">שגיאות במילים</dt><dd className="m-0 font-text text-[30px] leading-10">{pct(rep.score.wer, 1)}</dd><dd className="eyebrow m-0">בערך אחת מכל {rep.score.wer ? Math.round(1 / rep.score.wer) : "—"} מילים</dd></div>
                <div><dt className="eyebrow">שורות בלי אף שגיאה</dt><dd className="m-0 font-text text-[30px] leading-10">{rep.lines_perfect} מתוך {rep.lines_total}</dd></div>
                <div><dt className="eyebrow">סוגי השגיאות ({rep.errors.total})</dt>
                  <dd className="m-0 leading-7">החליף אות: {rep.errors.substituted}<br />השמיט: {rep.errors.missed}<br />הוסיף: {rep.errors.added}</dd></div>
              </dl>
              <table className="num w-full max-w-[640px] border-collapse text-[17px]">
                <thead><tr className="text-[15px] text-muted">{["עמוד", "שורות", "שגיאות באותיות", "שגיאות במילים"].map((h) => <th key={h} className="border-b border-line p-2 text-start font-medium">{h}</th>)}</tr></thead>
                <tbody>{rep.pages.map((p) => (
                  <tr key={p.page}>
                    <td className="border-b border-line p-2"><Link className="link" href={`/m/${slug}/p/${p.page}`}>{ms?.page_labels[String(p.page)] ?? `עמוד ${p.page}`}</Link></td>
                    <td className="border-b border-line p-2">{p.lines}</td>
                    <td className="border-b border-line p-2">{pct(p.cer, 2)}</td>
                    <td className="border-b border-line p-2">{pct(p.wer, 1)}</td>
                  </tr>
                ))}</tbody>
              </table>
            </section>

            <div className="grid grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)] gap-10 max-lg:grid-cols-1">
              <section className="grid content-start gap-3" aria-labelledby="conf">
                <h2 id="conf" className="subtitle m-0">אותיות שהמודל מחליף</h2>
                <p className="eyebrow m-0">מימין האות הנכונה, ולידה מה שהמודל קרא במקומה.</p>
                {rep.confusions.length === 0 ? <p className="m-0 text-muted">אין.</p> : (
                  <table className="num w-full border-collapse text-[17px]">
                    <thead><tr className="text-[15px] text-muted">{["נכון", "המודל קרא", "פעמים", "מכלל השגיאות", "דוגמה"].map((h) => <th key={h} className="border-b border-line p-2 text-start font-medium">{h}</th>)}</tr></thead>
                    <tbody>{rep.confusions.slice(0, 15).map((c) => (
                      <tr key={c.ref + c.hyp}>
                        <td className="border-b border-line p-2"><Ch c={c.ref} /></td>
                        <td className="border-b border-line p-2"><Ch c={c.hyp} /></td>
                        <td className="border-b border-line p-2">{c.count}</td>
                        <td className="border-b border-line p-2">{pct(c.share)}</td>
                        <td className="border-b border-line p-2"><Example slug={slug} w={c.example} /></td>
                      </tr>
                    ))}</tbody>
                  </table>
                )}
              </section>

              <div className="grid content-start gap-10">
                {([["miss", "אותיות שהמודל משמיט", rep.missed], ["add", "אותיות שהמודל מוסיף", rep.added]] as const).map(([id, title, rows]) => (
                  <section key={id} className="grid content-start gap-3" aria-labelledby={id}>
                    <h2 id={id} className="subtitle m-0">{title}</h2>
                    {rows.length === 0 ? <p className="m-0 text-muted">אין.</p> : (
                      <table className="num w-full border-collapse text-[17px]">
                        <thead><tr className="text-[15px] text-muted">{["אות", "פעמים", "מכלל השגיאות", "דוגמה"].map((h) => <th key={h} className="border-b border-line p-2 text-start font-medium">{h}</th>)}</tr></thead>
                        <tbody>{rows.slice(0, 8).map((c) => (
                          <tr key={c.char}>
                            <td className="border-b border-line p-2"><Ch c={c.char} /></td>
                            <td className="border-b border-line p-2">{c.count}</td>
                            <td className="border-b border-line p-2">{pct(c.share)}</td>
                            <td className="border-b border-line p-2"><Example slug={slug} w={c.example} /></td>
                          </tr>
                        ))}</tbody>
                      </table>
                    )}
                  </section>
                ))}
              </div>
            </div>

            <section className="grid gap-3" aria-labelledby="words">
              <h2 id="words" className="subtitle m-0">מילים שהמודל טועה בהן יותר מפעם אחת</h2>
              {rep.words.filter((w) => w.count > 1).length === 0 ? <p className="m-0 text-muted">אין מילה שחוזרת על עצמה בשגיאות.</p> : (
                <table className="num w-full max-w-[900px] border-collapse text-[17px]">
                  <thead><tr className="text-[15px] text-muted">{["המילה", "פעמים", "המודל קרא"].map((h) => <th key={h} className="border-b border-line p-2 text-start font-medium">{h}</th>)}</tr></thead>
                  <tbody>{rep.words.filter((w) => w.count > 1).map((w) => (
                    <tr key={w.word}>
                      <td className="border-b border-line p-2 font-text text-[20px]">{w.word}</td>
                      <td className="border-b border-line p-2">{w.count}</td>
                      <td className="border-b border-line p-2 font-text text-[20px] text-danger">{w.read_as.map((r) => r.text || "(השמיט)").join(" · ")}</td>
                    </tr>
                  ))}</tbody>
                </table>
              )}
            </section>

            <section className="grid gap-3" aria-labelledby="lines">
              <h2 id="lines" className="subtitle m-0">השורות, מהקשה לקלה</h2>
              <p className="eyebrow m-0">
                בכל שורה: למעלה הטקסט שאישרת, ובו מסומן מה שהמודל פספס. למטה מה שהמודל קרא, ובו מסומנת הטעות שלו. קו אדום: אות שחסרה או נוספה.
              </p>
              <Lines slug={slug} lines={rep.lines.filter((l) => l.errors > 0).slice(0, SHOWN_LINES)} />
              {rep.lines.filter((l) => l.errors > 0).length > SHOWN_LINES && (
                <details>
                  <summary className="link w-fit">עוד {rep.lines.filter((l) => l.errors > 0).length - SHOWN_LINES} שורות עם שגיאות</summary>
                  <div className="mt-3"><Lines slug={slug} lines={rep.lines.filter((l) => l.errors > 0).slice(SHOWN_LINES)} /></div>
                </details>
              )}
            </section>
          </>
        )}
      </main>
    </>
  );
}

function Lines({ slug, lines }: { slug: string; lines: Report["lines"] }) {
  return (
    <ol className="m-0 grid list-none gap-0 p-0">
      {lines.map((l) => (
        <li key={l.page + l.line_id} className="grid grid-cols-[132px_minmax(0,1fr)] gap-x-4 border-b border-line py-3 phone:grid-cols-1">
          <div className="grid content-start gap-0.5 text-[15px]">
            <Example slug={slug} w={l} />
            <span className="eyebrow num">{l.errors} שגיאות · {pct(l.cer)}</span>
          </div>
          <div className="grid gap-1 font-text text-[20px] leading-9 [overflow-wrap:anywhere]">
            <div><span className="eyebrow me-2 font-[family-name:var(--font-ui)]">נכון</span><Diff segs={l.segments} side="ref" /></div>
            <div><span className="eyebrow me-2 font-[family-name:var(--font-ui)]">המודל</span><Diff segs={l.segments} side="hyp" /></div>
          </div>
        </li>
      ))}
    </ol>
  );
}
