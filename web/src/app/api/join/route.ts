// Sign up with an invite link: the engine checks the link and makes the user; then a session.
import { NextRequest, NextResponse } from "next/server";
import { engineFetch } from "@/lib/engine-server";
import { clientKey, failed, locked, succeeded } from "@/lib/rate-limit";
import { COOKIE, MAX_AGE_SECONDS, makeSession } from "@/lib/session";

export const dynamic = "force-dynamic";

export async function POST(req: NextRequest) {
  const f = await req.formData();
  const get = (k: string) => String(f.get(k) ?? "");
  const t = get("t");
  const username = get("username").trim().toLowerCase();
  const back = (error: string, detail = "") => new NextResponse(null, {
    status: 303,
    headers: { Location: `/join?t=${encodeURIComponent(t)}&error=${error}&d=${encodeURIComponent(detail)}&u=${encodeURIComponent(username)}&n=${encodeURIComponent(get("display_name"))}` },
  });
  const key = `join:${clientKey(req)}`;
  if (locked(key)) return back("locked");
  if (get("password").trim() !== get("password2").trim()) return back("mismatch");

  let r: Response;
  try {
    r = await engineFetch("/v1/invites/redeem", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: t, username, display_name: get("display_name"), password: get("password") }),
    });
  } catch { return back("engine"); }
  if (!r.ok) {
    if (r.status === 410) await failed(key);
    let detail = "";
    try { detail = String((await r.json()).detail ?? ""); } catch { /* not JSON */ }
    return back("invalid", detail);
  }
  succeeded(key);
  const res = new NextResponse(null, { status: 303, headers: { Location: "/" } });
  const secure = (req.headers.get("x-forwarded-proto") ?? req.nextUrl.protocol.replace(":", "")) === "https";
  res.cookies.set(COOKIE, await makeSession(username), { httpOnly: true, sameSite: "lax", secure, path: "/", maxAge: MAX_AGE_SECONDS });
  return res;
}
