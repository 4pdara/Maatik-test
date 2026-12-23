import { BookOpen, ChevronLeft, Cpu, FlaskConical, LogOut, UserRound, Users } from "lucide-react";
import { AheadLink } from "@/components/AheadLink";
import { SignInAgain } from "@/components/SignInAgain";
import { TopBar } from "@/components/TopBar";
import { currentUser } from "@/lib/auth-server";
import { canManageUsers, canTrain } from "@/lib/roles";

export const dynamic = "force-dynamic";

const ICON = { size: 22, strokeWidth: 1.5, "aria-hidden": true } as const;

/** "More" in the phone's bottom bar: who is logged in, and the screens that are not tabs. */
export default async function More() {
  const user = await currentUser();
  if (!user) return <SignInAgain />;
  const row = (href: string, icon: React.ReactNode, label: string, sub: string) => (
    <AheadLink href={href} className="mrow">
      {icon}<span className="min-w-0 flex-1"><b className="block font-medium">{label}</b><small className="block text-[15px] text-muted">{sub}</small></span>
      <ChevronLeft size={20} strokeWidth={1.5} className="text-muted" aria-hidden="true" />
    </AheadLink>
  );
  return (
    <>
      <TopBar user={user} />
      <main className="gutter grid max-w-[640px] gap-4 py-8 phone:py-5">
        <h1 className="title m-0">עוד</h1>
        <div className="flex items-center gap-3 border border-line bg-surface px-4 py-3.5">
          <span className="grid h-11 w-11 place-items-center rounded-full bg-accent-tint font-bold text-accent">{user.display_name.slice(0, 1)}</span>
          <span><b className="block">{user.display_name}</b><small className="text-[13.5px] text-muted">{user.role === "admin" ? "מנהל" : "מגיה"}</small></span>
        </div>
        <nav className="grid border border-line bg-surface" aria-label="מסכים">
          {canTrain(user.role) && row("/models", <Cpu {...ICON} />, "מודלים", "Maatik ומודלי סוגי הכתב")}
          {canManageUsers(user.role) && row("/users", <Users {...ICON} />, "משתמשים", "עובדים, תפקידים והזמנה בקישור")}
          {row("/experiments", <FlaskConical {...ICON} />, "ניסוי הגהה", "מה ש-Neon ו-Claude תיקנו בכל שורה")}
          {row("/dictionary", <BookOpen {...ICON} />, "המילון", "מילים שהוספת, ומקורות המילון")}
          {row("/account", <UserRound {...ICON} />, "החשבון שלי", "שם תצוגה וסיסמה")}
        </nav>
        <form method="post" action="/api/logout" className="border border-line bg-surface">
          <button type="submit" className="mrow w-full text-danger"><LogOut {...ICON} /><span className="flex-1 text-start font-medium">יציאה</span></button>
        </form>
      </main>
    </>
  );
}
