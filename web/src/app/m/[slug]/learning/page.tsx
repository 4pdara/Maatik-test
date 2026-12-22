import { notFound } from "next/navigation";
import Link from "next/link";
import { SignInAgain } from "@/components/SignInAgain";
import { TopBar } from "@/components/TopBar";
import { currentUser } from "@/lib/auth-server";
import type { Learning } from "@/lib/api";
import { engineJson } from "@/lib/engine-server";

export const dynamic = "force-dynamic";

const KINDS: Record<string, string> = {
  split: "הפרדת מילים מחוברות", join: "איחוד מילה מפוצלת", quotes: "גרשיים או גרש", final: "אות סופית",
  letter: "חילוף אות דומה", missing: "אות חסרה", extra: "אות מיותרת", word: "מילה שנקראה לא נכון",
};

function Section({ id, title, intro, empty, children }: {
  id: string; title: string; intro: string; empty: string | null; children: React.ReactNode;
}) {
  return (
    <section className="grid gap-3" aria-labelledby={id}>
      <h2 id={id} className="subtitle m-0">{title}</h2>
      <p className="m-0 max-w-[760px] text-[15px] text-muted">{intro}</p>
      {empty ? <p className="eyebrow m-0">{empty}</p> : children}
    </section>
  );
}

/** What the AI check learns about one manuscript (engine/maatik_engine/learning.py), test site:
 *  the three lists that go into every AI check of its pages, built again after every approval. */
export default async function LearningPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  if (!/^[a-z0-9][a-z0-9-]{0,63}$/.test(slug)) notFound();
  const user = await currentUser();
  if (!user) return <SignInAgain />;
  let d: Learning | null = null;
  let error: string | null = null;
  try {
    d = await engineJson<Learning>(`/v1/manuscripts/${slug}/learning`);
  } catch (e) {
    error = (e as Error).message;
  }
  const name = d?.name ?? slug;
  const when = d?.updated_at
    ? new Date(d.updated_at).toLocaleString("he-IL", { day: "numeric", month: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Jerusalem" })
    : "";
  const decisions = d ? Object.entries(d.decisions).filter(([, c]) => c.right + c.harmful > 0) : [];

  return (
    <>
      <TopBar user={user} crumbs={<><Link href={`/m/${slug}`} className="font-medium text-ink">{name}</Link><span>מה ה-AI למד</span></>}
              back={`/m/${slug}`} title="מה ה-AI למד" subtitle={name} />
      <main className="gutter grid gap-10 py-8">
        <header className="grid gap-3">
          <h1 className="title m-0 phone:hidden">מה ה-AI למד על כתב היד הזה</h1>
          <p className="m-0 max-w-[760px]">
            בכל פעם ששומרים עמוד עם שורות מאושרות, או מחליטים על תיקונים בבדיקת AI, שלוש הרשימות כאן נבנות מחדש.
            בדיקת ה-AI של כל עמוד בכתב היד מקבלת אותן יחד עם הכללים הכלליים שלך, ואחרי התשובה בדיקות בקוד עוצרות תיקונים מסוכנים ומציגות אותם כספקות.
          </p>
          {error && <p className="alert alert-danger">{error}</p>}
          {d && (
            <p className="eyebrow m-0 num">
              עודכן {when} · {d.approved_lines} שורות מאושרות · {d.compared_lines} מהן עם קריאת המנוע להשוואה · {d.reviews} בדיקות AI שמורות · {d.vocab_words} מילים במילון שלו
            </p>
          )}
          {d && <p className="eyebrow m-0">הבודק: {d.model}</p>}
        </header>

        {d && (
          <>
            <Section id="engine" title="1. הטעויות של המנוע בכתב היד הזה"
                     intro="מה שהמנוע קרא מול מה שאישרת באותה שורה. ה-AI מקבל את הרשימה כדי לדעת איפה לחפש."
                     empty={d.engine_mistakes.letters.length || d.engine_mistakes.words.length ? null : "עוד אין: צריך שורות מאושרות שהמנוע קרא."}>
              <div className="grid gap-6 md:grid-cols-2">
                <div>
                  <h3 className="m-0 mb-2 text-[15px] font-medium">אותיות שהתחלפו</h3>
                  <table className="rv-table w-full border-collapse text-[15px]">
                    <thead><tr className="text-[13px] text-muted"><th>המנוע קרא</th><th>בכתב היד</th><th>טעה / קרא כך</th></tr></thead>
                    <tbody>
                      {d.engine_mistakes.letters.map(([a, b, n, seen]) => (
                        <tr key={`${a}-${b}`}><td className="font-text text-[20px]"><bdi>{a}</bdi></td><td className="font-text text-[20px]"><bdi>{b}</bdi></td><td className="num">{n}{seen ? ` / ${seen}` : ""}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div>
                  <h3 className="m-0 mb-2 text-[15px] font-medium">מילים שנקראו אחרת</h3>
                  <table className="rv-table w-full border-collapse text-[15px]">
                    <thead><tr className="text-[13px] text-muted"><th>המנוע קרא</th><th>בכתב היד</th><th>טעה / קרא כך</th></tr></thead>
                    <tbody>
                      {d.engine_mistakes.words.map(([a, b, n, seen]) => (
                        <tr key={`${a}-${b}`}><td className="font-text text-[18px]"><bdi>{a}</bdi></td><td className="font-text text-[18px]"><bdi>{b}</bdi></td><td className="num">{n}{seen ? ` / ${seen}` : ""}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </Section>

            <Section id="gloss" title="2. מילון של כתב היד"
                     intro="ראשי תיבות, שמות ומילים שחוזרים בטקסט המאושר, בצורה שבה הם כתובים. בכללי v1 ה-AI מקבל ראשי תיבות ומילים חוזרות; בכללי v2 רק ראשי תיבות ושמות, כראיה ולא כהוראה."
                     empty={d.glossary.abbreviations.length || d.glossary.words.length ? null : "עוד אין: צריך שורות מאושרות."}>
              {d.glossary.abbreviations.length > 0 && (
                <div className="grid gap-1">
                  <h3 className="m-0 text-[15px] font-medium">ראשי תיבות</h3>
                  <p className="m-0 flex flex-wrap gap-2">
                    {d.glossary.abbreviations.map(([t, n]) => <span key={t} className="chip"><bdi className="font-text text-[18px] text-ink">{t}</bdi> <span className="num">{n}</span></span>)}
                  </p>
                </div>
              )}
              {(d.glossary.names?.length ?? 0) > 0 && (
                <div className="grid gap-1">
                  <h3 className="m-0 text-[15px] font-medium">שמות (המילה אחרי ר׳, מוהר״ר, הרב...)</h3>
                  <p className="m-0 flex flex-wrap gap-2">
                    {d.glossary.names!.map(([t, n]) => <span key={t} className="chip"><bdi className="font-text text-[18px] text-ink">{t}</bdi> <span className="num">{n}</span></span>)}
                  </p>
                </div>
              )}
              {d.glossary.words.length > 0 && (
                <div className="grid gap-1">
                  <h3 className="m-0 text-[15px] font-medium">מילים שחוזרות</h3>
                  <p className="m-0 flex flex-wrap gap-2">
                    {d.glossary.words.map(([t, n]) => <span key={t} className="chip"><bdi className="font-text text-[18px] text-ink">{t}</bdi> <span className="num">{n}</span></span>)}
                  </p>
                </div>
              )}
            </Section>

            <Section id="own" title="3. הטעויות של ה-AI עצמו"
                     intro="תיקונים מבדיקות AI קודמות של אותו מודל שדחית, או ששורה שאישרת אחר כך מראה שהיו שגויים. ה-AI מקבל אותם כדי לא לחזור עליהם. תיקונים של מודל אחר לא נכנסים."
                     empty={d.own_mistakes.length ? null : "עוד אין: הן יופיעו אחרי בדיקות AI ודחייה של תיקונים, או אישור של השורות שנבדקו."}>
              <table className="rv-table w-full border-collapse text-[15px]">
                <thead><tr className="text-[13px] text-muted"><th>ה-AI שינה</th><th>ל</th><th>למה זו טעות</th><th>השורה המאושרת</th></tr></thead>
                <tbody>
                  {d.own_mistakes.map((o, i) => (
                    <tr key={i}>
                      <td className="font-text text-[18px]"><bdi>{o.from}</bdi></td>
                      <td className="font-text text-[18px] line-through"><bdi>{o.to}</bdi></td>
                      <td className="text-[14px] text-muted">{o.why}</td>
                      <td className="font-text text-[17px]"><bdi>{o.approved || "—"}</bdi></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Section>

            <Section id="gates" title="בדיקות בקוד אחרי התשובה"
                     intro={`כל תיקון שעובר אחת מהבדיקות האלה לא נעלם, אלא מוצג בבדיקת העמוד כספק עם הסיבה: ה-AI עצמו לא בטוח; המילה שהוא מחליף מופיעה בשורה יותר מפעם אחת; שינוי של יותר מחצי האותיות; מספר או מראה מקום; מילה שכבר אושרה בכתב היד הופכת למילה שלא; סוג תיקון שנדחה כאן יותר משליש מהפעמים (לפחות 5 החלטות); והמנוע מוצא שהטקסט המתוקן לא מתאים לתמונה (סף ${d.score_over}, מסומן מראש).`}
                     empty={null}>
              {decisions.length > 0 ? (
                <table className="rv-table w-fit border-collapse text-[15px]">
                  <thead><tr className="text-[13px] text-muted"><th>סוג תיקון</th><th>אושרו</th><th>נדחו או התבררו כשגויים</th><th></th></tr></thead>
                  <tbody>
                    {decisions.map(([k, c]) => (
                      <tr key={k}>
                        <td>{KINDS[k] ?? k}</td><td className="num">{c.right}</td><td className="num">{c.harmful}</td>
                        <td className="text-[14px]">{d!.kinds_off.includes(k) ? <span className="chip chip-test">מוצג רק כספק</span> : null}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <p className="eyebrow m-0">עוד אין החלטות על תיקוני AI בכתב היד הזה.</p>}
            </Section>
          </>
        )}
      </main>
    </>
  );
}
