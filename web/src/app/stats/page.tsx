import Link from "next/link";
import { FreshOnReturn } from "@/components/FreshOnReturn";
import { SignInAgain } from "@/components/SignInAgain";
import { TopBar } from "@/components/TopBar";
import { currentUser } from "@/lib/auth-server";
import { engineJson } from "@/lib/engine-server";
import { canManageUsers } from "@/lib/roles";
import { calibratedName } from "@/lib/modelName";

export const dynamic = "force-dynamic";

interface Training { slug: string; version: string; created_at: string; promoted: boolean; train_lines: number; cer_before: number | null; cer_after: number | null }
interface UserStats {
  user: string; display_name: string; role: string | null; active_minutes: number; days: number; logins: number;
  first_seen: string | null; last_seen: string | null; lines_approved: number; lines_corrected: number; lines_edited: number;
  lines_added: number; lines_deleted: number; lines_unapproved: number; pages: number; manuscripts: string[];
  trainings_started: number; pages_uploaded: number; approved_per_hour: number | null; trainings: Training[];
  per_day: { day: string; minutes: number; approved: number }[];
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
const usd = (v: number) => `${v.toFixed(2)}$`;
const hm = (min: number) => `${Math.floor(min / 60)}:${String(min % 60).padStart(2, "0")}`;
const when = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString("he-IL", { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Jerusalem" }) : "—";
const pct = (v: number | null) => (v == null ? "—" : `${(v * 100).toFixed(2)}%`);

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
  const rows = data?.users ?? [];
  const ai = await usage;
  const names = new Map(rows.map((r) => [r.user, r.display_name]));
  const max = Math.max(1, ...rows.flatMap((r) => r.per_day.map((d) => d.minutes)));

  return (
    <>
      <TopBar user={user} />
      <FreshOnReturn id={`stats:${days}`} at={asked} />
      <main className="gutter py-8 phone:py-5">
        <div className="mb-6 flex flex-wrap items-baseline gap-x-6 gap-y-2">
          <h1 className="title m-0">סטטיסטיקה</h1>
          <span className="eyebrow">{canManageUsers(user.role) ? "כל המשתמשים" : "העבודה שלך"}</span>
          <span className="flex-1" />
          <nav className="flex gap-1" aria-label="תקופה">
            {PERIODS.map((p) => (
              <Link key={p} href={`/stats?days=${p}`} aria-current={p === days ? "page" : undefined}
                    aria-pressed={p === days} className="pillchip no-underline">{p} ימים</Link>
            ))}
          </nav>
        </div>
        {error && <p className="alert alert-danger">לא הצלחתי לקרוא את הסטטיסטיקה. נסה לרענן את הדף בעוד דקה. <span className="eyebrow block" dir="auto">{error}</span></p>}
        {!error && rows.length === 0 && (
          <p className="text-muted">אין עדיין פעילות ב-{days} הימים האחרונים. זמן העבודה נספר מרגע שעובדים בעורך.</p>
        )}

        {rows.length > 0 && (
          <div className="overflow-x-auto phone:overflow-visible">
            <table className="vtable num w-full min-w-[900px] border-collapse text-[17px] phone:min-w-0">
              <thead>
                <tr className="text-[15px] text-muted">
                  {["משתמש", "זמן עבודה", "ימים", "שורות שאושרו", "מתוכן תוקנו", "נוספו", "נמחקו", "עמודים", "עמודים שצולמו", "שורות לשעה", "אימונים", "פעיל לאחרונה"].map((h) => (
                    <th key={h} className="border-b border-line p-2 text-start font-medium">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.user} className="align-top">
                    <td data-k="משתמש" className="border-b border-line p-2">
                      <div className="font-medium">{r.display_name}</div>
                      <div className="eyebrow"><bdi>{r.user}</bdi></div>
                    </td>
                    <td data-k="זמן עבודה" className="border-b border-line p-2">{hm(r.active_minutes)}</td>
                    <td data-k="ימים" className="border-b border-line p-2">{r.days}</td>
                    <td data-k="שורות שאושרו" className="border-b border-line p-2">{r.lines_approved}</td>
                    <td data-k="מתוכן תוקנו" className="border-b border-line p-2">{r.lines_corrected}</td>
                    <td data-k="נוספו" className="border-b border-line p-2">{r.lines_added}</td>
                    <td data-k="נמחקו" className="border-b border-line p-2">{r.lines_deleted}</td>
                    <td data-k="עמודים" className="border-b border-line p-2">{r.pages}</td>
                    <td data-k="עמודים שצולמו" className="border-b border-line p-2">{r.pages_uploaded ?? 0}</td>
                    <td data-k="שורות לשעה" className="border-b border-line p-2">{r.approved_per_hour ?? "—"}</td>
                    <td data-k="אימונים" className="border-b border-line p-2">{r.trainings_started}</td>
                    <td data-k="פעיל לאחרונה" className="border-b border-line p-2 text-[15px]">{when(r.last_seen)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="mt-8 grid gap-8">
          {rows.map((r) => (
            <section key={r.user} className="grid gap-3" aria-label={`פירוט ${r.display_name}`}>
              <h2 className="subtitle m-0">{r.display_name}</h2>
              {r.per_day.length > 0 && (
                <div className="grid gap-1">
                  <span className="eyebrow">זמן עבודה ושורות שאושרו, לפי יום</span>
                  {r.per_day.map((d) => (
                    <div key={d.day} className="num grid grid-cols-[88px_minmax(0,1fr)_120px] items-center gap-3 text-[15px]">
                      <span className="text-muted">{new Date(d.day).toLocaleDateString("he-IL", { day: "numeric", month: "numeric" })}</span>
                      <span className="h-3 bg-line" aria-hidden><span className="block h-3 bg-accent" style={{ width: `${(d.minutes / max) * 100}%` }} /></span>
                      <span>{hm(d.minutes)} · {d.approved} שורות</span>
                    </div>
                  ))}
                </div>
              )}
              {r.trainings.length > 0 && (
                <div className="grid gap-1">
                  <span className="eyebrow">אימונים שהתחיל</span>
                  {r.trainings.map((t) => (
                    <div key={t.slug + t.version} className="num text-[15px]">
                      {t.slug} {calibratedName(t.version)} · {when(t.created_at)} · {t.train_lines} שורות · שגיאות באותיות {pct(t.cer_before)} ← {pct(t.cer_after)} ·{" "}
                      {t.promoted ? <b>הוחלף לפעיל</b> : "לא שיפר, לא הוחלף"}
                    </div>
                  ))}
                </div>
              )}
              {r.per_day.length === 0 && r.trainings.length === 0 && <span className="eyebrow">אין פירוט לתקופה הזאת.</span>}
            </section>
          ))}
        </div>
        {ai && (
          <section className="mt-10 grid gap-4 border-t border-line pt-6" aria-labelledby="ai-title">
            <h2 id="ai-title" className="subtitle m-0">העוזר והבדיקה (בינה מלאכותית)</h2>
            <div className="grid gap-4 md:grid-cols-3">
              <div className="grid gap-2 border border-line bg-surface p-4">
                <span className="eyebrow">החודש</span>
                <span className="num font-text text-[30px] leading-9 phone:text-[22px] phone:leading-7">{usd(ai.month_usd)} <span className="text-[15px] text-muted">מתוך {usd(ai.cap_usd)}</span></span>
                <span className="bar" aria-hidden="true">
                  <span className={`block h-full ${ai.month_usd >= ai.cap_usd ? "bg-danger" : "bg-accent"}`} style={{ width: `${Math.min(100, (100 * ai.month_usd) / ai.cap_usd)}%` }} />
                </span>
                {ai.month_usd >= ai.cap_usd && <span className="text-[15px] text-danger">הגיע לתקרה: העוזר עוצר עד תחילת החודש הבא.</span>}
              </div>
              <div className="grid gap-1 border border-line bg-surface p-4">
                <span className="eyebrow">ב-{days} הימים האחרונים</span>
                <span className="num font-text text-[30px] leading-9 phone:text-[22px] phone:leading-7">{ai.period.requests} שאלות</span>
                <span className="num text-[15px] text-muted">
                  {usd(ai.period.usd)}{ai.period.requests ? ` · ${((100 * ai.period.usd) / ai.period.requests).toFixed(1)} סנט לשאלה` : ""}
                  {ai.period.seconds_avg != null ? ` · ${Math.round(ai.period.seconds_avg)} שניות בממוצע` : ""}
                  {ai.period.failed ? ` · ${ai.period.failed} נכשלו` : ""}
                </span>
              </div>
              <div className="grid gap-1 border border-line bg-surface p-4">
                <span className="eyebrow">לפי חודש</span>
                {ai.months.filter((m) => m.requests > 0).length === 0 && <span className="text-[15px] text-muted">עוד לא היה שימוש.</span>}
                {ai.months.filter((m) => m.requests > 0).map((m) => (
                  <span key={m.month} className="num text-[15px]">{m.month.split("-").reverse().join("/")} · {m.requests} שאלות · {usd(m.usd)}</span>
                ))}
              </div>
            </div>
            {ai.period.requests > 0 && (
              <div className="grid gap-4 md:grid-cols-2">
                <div className="grid gap-1">
                  <span className="eyebrow">לפי כתב יד</span>
                  {Object.entries(ai.by_manuscript).sort((a, b) => b[1].usd - a[1].usd).map(([slug, v]) => (
                    <span key={slug} className="num text-[15px]"><Link href={`/m/${slug}`}>{v.name || slug}</Link> · {v.requests} שאלות · {usd(v.usd)}</span>
                  ))}
                </div>
                <div className="grid gap-1">
                  <span className="eyebrow">לפי משתמש</span>
                  {Object.entries(ai.by_user).map(([u, v]) => (
                    <span key={u} className="num text-[15px]">{names.get(u) ?? u} · {v.requests} שאלות · {usd(v.usd)}</span>
                  ))}
                </div>
              </div>
            )}
            {ai.recent.length > 0 && (
              <div className="grid gap-1">
                <span className="eyebrow">השאלות האחרונות</span>
                {ai.recent.map((r, i) => (
                  <span key={i} className="num text-[15px]">
                    {when(r.at)} · <Link href={`/m/${r.slug}/p/${r.page}`}>{ai!.by_manuscript[r.slug]?.name || r.slug}, עמוד {r.page}</Link>
                    {" · "}{usd(r.usd ?? 0)}{r.failed ? <span className="text-danger"> · נכשלה</span> : null}
                  </span>
                ))}
              </div>
            )}
          </section>
        )}
        <p className="eyebrow mt-8 max-w-[70ch]">
          זמן עבודה נספר בעורך, דקה אחרי דקה, רק כשמקלידים או לוחצים בשתי הדקות האחרונות. "מתוכן תוקנו" הן שורות
          שאושרו עם קריאה שונה מזו של המנוע. "שורות לשעה" מחושב כשיש לפחות רבע שעה של עבודה.
        </p>
      </main>
    </>
  );
}
