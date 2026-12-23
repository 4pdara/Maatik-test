import { FreshOnReturn } from "@/components/FreshOnReturn";
import { SignInAgain } from "@/components/SignInAgain";
import { TopBar } from "@/components/TopBar";
import { UsersAdmin, type AdminUser } from "@/components/UsersAdmin";
import { InvitesAdmin, type Invite } from "@/components/InvitesAdmin";
import { currentUser } from "@/lib/auth-server";
import { engineJson } from "@/lib/engine-server";
import { canManageUsers } from "@/lib/roles";

export const dynamic = "force-dynamic";

export default async function Users() {
  const user = await currentUser();
  if (!user) return <SignInAgain />;
  if (!canManageUsers(user.role)) {
    return (
      <>
        <TopBar user={user} back="/more" title="משתמשים" />
        <main className="gutter py-10"><p>רק מנהל יכול לנהל משתמשים.</p></main>
      </>
    );
  }
  const asked = Date.now();
  let list: AdminUser[] = [];
  let error: string | null = null;
  let invites: Invite[] = [];
  const asking = engineJson<Invite[]>("/v1/invites", user.username).catch(() => [] as Invite[]);
  try { list = await engineJson<AdminUser[]>("/v1/users", user.username); } catch (e) { error = (e as Error).message; }
  invites = await asking;
  return (
    <>
      <TopBar user={user} back="/more" title="משתמשים" />
      <FreshOnReturn id="users" at={error ? undefined : asked} next={["/more"]} />
      <main className="gutter max-w-[1100px] py-8 phone:py-5">
        <h1 className="title phone:hidden mb-6">משתמשים</h1>
        {error ? <p className="alert alert-danger">לא הצלחתי לקרוא את רשימת המשתמשים. נסה לרענן את הדף בעוד דקה. <span className="eyebrow block" dir="auto">{error}</span></p>
               : <div className="grid grid-cols-[minmax(0,1fr)] gap-10"><UsersAdmin key={`u${JSON.stringify(list)}`} initial={list} me={user.username} /><InvitesAdmin key={`i${JSON.stringify(invites)}`} initial={invites} /></div>}
      </main>
    </>
  );
}
