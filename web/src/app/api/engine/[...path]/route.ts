// Pass-through to the engine API, for the browser. Only the routes the editor uses.
import { NextRequest } from "next/server";
import { currentUser } from "@/lib/auth-server";
import { engineFetch } from "@/lib/engine-server";
import { isAllowed } from "@/lib/engine-routes";
import { authOn } from "@/lib/session";

export const dynamic = "force-dynamic";

async function pass(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const joined = path.join("/");
  if (!isAllowed(req.method, joined)) {
    return Response.json({ detail: "not allowed" }, { status: 404 });
  }
  // A change asked by another site (a form or script there, with this site's cookie) is refused:
  // the browser marks every request with where it came from (security review, 15.12.2026).
  if (req.method !== "GET" && req.method !== "HEAD") {
    const site = req.headers.get("sec-fetch-site");
    if (site && site !== "same-origin" && site !== "none") {
      return Response.json({ detail: "not allowed" }, { status: 403 });
    }
  }
  const user = await currentUser();
  if (!user) return Response.json({ detail: "צריך להתחבר מחדש. רענן את העמוד." }, { status: 401 });
  // With login on, the engine always hears who asks (the admin-only runs are checked by name);
  // only local work without login leaves the name out.
  const who = authOn() ? user.username : undefined;
  const init: RequestInit = { method: req.method };
  if (req.method === "PUT" || req.method === "POST") {
    const body = await req.arrayBuffer();
    if (body.byteLength) {
      init.body = body;
      init.headers = { "Content-Type": req.headers.get("content-type") ?? "application/json" };
    }
  }
  try {
    let r = await engineFetch(`/${joined}${req.nextUrl.search}`, init, who);
    // A read can fail for a moment while the engine's storage refreshes; try once more.
    if (req.method === "GET" && (r.status === 404 || r.status >= 500)) {
      await new Promise((ok) => setTimeout(ok, 400));
      r = await engineFetch(`/${joined}${req.nextUrl.search}`, init, who);
    }
    const headers = new Headers();
    const type = r.headers.get("content-type");
    if (type) headers.set("Content-Type", type);
    const disp = r.headers.get("content-disposition");
    if (disp) headers.set("Content-Disposition", disp);
    // Scans never change (originals are never replaced), so the browser may keep them.
    // The writer's guess costs a machine each time: asked once an hour for a page.
    headers.set("Cache-Control", r.ok && /\/(image|thumb)$/.test(joined) ? "private, max-age=86400"
      : r.ok && /\/writer-guess$/.test(joined) ? "private, max-age=3600" : "no-store");
    return new Response(r.body, { status: r.status, headers });
  } catch (e) {
    return Response.json({ detail: `אין חיבור למנוע: ${(e as Error).message}` }, { status: 502 });
  }
}

export const GET = pass;
export const PUT = pass;
export const POST = pass;
export const DELETE = pass;
