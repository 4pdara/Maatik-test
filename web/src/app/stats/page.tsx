import { calibratedName } from "@/lib/modelName";
import Link from "next/link";
import { ChevronDown } from "lucide-react";
import { FreshOnReturn } from "@/components/FreshOnReturn";
import { SignInAgain } from "@/components/SignInAgain";
import { AheadLink } from "@/components/AheadLink";
import { TopBar } from "@/components/TopBar";
import { currentUser } from "@/lib/auth-server";
import { engineJson } from "@/lib/engine-server";
import { canManageUsers } from "@/lib/roles";
import { DayChart, everyDay, type Day } from "./DayChart";

export const dynamic = "force-dynamic";

interface Training { slug: string; version: string; created_at: string; promoted: boolean; train_lines: number; cer_before: number | null; cer_after: number | null }
interface UserStats {
  user: string; display_name: string; role: string | null; active_minutes: number; days: number; logins: number;
  first_seen: string | null; last_seen: string | null; lines_approved: number; lines_corrected: number; lines_edited: number;
  lines_added: number; lines_deleted: number; lines_unapproved: number; pages: number; manuscripts: string[];
  trainings_started: number; pages_uploaded: number; approved_per_hour: number | null; trainings: Training[];
  per_day: Day[];
}

interface AssistantUse {
  month_usd: number; cap_usd: number; days: number;
  period: { requests: number; usd: number; failed: number; seconds_avg: number | null };
  by_user: Record<string, { requests: number; usd: number }>;
  by_manuscript: Record<string, { requests: number; usd: number; name?: string | null }>;
  months: { month: string; requests: number; usd: number }[];
  recent: { at: string; slug: string; page: number; by: string | null; usd: number; seconds: number | null; failed: boolean }[];
}

const PERIODS = [7, 30, 90] as const;
const SHOWN = 5;  // of a long list: the rest is summed up in one line
const pct = (v: number | null) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);
const usd = (v: number) => `${v.toFixed(2)}$`;
const hm = (min: number) => `${Math.floor(min / 60)}:${String(min % 60).padStart(2, "0")}`;
const when = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString("he-IL", { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Jerusalem" }) : "—";
const date = (iso: string) => new Date(iso).toLocaleDateString("he-IL", { day: "numeric", month: "numeric", timeZone: "Asia/Jerusalem" });

/** The period at a glance: three figures and one chart, then a line for each person and one for the AI.
 *  Everything else opens on a click (the owner, 23.12.2026: "very crowded, lots of lines and captions"). */
export default async function Stats({ searchParams }: { searchParams: Promise<{ days?: string }> }) {
  const user = await currentUser();
  if (!user) return <SignInAgain />;
  const days = PERIODS.includes(Number((await searchParams).days) as 7) ? Number((await searchParams).days) : 30;
  const asked = Date.now();
  let data: { users: UserStats[] } | null = null;
  let error: string | null = null;
  // The owner's assistant (Claude): only the owner uses it, so only the owner sees its cost.
  // Asked together with the statistics: each round to the engine crosses the ocean.
  const usage: Promise<AssistantUse | null> = canManageUsers(user.role)
    ? engineJson<AssistantUse>(`/v1/assistant/usage?days=${days}`, user.username).catch(() => null) : Promise.resolve(null);
  try { data = await engineJson(`/v1/stats?days=${days}`, user.username); } catch (e) { error = (e as Error).message; }
  const ai = await usage;
  const all = data?.users ?? [];
  const rows = all.filter((r) => r.last_seen).sort((a, b) => b.lines_approved - a.lines_approved || b.active_minutes - a.active_minutes);
  const idle = all.filter((r) => !r.last_seen);
  const minutes = rows.reduce((n, r) => n + r.active_minutes, 0);
  const lines = rows.reduce((n, r) => n + r.lines_approved, 0);
  const sum = new Map<string, Day>();
  for (const d of rows.flatMap((r) => r.per_day)) {
    const t = sum.get(d.day) ?? { day: d.day, minutes: 0, approved: 0 };
    sum.set(d.day, { day: d.day, minutes: t.minutes + d.minutes, approved: t.approved + d.approved });
  }
  const names = new Map(all.map((r) => [r.user, r.display_name]));
  const msName = (slug: string) => ai?.by_manuscript[slug]?.name || slug;
  const detail = (r: UserStats, alone: boolean) => <UserDetail r={r} days={days} now={asked} msName={msName} alone={alone} />;

  return (
    <>
      <TopBar user={user} />
      <FreshOnReturn id={`stats:${days}`} at={asked} />
      <main className="gutter max-w-[1180px] py-8 phone:py-5">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-x-6 gap-y-3 phone:mb-4">
          <h1 className="title m-0">סטטיסטיקה</h1>
          <nav className="flex gap-1.5" aria-label="תקופה">
            {PERIODS.map((p) => (
              <AheadLink key={p} href={`/stats?days=${p}`} aria-current={p === days ? "page" : undefined}
                    aria-pressed={p === days} className="pillchip no-underline">{p} ימים</AheadLink>
            ))}
          </nav>
        </div>
        {error && <p className="alert alert-danger">לא הצלחתי לקרוא את הסטטיסטיקה. נסה לרענן את הדף בעוד דקה. <span className="eyebrow block" dir="auto">{error}</span></p>}
        {!error && rows.length === 0 && (
          <p className="text-muted">אין עדיין פעילות ב-{days} הימים האחרונים. זמן העבודה נספר מרגע שעובדים בעורך.</p>
        )}

        {rows.length > 0 && (
          <section className="border border-line bg-surface p-6 phone:p-4" aria-label={`${days} הימים האחרונים`}>
            <dl className="m-0 mb-7 flex flex-wrap gap-x-14 gap-y-3 phone:mb-5 phone:justify-between phone:gap-x-4">
              <Figure name="שורות שאושרו" value={lines.toLocaleString("he-IL")} />
              <Figure name="שעות עבודה" value={hm(minutes)} />
              <Figure name="שורות לשעה" value={minutes >= 15 ? String(Math.round((60 * lines) / minutes)) : "—"} />
            </dl>
            <DayChart days={everyDay([...sum.values()], days, asked)} label="שורות שאושרו לפי יום" />
          </section>
        )}

        {rows.length === 1 && idle.length === 0 && <section className="mt-5 border border-line bg-surface p-6 phone:p-4">{detail(rows[0], true)}</section>}
        {(rows.length > 1 || (rows.length === 1 && idle.length > 0)) && (
          <section className="mt-9 phone:mt-7" aria-labelledby="people">
            <h2 id="people" className="subtitle m-0 mb-2.5">משתמשים</h2>
            <div className="border border-line bg-surface">
              <div className="stat-row border-b border-line py-2 text-[14px] text-muted phone:hidden" aria-hidden="true">
                <span>שם</span><span>שורות שאושרו</span><span>זמן עבודה</span><span>שורות לשעה</span><span>פעיל לאחרונה</span><span />
              </div>
              {rows.map((r) => (
                <details key={r.user} className="stat-fold">
                  <summary className="stat-row num">
                    <span className="font-medium">{r.display_name}</span>
                    <span data-k="שורות">{r.lines_approved.toLocaleString("he-IL")}</span>
                    <span data-k="שעות">{hm(r.active_minutes)}</span>
                    <span data-k="לשעה">{r.approved_per_hour != null ? Math.round(r.approved_per_hour) : "—"}</span>
                    <span className="text-muted phone:hidden">{when(r.last_seen)}</span>
                    <ChevronDown size={18} strokeWidth={1.5} aria-hidden="true" className="stat-chev" />
                  </summary>
                  <div className="px-5 pb-6 pt-2 phone:px-4 phone:pb-5">{detail(r, false)}</div>
                </details>
              ))}
              {idle.length > 0 && <p className="m-0 border-t border-line px-5 py-3 text-[15px] text-muted phone:px-4">בלי פעילות בתקופה: {idle.map((r) => r.display_name).join(", ")}</p>}
            </div>
          </section>
        )}

        {ai && <AiUse ai={ai} days={days} names={names} msName={msName} />}

        <details className="stat-help mt-8 text-[15px] text-muted">
          <summary>איך המספרים מחושבים?</summary>
          <p className="mb-0 mt-2 max-w-[70ch]">
            זמן עבודה נספר בעורך, דקה אחרי דקה, רק כשמקלידים או לוחצים בשתי הדקות האחרונות. &quot;תוקנו&quot; הן שורות
            שאושרו עם קריאה שונה מזו של המנוע. &quot;שורות לשעה&quot; מחושב כשיש לפחות רבע שעה של עבודה.
          </p>
        </details>
      </main>
    </>
  );
}

function Figure({ name, value }: { name: string; value: string }) {
  return (
    <div className="flex flex-col-reverse">
      <dt className="text-[15px] leading-6 text-muted phone:text-[14px]">{name}</dt>
      <dd className="num m-0 font-text text-[34px] font-medium leading-10 phone:text-[26px] phone:leading-8">{value}</dd>
    </div>
  );
}

/** Small facts side by side; a zero says nothing, so it is left out. */
function Facts({ of }: { of: [string, string | number | null][] }) {
  const shown = of.filter(([, v]) => v !== 0 && v !== null && v !== "");
  if (!shown.length) return null;
  return (
    <dl className="num m-0 flex flex-wrap gap-x-9 gap-y-2.5 phone:grid phone:grid-cols-3 phone:gap-x-3">
      {shown.map(([k, v]) => (
        <div key={k}><dt className="text-[14px] leading-5 text-muted">{k}</dt><dd className="m-0 text-[17px]">{typeof v === "number" ? v.toLocaleString("he-IL") : v}</dd></div>
      ))}
    </dl>
  );
}

function UserDetail({ r, days, now, msName, alone }: { r: UserStats; days: number; now: number; msName: (slug: string) => string; alone: boolean }) {
  // The engine sends every training there ever was; the screen speaks of the chosen days.
  const trainings = r.trainings.filter((t) => now - Date.parse(t.created_at) < days * 86_400_000).reverse();
  return (
    <div className="grid gap-6">
      <Facts of={[["ימי עבודה", r.days], ["עמודים", r.pages], ["שורות שתוקנו", r.lines_corrected], ["שורות שנוספו", r.lines_added],
        ["שורות שנמחקו", r.lines_deleted], ["עמודים שצולמו", r.pages_uploaded ?? 0]]} />
      {/* on a computer the row above says it already */}
      <p className={`m-0 -mt-3 text-[14px] text-muted ${alone ? "" : "desk:hidden"}`}>פעיל לאחרונה: <span className="num">{when(r.last_seen)}</span></p>
      {!alone && r.lines_approved > 0 && <DayChart low days={everyDay(r.per_day, days, now)} label={`שורות שאושרו לפי יום: ${r.display_name}`} />}
      {trainings.length > 0 && (
        <div>
          <h3 className="m-0 mb-1 text-[15px] font-medium">אימוני מודל</h3>
          <table className="stat-table num">
            <thead><tr><th>כתב יד</th><th>תאריך</th><th className="phone:hidden">שורות</th><th>שגיאות באותיות</th><th>תוצאה</th></tr></thead>
            <tbody>
              {trainings.slice(0, SHOWN).map((t) => (
                <tr key={t.slug + t.version}>
                  <td><Link href={`/m/${t.slug}`}>{msName(t.slug)}</Link><span className="block text-[14px] leading-5 text-muted">{calibratedName(t.version)}</span></td><td>{date(t.created_at)}</td><td className="phone:hidden">{t.train_lines.toLocaleString("he-IL")}</td>
                  <td><span className="phone:hidden">{pct(t.cer_before)} ← </span>{pct(t.cer_after)}</td>
                  <td className={t.promoted ? "text-[var(--approved)]" : "text-muted"}>{t.promoted ? "השתפר" : "בלי שיפור"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {trainings.length > SHOWN && <p className="m-0 mt-1.5 text-[14px] text-muted">ועוד {trainings.length - SHOWN} אימונים בתקופה.</p>}
        </div>
      )}
    </div>
  );
}

/** The assistant and the AI check: one line with what matters (the month against its cap), the rest on a click. */
function AiUse({ ai, days, names, msName }: { ai: AssistantUse; days: number; names: Map<string, string>; msName: (slug: string) => string }) {
  const full = ai.month_usd >= ai.cap_usd;
  const by = Object.entries(ai.by_manuscript).sort((a, b) => b[1].usd - a[1].usd);
  const rest = by.slice(SHOWN);
  const months = ai.months.filter((m) => m.requests > 0);
  const people = Object.entries(ai.by_user);
  const more = by.length > 0 || months.length > 0 || ai.recent.length > 0;
  const line = (
    <>
      <span className="font-medium">החודש</span>
      <span className="num"><bdi>{usd(ai.month_usd)}</bdi> <span className="text-muted">מתוך <bdi>{usd(ai.cap_usd)}</bdi></span></span>
      <span className="bar w-full" aria-hidden="true"><span style={{ width: `${Math.min(100, (100 * ai.month_usd) / ai.cap_usd)}%`, background: full ? "var(--danger)" : undefined }} /></span>
    </>
  );
  return (
    <section className="mt-9 phone:mt-7" aria-labelledby="ai-title">
      <h2 id="ai-title" className="subtitle m-0 mb-2.5">בינה מלאכותית</h2>
      {full && <p className="alert alert-danger mb-2.5">ההוצאה הגיעה לתקרה: העוזר עוצר עד תחילת החודש הבא.</p>}
      <div className="border border-line bg-surface">
        {!more ? <div className="ai-row">{line}</div> : (
          <details className="stat-fold">
            <summary className="ai-row">{line}<ChevronDown size={18} strokeWidth={1.5} aria-hidden="true" className="stat-chev" /></summary>
            <div className="grid gap-7 px-5 pb-6 pt-2 phone:px-4 phone:pb-5">
              <Facts of={[["שאלות", ai.period.requests], [`עלות ב-${days} ימים`, ai.period.requests ? usd(ai.period.usd) : null],
                ["לשאלה", ai.period.requests ? `${((100 * ai.period.usd) / ai.period.requests).toFixed(1)} סנט` : null],
                ["זמן תשובה", ai.period.seconds_avg != null ? `${Math.round(ai.period.seconds_avg)} שניות` : null], ["נכשלו", ai.period.failed]]} />
              <div className="grid items-start gap-x-12 gap-y-7 md:grid-cols-2">
                {by.length > 0 && (
                  <Costs title="כתב יד" rows={[
                    ...by.slice(0, SHOWN).map(([slug, v]) => ({ key: slug, name: <Link href={`/m/${slug}`}>{msName(slug)}</Link>, ...v })),
                    ...(rest.length ? [{ key: "+", name: `ועוד ${rest.length} כתבי יד`, requests: rest.reduce((n, [, v]) => n + v.requests, 0), usd: rest.reduce((n, [, v]) => n + v.usd, 0) }] : []),
                  ]} />
                )}
                <div className="grid gap-7">
                  {people.length > 1 && <Costs title="משתמש" rows={people.map(([u, v]) => ({ key: u, name: names.get(u) ?? u, ...v }))} />}
                  {months.length > 0 && <Costs title="חודש" rows={months.map((m) => ({ key: m.month, name: m.month.split("-").reverse().join("/"), requests: m.requests, usd: m.usd }))} />}
                </div>
              </div>
              {ai.recent.length > 0 && (
                <div>
                  <h3 className="m-0 mb-1 text-[15px] font-medium">השאלות האחרונות</h3>
                  <table className="stat-table num">
                    <tbody>
                      {ai.recent.slice(0, SHOWN).map((r, i) => (
                        <tr key={i}>
                          <td><Link href={`/m/${r.slug}/p/${r.page}`}>{msName(r.slug)}, עמוד {r.page}</Link></td>
                          <td className="text-muted">{when(r.at)}</td>
                          <td>{r.failed ? <span className="text-danger">נכשלה</span> : <bdi>{usd(r.usd ?? 0)}</bdi>}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </details>
        )}
      </div>
    </section>
  );
}

function Costs({ title, rows }: { title: string; rows: { key: string; name: React.ReactNode; requests: number; usd: number }[] }) {
  return (
    <table className="stat-table num">
      <thead><tr><th>{title}</th><th>שאלות</th><th>עלות</th></tr></thead>
      <tbody>{rows.map((r) => <tr key={r.key}><td>{r.name}</td><td>{r.requests}</td><td><bdi>{usd(r.usd)}</bdi></td></tr>)}</tbody>
    </table>
  );
}
