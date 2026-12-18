"use client";

import { useState } from "react";
import { Copy, Link2, X } from "lucide-react";

export interface Invite {
  id: string; role: "admin" | "editor"; note: string; created_by: string | null; created_at: string;
  expires_at: string; used_by: string | null; used_at: string | null; revoked: boolean;
  state: "open" | "used" | "revoked" | "expired";
}

const ICON = { size: 18, strokeWidth: 1.5 } as const;
const ROLE: Record<string, string> = { admin: "מנהל", editor: "מגיה" };
const STATE: Record<Invite["state"], string> = { open: "פתוח", used: "שומש", revoked: "בוטל", expired: "פג תוקף" };
const day = (iso: string) => new Date(iso).toLocaleDateString("he-IL", { timeZone: "Asia/Jerusalem" });

/** Invite links: the person who opens one signs up with their own user name and password. */
export function InvitesAdmin({ initial }: { initial: Invite[] }) {
  const [list, setList] = useState(initial);
  const [link, setLink] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function create(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true); setMsg(null); setCopied(false);
    try {
      const r = await fetch("/api/engine/v1/invites", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ role: f.get("role"), days: Number(f.get("days")), note: f.get("note") }),
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `שגיאה ${r.status}`);
      setLink(`${location.origin}/join?t=${d.token}`);
      setList((l) => [d.invite, ...l]);
    } catch (err) { setMsg((err as Error).message); } finally { setBusy(false); }
  }

  async function revoke(id: string) {
    const r = await fetch(`/api/engine/v1/invites/${id}`, { method: "DELETE" });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { setMsg(typeof d.detail === "string" ? d.detail : `שגיאה ${r.status}`); return; }
    setList((l) => l.map((i) => (i.id === id ? d : i)));
  }

  async function copy() {
    if (!link) return;
    try { await navigator.clipboard.writeText(link); setCopied(true); } catch { setCopied(false); }
  }

  return (
    <section className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4 border-t border-line pt-6" aria-labelledby="inv-title">
      <h2 id="inv-title" className="subtitle m-0">הזמנת עובד בקישור</h2>
      <p className="m-0">
        שולחים לעובד קישור, והוא נרשם בעצמו עם שם משתמש וסיסמה משלו, ונכנס לכל כתבי היד: הגהה ואימון.
        כל קישור פועל פעם אחת ועד תאריך התפוגה. מגיה לא מנהל משתמשים ולא משנה הרשאות אימון.
      </p>
      <form onSubmit={create} className="flex flex-wrap items-end gap-3">
        <label className="grid gap-1">
          <span className="text-[15px]">תפקיד</span>
          <select name="role" defaultValue="editor" className="select">
            <option value="editor">מגיה</option><option value="admin">מנהל</option>
          </select>
        </label>
        <label className="grid gap-1">
          <span className="text-[15px]">בתוקף</span>
          <select name="days" defaultValue="7" className="select">
            <option value="1">יום אחד</option><option value="7">שבוע</option><option value="30">30 יום</option>
          </select>
        </label>
        <label className="grid min-w-[200px] flex-1 gap-1">
          <span className="text-[15px]">למי (תזכורת לעצמך, לא חובה)</span>
          <input name="note" maxLength={60} className="field" />
        </label>
        <button className="btn btn-primary" disabled={busy}><Link2 {...ICON} /> {busy ? "יוצר…" : "צור קישור הזמנה"}</button>
      </form>
      {link && (
        <div className="grid gap-2 border border-accent bg-accent-tint p-3" role="status">
          <span>הקישור מוכן. שלח אותו לעובד (בוואטסאפ או במייל). הוא מוצג רק עכשיו.</span>
          <div className="flex flex-wrap items-center gap-2">
            <input readOnly value={link} dir="ltr" aria-label="קישור ההזמנה" onFocus={(e) => e.target.select()}
                   className="min-w-0 flex-1 border border-line bg-white px-2 py-2 text-[15px]" />
            <button className="btn" onClick={copy}><Copy {...ICON} /> {copied ? "הועתק" : "העתק"}</button>
            <button className="btn btn-quiet btn-icon" onClick={() => setLink(null)} aria-label="הסתר את הקישור"><X {...ICON} /></button>
          </div>
        </div>
      )}
      {msg && <p className="m-0 text-danger" role="alert">{msg}</p>}
      {list.length > 0 && (
        <div className="overflow-x-auto phone:overflow-visible">
          <table className="w-full min-w-[640px] border-collapse text-[16px] phone:block phone:min-w-0">
            <thead className="phone:hidden">
              <tr className="text-[15px] text-muted">
                {["למי", "תפקיד", "נוצר", "בתוקף עד", "מצב", ""].map((h, i) => <th key={i} className="border-b border-line p-2 text-start font-medium">{h}</th>)}
              </tr>
            </thead>
            <tbody className="phone:block">
              {list.map((i) => (
                <tr key={i.id} className="phone:grid phone:grid-cols-[minmax(0,1fr)_auto] phone:items-center phone:gap-x-3 phone:border-b phone:border-line phone:py-3">
                  <td className="border-b border-line p-2 phone:border-0 phone:p-0 phone:font-medium">{i.note || "—"}</td>
                  <td className="border-b border-line p-2 phone:border-0 phone:p-0">{ROLE[i.role]}</td>
                  <td className="num border-b border-line p-2 phone:hidden">{day(i.created_at)}</td>
                  <td className="num border-b border-line p-2 phone:border-0 phone:p-0 phone:text-[15px] phone:text-muted"><span className="desk:hidden">בתוקף עד </span>{day(i.expires_at)}</td>
                  <td className="border-b border-line p-2 phone:border-0 phone:p-0 phone:text-[15px]">{i.state === "used" ? <>שומש: <bdi>{i.used_by}</bdi></> : STATE[i.state]}</td>
                  <td className="border-b border-line p-2 phone:col-span-2 phone:border-0 phone:p-0">{i.state === "open" && <button className="btn btn-quiet phone:px-0" onClick={() => revoke(i.id)}>בטל את הקישור</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
