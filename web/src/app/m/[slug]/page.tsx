import { notFound } from "next/navigation";
import Link from "next/link";
import { FreshOnReturn } from "@/components/FreshOnReturn";
import { SignInAgain } from "@/components/SignInAgain";
import { TopBar } from "@/components/TopBar";
import { ManuscriptActions } from "@/components/ManuscriptActions";
import { SCRIPT_TYPES } from "@/lib/labels";
import { DoubtRun } from "@/components/DoubtRun";
import { PageGrid } from "@/components/PageGrid";
import { currentUser } from "@/lib/auth-server";
import { canRunCostly } from "@/lib/roles";
import { SCREEN_WAIT_MS, engineFetch, engineJson } from "@/lib/engine-server";
import type { Manuscript, Models, PageSummary } from "@/lib/types";
import type { ImportReport } from "@/components/TranscriptionImport";
import { calibratedName } from "@/lib/modelName";

const pct = (v: number | null | undefined) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);

async function optional<T>(path: string): Promise<T | null> {
  try { const r = await engineFetch(path, { signal: AbortSignal.timeout(SCREEN_WAIT_MS) }); return r.ok ? ((await r.json()) as T) : null; } catch { return null; }
}

export const dynamic = "force-dynamic";


export default async function ManuscriptPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  // Only a real slug reaches the engine (security review, 15.12.2026).
  if (!/^[a-z0-9][a-z0-9-]{0,63}$/.test(slug)) notFound();
  const user = await currentUser();
  if (!user) return <SignInAgain />;
  const asked = Date.now();
  // All asked together: each round to the engine crosses the ocean (22.12.2026).
  const rest = Promise.all([
    optional<ImportReport>(`/v1/manuscripts/${slug}/transcription`),
    optional<Models>(`/v1/manuscripts/${slug}/models`),
    optional<{ words: number; wrong: number; wrong_marked: number; marked: number; high: number; high_wrong: number; pages_with_marks: number }>(`/v1/manuscripts/${slug}/doubt-stats`),
  ]);
  let ms: Manuscript, pages: PageSummary[];
  try {
    [ms, pages] = await Promise.all([
      engineJson<Manuscript>(`/v1/manuscripts/${slug}`),
      engineJson<PageSummary[]>(`/v1/manuscripts/${slug}/pages`),
    ]);
  } catch (e) {
    return (
      <>
        <TopBar />
        <main className="gutter py-10"><p className="alert alert-danger">לא הצלחתי לטעון את כתב היד. נסה לרענן את הדף בעוד דקה. <span className="eyebrow block" dir="auto">{(e as Error).message}</span></p></main>
      </>
    );
  }
  const [imported, models, doubtStats] = await rest;
  const active = models?.versions.find((v) => v.version === models.active_model) ?? null;
  const total = pages.reduce((a, p) => a + p.lines, 0);
  const approved = pages.reduce((a, p) => a + p.approved, 0);
  const unrecognized = pages.filter((p) => !p.recognized).length;

  const proofread = pages.filter((p) => p.recognized && p.lines > 0 && p.approved === p.lines).length;
  // Where to go on: the first recognised page that still has lines to proofread.
  const next = pages.find((p) => p.recognized && p.lines > 0 && p.approved < p.lines) ?? null;
  const share = total ? approved / total : 0;

  return (
    <>
      <TopBar user={user} crumbs={<Link href="/" className="text-muted">כתבי היד</Link>} back="/" title={ms.name ?? slug}
              subtitle={`${pages.length} עמודים · אושרו ${approved} מתוך ${total} שורות`}
              menu={<>
                <ManuscriptActions slug={slug} unrecognized={unrecognized} canAiAll={canRunCostly(user.role)} />
                <a className="btn" href={`/m/${slug}/errors`}>איפה המודל טועה, אות אחרי אות</a>
                <a className="btn" href={`/m/${slug}/learning`}>מה ה-AI למד על כתב היד</a>
                {canRunCostly(user.role) && <DoubtRun slug={slug} pages={pages.filter((p) => p.recognized).length} />}
              </>} />
      <FreshOnReturn id={`ms:${slug}`} at={asked} next={[...(next ? [`/m/${slug}/p/${next.page}`] : []), "/"]} />
      <main className="gutter grid gap-6 py-8 phone:py-5">
        <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
          <div className="grid gap-1">
            <h1 className="title m-0 phone:hidden">{ms.name ?? slug}</h1>
            <p className="eyebrow num m-0 phone:hidden">
              {pages.length} עמודים
              {ms.script_type ? ` · כתב ${SCRIPT_TYPES[ms.script_type] ?? ms.script_type}` : ""}
              {" · "}{ms.active_model ? `מזהה עם המודל המכויל של כתב היד (${ms.active_model})` : "מזהה עם המודל המשותף הטוב ביותר לסוג הכתב"}
            </p>
          </div>
          {next && (
            <Link href={`/m/${slug}/p/${next.page}`} className="btn btn-primary phone:w-full">
              המשך הגהה בעמוד <span className="num">{next.page}</span>
            </Link>
          )}
        </header>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 phone:hidden">
          <ManuscriptActions slug={slug} unrecognized={unrecognized} canAiAll={canRunCostly(user.role)} />
        </div>

        <section className="grid grid-cols-3 gap-3 phone:gap-2" aria-label="סיכום">
          <div className="grid content-start gap-1 border border-line bg-surface px-4 py-3.5 phone:px-2.5 phone:py-2.5">
            <span className="eyebrow phone:text-[14px] phone:leading-5">שורות מאושרות</span>
            <span className="num font-text text-[30px] leading-9 phone:text-[22px] phone:leading-7">{approved} <span className="font-ui text-[15px] text-muted phone:text-[14px]">מתוך {total}</span></span>
            <span className="bar bar-ok mt-1" aria-hidden="true"><span style={{ width: `${Math.round(share * 100)}%` }} /></span>
            <span className="eyebrow phone:hidden num">{proofread} מתוך {pages.filter((p) => p.recognized).length} עמודים הוגהו עד הסוף</span>
          </div>
          <div className="grid content-start gap-1 border border-line bg-surface px-4 py-3.5 phone:px-2.5 phone:py-2.5">
            <span className="eyebrow phone:text-[14px] phone:leading-5">שגיאות באותיות<span className="phone:hidden">, בעמודי הבדיקה</span></span>
            {active?.after ? (
              <>
                <span className="num font-text text-[30px] leading-9 phone:text-[22px] phone:leading-7">{pct(active.after.cer)}</span>
                <span className="eyebrow phone:hidden num">
                  {calibratedName(active.version)}, {active.after.lines} שורות שהמודל לא ראה באימון · לפני האימון {pct(active.before.cer)}
                </span>
              </>
            ) : imported?.model_alone ? (
              <>
                <span className="num font-text text-[30px] leading-9 phone:text-[22px] phone:leading-7">{pct(imported.model_alone.cer)}</span>
                <span className="eyebrow phone:hidden num">המודל לבד, לפני התעתוק שהעלית · {imported.model_alone.lines} שורות</span>
              </>
            ) : (
              <><span className="num font-text text-[30px] leading-9 text-muted phone:text-[22px] phone:leading-7">—</span><span className="eyebrow phone:hidden">עוד אין מדידה: אשר שורות בעמודי האימון ולחץ "שפר את המודל".</span></>
            )}
            <a className="link w-fit text-[15px] phone:hidden" href={`/m/${slug}/errors`}>איפה המודל טועה, אות אחרי אות</a>
            <a className="link w-fit text-[15px] phone:hidden" href={`/m/${slug}/learning`}>מה ה-AI למד על כתב היד</a>
          </div>
          <div className="grid content-start gap-1 border border-line bg-surface px-4 py-3.5 phone:px-2.5 phone:py-2.5">
            <span className="eyebrow phone:text-[14px] phone:leading-5">סימון ספק</span>
            {doubtStats && doubtStats.wrong > 0 ? (
              <>
                <span className="num font-text text-[30px] leading-9 phone:text-[22px] phone:leading-7">{Math.round((100 * doubtStats.wrong_marked) / doubtStats.wrong)}%</span>
                <span className="eyebrow phone:hidden num">
                  מהמילים שהמנוע טעה בהן בשורות שאישרת ({doubtStats.wrong_marked} מתוך {doubtStats.wrong}) היו מסומנות · סומנו {Math.round((100 * doubtStats.marked) / Math.max(1, doubtStats.words))}% מהמילים
                </span>
              </>
            ) : (
              <>
              <span className="num font-text text-[30px] leading-9 text-muted phone:text-[22px] phone:leading-7">—</span>
              <span className="eyebrow phone:hidden num">
                {doubtStats && doubtStats.pages_with_marks > 0
                  ? `סומנו ${doubtStats.pages_with_marks} מתוך ${pages.filter((p) => p.recognized).length} עמודים. עוד אין שורות מאושרות למדוד בהן.`
                  : "עוד לא סומנו מילים מסופקות בכתב היד הזה."}
              </span>
              </>
            )}
            {canRunCostly(user.role) && <span className="phone:hidden"><DoubtRun slug={slug} pages={pages.filter((p) => p.recognized).length} /></span>}
          </div>
        </section>

        <PageGrid slug={slug} pages={pages} numbering={ms.numbering ?? 0} />
      </main>
    </>
  );
}
