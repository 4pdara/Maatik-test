"use client";

import { useState } from "react";

export interface AdminUser {
  username: string; display_name: string; role: "admin" | "editor"; disabled: boolean;
  created_at: string; created_by: string | null; password_changed_at: string;
}

const ROLE: Record<string, string> = { admin: "מנהל", editor: "מגיה" };

async function send(path: string, method: "POST" | "PUT", body: unknown): Promise<AdminUser> {
  const r = await fetch(`/api/engine/${path}`, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `שגיאה ${r.status}`);
  return data as AdminUser;
}

/** Admin screen: add users, reset passwords, change roles, block and unblock. */
export function UsersAdmin({ initial, me }: { initial: AdminUser[]; me: string }) {
  const [users, setUsers] = useState(initial);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [resetFor, setResetFor] = useState<string | null>(null);

  const replace = (u: AdminUser) => setUsers((us) => us.map((x) => (x.username === u.username ? u : x)));

  async function create(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    try {
      const u = await send("v1/users", "POST", {
        username: String(f.get("username")).trim().toLowerCase(), display_name: f.get("display_name"),
        password: f.get("password"), role: f.get("role"),
      });
      setUsers((us) => [...us, u]);
      (e.target as HTMLFormElement).reset();
      setMsg({ ok: true, text: `המשתמש ${u.display_name} נוסף. מסור לו את שם המשתמש ואת הסיסמה.` });
    } catch (err) { setMsg({ ok: false, text: (err as Error).message }); }
  }

  async function update(username: string, patch: Record<string, unknown>, done: string) {
    try {
      replace(await send(`v1/users/${username}`, "PUT", patch));
      setMsg({ ok: true, text: done });
    } catch (err) { setMsg({ ok: false, text: (err as Error).message }); }
  }

  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-8">
      {msg && <p className={`alert ${msg.ok ? "alert-ok" : "alert-danger"}`} role="status">{msg.text}</p>}

      <div className="overflow-x-auto phone:overflow-visible">
        <table className="w-full min-w-[720px] border-collapse text-[17px] phone:block phone:min-w-0">
          <thead className="phone:hidden">
            <tr className="text-[15px] text-muted">
              {["שם", "שם משתמש", "תפקיד", "מצב", "נוצר", ""].map((h, i) => <th key={i} className="border-b border-line p-2 text-start font-medium">{h}</th>)}
            </tr>
          </thead>
          <tbody className="phone:block">
            {users.map((u) => (
              <tr key={u.username} className={`phone:grid phone:grid-cols-[minmax(0,1fr)_auto] phone:items-center phone:gap-x-3 phone:gap-y-1 phone:border-b phone:border-line phone:py-3 ${u.disabled ? "text-muted" : ""}`}>
                <td className="border-b border-line p-2 phone:border-0 phone:p-0 phone:font-medium">{u.display_name}{u.username === me ? " (אתה)" : ""}</td>
                <td className="border-b border-line p-2 phone:border-0 phone:p-0 phone:text-[15px] phone:text-muted"><bdi>{u.username}</bdi></td>
                <td className="border-b border-line p-2 phone:border-0 phone:p-0">
                  <select className="select" value={u.role} disabled={u.username === me}
                          aria-label={`תפקיד של ${u.display_name}`}
                          onChange={(e) => update(u.username, { role: e.target.value }, "התפקיד עודכן.")}>
                    <option value="editor">{ROLE.editor}</option>
                    <option value="admin">{ROLE.admin}</option>
                  </select>
                </td>
                <td className="border-b border-line p-2 phone:border-0 phone:p-0 phone:text-[15px]">{u.disabled ? "חסום" : "פעיל"}</td>
                <td className="num border-b border-line p-2 text-[15px] phone:border-0 phone:p-0 phone:text-muted"><span className="desk:hidden">נוצר </span>{new Date(u.created_at).toLocaleDateString("he-IL")}</td>
                <td className="border-b border-line p-2 phone:col-span-2 phone:border-0 phone:p-0 phone:pt-1">
                  <div className="flex flex-wrap gap-3">
                    <button className="btn btn-quiet" onClick={() => setResetFor(resetFor === u.username ? null : u.username)}>סיסמה חדשה</button>
                    {u.username !== me && (
                      <button className={u.disabled ? "btn btn-quiet" : "btn btn-quiet text-danger"}
                              onClick={() => update(u.username, { disabled: !u.disabled }, u.disabled ? "המשתמש שוחרר." : "המשתמש נחסם ולא יוכל להיכנס.")}>
                        {u.disabled ? "שחרר" : "חסום"}
                      </button>
                    )}
                  </div>
                  {resetFor === u.username && (
                    <form className="mt-2 flex flex-wrap items-center gap-2"
                          onSubmit={(e) => {
                            e.preventDefault();
                            const pw = String(new FormData(e.currentTarget).get("password"));
                            void update(u.username, { password: pw }, `הסיסמה של ${u.display_name} הוחלפה. הוא יצטרך להתחבר מחדש.`);
                            setResetFor(null);
                          }}>
                      <input name="password" type="text" required minLength={10} autoComplete="off" dir="ltr"
                             placeholder="לפחות 10 תווים" aria-label="סיסמה חדשה" className="field w-56 min-w-0 text-[17px] phone:w-full" />
                      <button className="btn" type="submit">שמור</button>
                    </form>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <form onSubmit={create} className="grid max-w-[560px] gap-4 border border-line bg-surface p-5">
        <h2 className="subtitle m-0">הוספת משתמש</h2>
        <label className="grid gap-1"><span>שם לתצוגה</span><input name="display_name" required maxLength={60} className="field text-[19px]" /></label>
        <label className="grid gap-1"><span>שם משתמש (באנגלית, אותיות קטנות)</span>
          <input name="username" required pattern="[a-z0-9][a-z0-9._\-]{1,31}" dir="ltr" autoCapitalize="off" autoCorrect="off" spellCheck={false} className="field text-[19px]" />
        </label>
        <label className="grid gap-1"><span>סיסמה ראשונית (לפחות 10 תווים)</span>
          <input name="password" type="text" required minLength={10} autoComplete="off" dir="ltr" className="field text-[19px]" />
        </label>
        <label className="grid gap-1"><span>תפקיד</span>
          <select name="role" defaultValue="editor" className="select w-full min-w-0 max-w-full">
            <option value="editor">מגיה: כל עבודת ההגהה, כולל העוזר, בדיקת AI ומחיקה</option>
            <option value="admin">מנהל: גם אימון המודלים המשותפים, ניהול משתמשים והסטטיסטיקה של כולם</option>
          </select>
        </label>
        <button className="btn btn-primary btn-big justify-self-start" type="submit">הוסף משתמש</button>
      </form>
    </div>
  );
}
