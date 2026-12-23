import { FreshOnReturn } from "@/components/FreshOnReturn";
import { SignInAgain } from "@/components/SignInAgain";
import { SharedModels, type SharedSummary } from "@/components/SharedModels";
import { TopBar } from "@/components/TopBar";
import { currentUser } from "@/lib/auth-server";
import { engineJson } from "@/lib/engine-server";
import { canTrain } from "@/lib/roles";

export const dynamic = "force-dynamic";

export default async function Models() {
  const user = await currentUser();
  if (!user) return <SignInAgain />;
  if (!canTrain(user.role)) {
    return (<><TopBar user={user} back="/more" title="המודלים" /><main className="gutter py-10"><p>רק מנהל יכול לראות ולאמן את המודלים המשותפים.</p></main></>);
  }
  const asked = Date.now();
  let data: SharedSummary | null = null;
  let error: string | null = null;
  try { data = await engineJson<SharedSummary>("/v1/shared-models", user.username); } catch (e) { error = (e as Error).message; }
  return (
    <>
      <TopBar user={user} back="/more" title="המודלים" />
      <FreshOnReturn id="models" at={error ? undefined : asked} next={["/more"]} />
      <main className="gutter max-w-[1100px] py-8 phone:py-5">
        <h1 className="title phone:hidden mb-2">המודלים של מעתיק</h1>
        <p className="mb-6 max-w-[75ch] text-muted">
          Maatik הוא המודל הכללי: הוא לומד מכל כתבי היד שיש להם הרשאת אימון, ומודל של סוג כתב לומד רק מכתבי יד מאותו סוג. כל גרסה
          נמדדת על כתב יד שלם שלא נכנס לאימון, ונכנסת לשימוש רק אם היא קוראת אותו טוב יותר. כתב יד בלי מודל משלו
          נקרא במודל של סוג הכתב שלו, ואם אין, במודל הכללי.
        </p>
        <section className="mb-8 max-w-[75ch] border border-line bg-surface p-4" aria-label="איך משתמשים">
          <h2 className="subtitle m-0 mb-2">איך משתמשים</h2>
          <ol className="m-0 grid gap-1.5 ps-5">
            <li><strong>מסמנים כתב יד אחד "בצד".</strong> הוא המבחן: הגרסה החדשה לא לומדת ממנו, ובסוף בודקים כמה טוב היא קוראת אותו.
              היא לומדת מ<strong>כל שאר</strong> כתבי היד שיש להם הרשאה.</li>
            <li><strong>לוחצים "אמן גרסה חדשה".</strong> האימון רץ ברקע (כחצי שעה), והעלות המשוערת כתובה מעל הכפתור.</li>
            <li><strong>בסוף רואים בטבלה "לפני" ו"אחרי"</strong> על כתב היד שבצד. אם "אחרי" נמוך יותר (פחות שגיאות), הגרסה נכנסת לשימוש לבד.
              אם לא, הקודמת נשארת.</li>
          </ol>
          <p className="m-0 mt-2 text-muted">
            כדאי להשאיר את אותו כתב יד בצד בכל פעם (עד עכשיו: מהרחט), כדי שאפשר יהיה להשוות בין הגרסאות. זה לא אומר שהמודל לומד רק
            ממנו: להפך, ממנו הוא לא לומד, ומכל השאר כן. "שפר את המודל" שבתוך כל כתב יד הוא דבר אחר: מודל שמכיר רק את הכתב של אותו
            כתב יד, ונבנה על בסיס המודל הכללי.
          </p>
        </section>
        <p className="mb-6 max-w-[75ch] text-[14px] text-muted">
          כל המודלים מאומנים אצלנו מנקודת התחלה פתוחה: PP-OCRv6 בפורמט Kraken, ברישיון Apache-2.0.
          כל גרסה חדשה מקבלת את המספר הבא: אחרי <span dir="ltr">Maatik v6</span> תבוא <span dir="ltr">Maatik v7</span>. מודל שמכויל לכתב יד מסוים נקרא "כיול", עם מספר משלו.
        </p>
        {error ? <p className="alert alert-danger">לא הצלחתי לקרוא את המודלים. נסה לרענן את הדף בעוד דקה. <span className="eyebrow block" dir="auto">{error}</span></p>
               : data && <SharedModels data={data} />}
      </main>
    </>
  );
}
