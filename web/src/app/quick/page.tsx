import { QuickTranscribe } from "@/components/QuickTranscribe";
import { SignInAgain } from "@/components/SignInAgain";
import { TopBar } from "@/components/TopBar";
import { currentUser } from "@/lib/auth-server";
import { canTrain } from "@/lib/roles";

export const dynamic = "force-dynamic";

export default async function Quick() {
  const user = await currentUser();
  if (!user) return <SignInAgain />;
  return (
    <>
      <TopBar user={user} />
      <main className="gutter max-w-[1000px] py-8 phone:py-5">
        <h1 className="title mb-2">תעתוק מהיר</h1>
        <p className="mb-6 mt-0 text-muted">כתב יד נכנס, ותעתוק יוצא להורדה כעבור כמה דקות. כל העמודים נקראים במקביל, עם המודל הטוב ביותר שיש לסוג הכתב.</p>
        <QuickTranscribe isAdmin={canTrain(user.role)} />
      </main>
    </>
  );
}
