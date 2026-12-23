import Link from "next/link";
import { AheadLink, SameScreenLink } from "@/components/AheadLink";
import { KeepHome } from "@/components/KeepHome";
import { FreshOnReturn } from "@/components/FreshOnReturn";
import { SignInAgain } from "@/components/SignInAgain";
import { NewManuscript } from "@/components/NewManuscript";
import { TrainAll } from "@/components/TrainAll";
import { ContinueCard } from "@/components/ContinueCard";
import { TopBar } from "@/components/TopBar";
import { ManuscriptMenu } from "@/components/ManuscriptMenu";
import { MsViewSwitch } from "@/components/MsViewSwitch";
import { MS_VIEW_COOKIE, type MsView } from "@/lib/msview";
import { cookies } from "next/headers";
import { thumbUrl } from "@/lib/api";
import { engineJson } from "@/lib/engine-server";
import { currentUser } from "@/lib/auth-server";
import { canTrain } from "@/lib/roles";
import { BASE_NAME, calibratedName, layerName } from "@/lib/modelName";

export const dynamic = "force-dynamic";

/** What a card shows besides the name: the first page (its scan), and the lines approved.
 *  Comes with the list, in one request (engine: list_manuscripts with progress). Null while the
 *  engine is still summing up the manuscript's pages (right after an update). */
interface Progress { first: number | null; lines: number; approved: number; recognized: number; off_pages: number[] }
interface Row { slug: string; name: string | null; active_model: string | null; reads_with?: string; pages: number; numbering?: number; progress?: Progress | null }

function stateOf(p: Progress | null): { text: string; cls: string } | null {
  if (!p) return null;
  if (p.recognized === 0) return { text: "לא זוהה", cls: "chip border-dashed" };
  if (p.lines > 0 && p.approved === p.lines) return { text: "הוגה", cls: "chip chip-ok font-semibold" };
  return p.approved > 0 ? { text: "בהגהה", cls: "chip border-transparent bg-accent-tint text-ink" } : { text: "טרם הוגה", cls: "chip" };
}

/** Which model reads the manuscript: its own calibrated one, else the script type's, else the general one, else the base. */
function modelLabel(r: Row): string {
  if (r.active_model) return calibratedName(r.active_model);
  const [layer, version] = (r.reads_with ?? "").split(":");
  if (layer === "general" || layer.startsWith("script-")) return `${layerName(layer)} ${version}`;
  return BASE_NAME;
}

export default async function Home({ searchParams }: { searchParams: Promise<{ deleted?: string; new?: string; train?: string }> }) {
  const { deleted, new: openNew, train: openTrain } = await searchParams;
  const user = await currentUser();
  if (!user) return <SignInAgain />;
  const saved = (await cookies()).get(MS_VIEW_COOKIE)?.value;
  const view: MsView = saved === "rows" || saved === "list" ? saved : "cards";
  const asked = Date.now();
  let rows: Row[] = [];
  let error: string | null = null;
  try {
    rows = (await engineJson<Row[]>("/v1/manuscripts?progress=true")).filter((r) => !r.slug.startsWith("synthetic-"));
  } catch (e) {
    error = (e as Error).message;
  }
  return (
    <>
      {/* On a phone the screen's actions are under ⋮ (DESIGN.md); each opens its form here. */}
      <TopBar user={user} menu={<>
        <SameScreenLink href="/?new=1" className="btn">כתב יד חדש</SameScreenLink>
        {canTrain(user.role) && <SameScreenLink href="/?train=1" className="btn">שפר את כל המודלים</SameScreenLink>}
        <Link href="/quick" className="btn">תעתוק מהיר</Link>
      </>} />
      <FreshOnReturn id="home" at={error ? undefined : asked} keptNote="זו הרשימה מהפעם הקודמת. היא מתעדכנת עכשיו." />
      <KeepHome />
      <main className="gutter max-w-[1180px] py-8 phone:py-5">
        <ContinueCard />
        <div className="mb-6 flex flex-wrap items-center gap-4">
          <h1 className="title m-0 flex-1">כתבי היד</h1>
          <Link href="/quick" className="btn phone:hidden">תעתוק מהיר</Link>
          {canTrain(user.role) && <span className={openTrain ? "" : "phone:hidden"}><TrainAll startOpen={openTrain === "1"} /></span>}
          <span className={openNew ? "phone:w-full" : "phone:hidden"}><NewManuscript startOpen={openNew === "1"} /></span>
        </div>
        {deleted && (
          <p className="mb-4 border border-line bg-surface px-4 py-3" role="status">
            כתב היד <bdi className="font-medium">{deleted.slice(0, 120)}</bdi> נמחק מהשרת.
          </p>
        )}
        {error && (
          <p className="alert alert-danger">
            לא הצלחתי לקרוא את רשימת כתבי היד מהמנוע. נסה לרענן את הדף בעוד דקה. <span className="eyebrow block" dir="auto">{error}</span>
          </p>
        )}
        {!error && rows.length === 0 && (
          <p className="alert text-muted">אין עדיין כתבי יד. לוחצים על "כתב יד חדש" ומעלים את הסריקות.</p>
        )}
        {rows.length > 0 && (
          <div className="mb-2.5 flex items-center gap-3">
            <span className="eyebrow flex-1 font-semibold">כל כתבי היד · <span className="num">{rows.length}</span></span>
            <MsViewSwitch initial={view} listId="mslist" />
          </div>
        )}
        <ul className="mscards" id="mslist" data-view={view}>
          {rows.map((r) => {
            const p = r.progress ?? null;
            const st = stateOf(p);
            const share = p && p.lines ? Math.round((100 * p.approved) / p.lines) : 0;
            return (
              <li key={r.slug} className="mscard">
                <div className="mscard-scan" aria-hidden="true">
                  {p?.first != null && (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={thumbUrl(r.slug, p.first, r.numbering)} alt="" loading="lazy" />
                  )}
                </div>
                <div className="mscard-body">
                  <div className="mscard-head">
                    {/* The whole card opens the manuscript; the ⋮ sits above that link. */}
                    <AheadLink href={`/m/${r.slug}`} className="mscard-link font-text font-medium text-ink no-underline">{r.name ?? r.slug}</AheadLink>
                    <ManuscriptMenu slug={r.slug} name={r.name ?? r.slug} pages={r.pages} canSetPermission={canTrain(user.role)} />
                  </div>
                  <span className="mscard-meta eyebrow num">{r.pages === 1 ? "עמוד אחד" : `${r.pages} עמודים`} · {modelLabel(r)}</span>
                  {p && p.off_pages.length > 0 && (
                    <Link href={`/m/${r.slug}`} prefetch={false} className="mscard-alert relative z-[1] text-[15px] font-medium text-danger no-underline"
                          title="בעמודים האלה כמה שורות קיבלו טקסט של שורה אחרת: השיבוץ של התעתוק כנראה זז">
                      שיבוץ התעתוק חשוד {p.off_pages.length === 1 ? `בעמוד ${p.off_pages[0]}` : `ב-${p.off_pages.length} עמודים`}
                    </Link>
                  )}
                  {p && p.lines > 0 && (
                    <span className="mscard-bar bar bar-ok" aria-hidden="true"><span style={{ width: `${share}%` }} /></span>
                  )}
                  <span className="mscard-foot text-[15px] text-muted">
                    <span className="num">{p && p.lines > 0 ? `${p.approved} / ${p.lines} שורות` : ""}</span>
                    {st && <span className={st.cls}>{st.text}</span>}
                  </span>
                </div>
              </li>
            );
          })}
        </ul>
      </main>
    </>
  );
}
