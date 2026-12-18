import { engineFetch } from "@/lib/engine-server";
import { PasswordField } from "../login/PasswordField";

export const dynamic = "force-dynamic";

const ROLE: Record<string, string> = { admin: "מנהל", editor: "מגיה" };
const ERRORS: Record<string, string> = {
  mismatch: "שתי הסיסמאות לא זהות.",
  locked: "יותר מדי ניסיונות. נסה שוב בעוד רבע שעה.",
  engine: "אין כרגע חיבור למנוע. נסה שוב בעוד דקה.",
};

/** Sign up with an invite link the owner sent (/join?t=...). */
export default async function Join({ searchParams }: {
  searchParams: Promise<{ t?: string; error?: string; d?: string; u?: string; n?: string }>;
}) {
  const sp = await searchParams;
  const token = sp.t ?? "";
  let invite: { role: string; expires_at: string } | null = null;
  let problem: string | null = null;
  try {
    const r = await engineFetch("/v1/invites/check", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }),
    });
    if (r.ok) invite = await r.json();
    else problem = r.status === 410 ? "הקישור הזה כבר לא בתוקף: הוא שומש, פג תוקפו או בוטל. בקש קישור חדש ממי ששלח לך אותו." : ERRORS.engine;
  } catch { problem = ERRORS.engine; }

  return (
    <main className="gutter grid min-h-dvh place-items-center py-10">
      <div className="grid w-full max-w-[400px] gap-5">
        <div className="grid gap-1">
          <span className="font-text text-[26px] font-bold leading-8">מעתיק</span>
          <h1 className="title m-0">הרשמה</h1>
        </div>
        {problem && <p className="m-0 text-danger" role="alert">{problem}</p>}
        {invite && (
          <form method="post" action="/api/join" className="grid gap-5">
            <input type="hidden" name="t" value={token} />
            <p className="m-0">
              הוזמנת לעבוד בהגהה ובאימון כ<b>{ROLE[invite.role] ?? invite.role}</b>. בחר שם משתמש וסיסמה; איתם תיכנס מעכשיו.
              <span className="eyebrow"> הקישור בתוקף עד {new Date(invite.expires_at).toLocaleDateString("he-IL", { timeZone: "Asia/Jerusalem" })}, ופועל פעם אחת.</span>
            </p>
            <label className="grid gap-2">
              <span>שם לתצוגה (כך יופיע בסטטיסטיקה)</span>
              <input name="display_name" required maxLength={60} defaultValue={sp.n ?? ""} className="field text-[20px]" autoFocus />
            </label>
            <label className="grid gap-2">
              <span>שם משתמש (באנגלית, למשל yosef)</span>
              <input name="username" required pattern="[a-z0-9][a-z0-9._\-]{1,31}" defaultValue={sp.u ?? ""} autoComplete="username"
                     autoCapitalize="off" autoCorrect="off" spellCheck={false} dir="ltr" className="field text-[20px]" />
            </label>
            <PasswordField name="password" label="סיסמה (לפחות 10 תווים)" autoComplete="new-password" />
            <PasswordField name="password2" label="הסיסמה שוב" autoComplete="new-password" />
            {sp.error && <p className="m-0 text-danger" role="alert">{ERRORS[sp.error] || sp.d || "ההרשמה לא הצליחה."}</p>}
            <button className="btn btn-primary btn-big" type="submit">הירשם והיכנס</button>
          </form>
        )}
      </div>
    </main>
  );
}
