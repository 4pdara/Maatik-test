"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

// Pages already shown in this tab. The first showing comes straight from the server; any
// later one may be a copy the router kept from before (the browser's Back button, or the
// app's back gesture), so it is fetched again.
const shown = new Set<string>();

/** Lists that change elsewhere (a new manuscript, pages approved in the editor) must not come
 *  back stale when the person returns to them. */
export function FreshOnReturn({ id }: { id: string }) {
  const router = useRouter();
  useEffect(() => {
    if (shown.has(id)) router.refresh();
    shown.add(id);
    const onShow = (e: PageTransitionEvent) => { if (e.persisted) router.refresh(); };
    addEventListener("pageshow", onShow);
    return () => removeEventListener("pageshow", onShow);
  }, [id, router]);
  return null;
}
