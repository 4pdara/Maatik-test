import { WORKER } from "@/lib/kept-home";

// Asked for again at every visit (no-cache), so a change here reaches everyone at their next one.
export function GET() {
  return new Response(WORKER, { headers: { "Content-Type": "text/javascript; charset=utf-8", "Cache-Control": "no-cache" } });
}
