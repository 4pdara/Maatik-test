"use client";

import { useEffect } from "react";
import type { Line } from "./types";
import { lineBox } from "./geometry";

/** Scroll the transcription and the scan together: when the person scrolls one side, the
 *  other follows so that the same line sits at the same height. Only the side the person is
 *  touching (wheel, touch, scrollbar, keys) leads, so the two never chase each other, and the
 *  editor's own scrolling to the active line does not start a loop. Off when the list is not a
 *  scroll box of its own (narrow screens, where the page itself scrolls). */
export function useScrollSync(
  list: React.RefObject<HTMLElement | null>, scan: React.RefObject<HTMLElement | null>,
  lines: Line[], imageWidth: number, enabled: boolean,
) {
  useEffect(() => {
    const L = list.current, S = scan.current;
    if (!enabled || !L || !S || !lines.length) return;
    let lead: "list" | "scan" | null = null;
    let leadAt = 0;
    let frame = 0;
    const touch = (side: "list" | "scan") => () => { lead = side; leadAt = performance.now(); };
    const leading = (side: "list" | "scan") => lead === side && performance.now() - leadAt < 1200;
    // The scan's own width (a strip for line numbers may stand beside it).
    const scale = () => (S.querySelector("img")?.clientWidth || S.scrollWidth) / imageWidth;
    const byId = new Map(lines.map((l) => [l.id, l]));

    function fromList() {
      if (L!.scrollHeight <= L!.clientHeight) return;
      const lt = L!.getBoundingClientRect();
      const mid = lt.top + lt.height / 2;
      // The scan above the list (a phone): the row that is in the middle, even when the row being
      // edited is taller than the list, and its line in the middle of the scan.
      const above = S!.getBoundingClientRect().bottom <= lt.top + 4;
      let bestId = "", bestFrac = 0.5, bestD = Infinity;
      L!.querySelectorAll<HTMLElement>("[data-id]").forEach((row) => {
        const r = row.getBoundingClientRect();
        const c = r.top + r.height / 2;
        const d = above ? Math.max(r.top - mid, mid - r.bottom, 0) : Math.abs(c - mid);
        if (d < bestD) { bestD = d; bestId = row.dataset.id ?? ""; bestFrac = above ? 0.5 : (c - lt.top) / lt.height; }
      });
      const line = byId.get(bestId);
      if (!line) return;
      const b = lineBox(line);
      S!.scrollTop = (b.y + b.h / 2) * scale() - bestFrac * S!.clientHeight;
    }

    function fromScan() {
      if (L!.scrollHeight <= L!.clientHeight) return;
      const yMid = (S!.scrollTop + S!.clientHeight / 2) / scale();
      let best: Line | null = null, bd = Infinity;
      for (const l of lines) {
        const b = lineBox(l);
        const d = Math.abs(b.y + b.h / 2 - yMid);
        if (d < bd) { bd = d; best = l; }
      }
      const row = best && L!.querySelector<HTMLElement>(`[data-id="${best.id}"]`);
      if (!row) return;
      const lt = L!.getBoundingClientRect(), r = row.getBoundingClientRect();
      L!.scrollTop += r.top + r.height / 2 - (lt.top + lt.height / 2);
    }

    const onList = () => { if (leading("list")) { cancelAnimationFrame(frame); frame = requestAnimationFrame(fromList); } };
    const onScan = () => { if (leading("scan")) { cancelAnimationFrame(frame); frame = requestAnimationFrame(fromScan); } };
    const evs = ["wheel", "touchstart", "pointerdown", "keydown"] as const;
    const tl = touch("list"), ts = touch("scan");
    evs.forEach((e) => { L.addEventListener(e, tl, { passive: true }); S.addEventListener(e, ts, { passive: true }); });
    L.addEventListener("scroll", onList, { passive: true });
    S.addEventListener("scroll", onScan, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      evs.forEach((e) => { L.removeEventListener(e, tl); S.removeEventListener(e, ts); });
      L.removeEventListener("scroll", onList);
      S.removeEventListener("scroll", onScan);
    };
  }, [list, scan, lines, imageWidth, enabled]);
}

/** Put the scan line of `line` at the same height on screen as its row in the transcription,
 *  so the active line and its text sit side by side ("line against line"). The list and the
 *  scan are placed together, in one step, from where the row and the line are in their own
 *  content (not from where they are on screen, which is wrong while a smooth scroll is still
 *  going): the row is always in view; when the scan cannot scroll that far (a line near the top
 *  or the bottom of the page), the two are as close as they can be. When the scan is above the
 *  list (a narrow screen), the scan just centres the line. */
export function alignScanToRow(list: HTMLElement | null, scan: HTMLElement | null, line: Line, imageWidth: number) {
  const row = list?.querySelector<HTMLElement>(`[data-id="${line.id}"]`);
  if (!row || !scan || !list) return;
  const scale = (scan.querySelector("img")?.clientWidth || scan.scrollWidth) / imageWidth;
  const b = lineBox(line);
  const mid = (b.y + b.h / 2) * scale;            // the scan line, in the scan's content
  const st = scan.getBoundingClientRect(), lt = list.getBoundingClientRect();
  if (st.bottom <= lt.top + 4) {
    scan.scrollTo({ top: mid - scan.clientHeight / 2, behavior: "smooth" });
    return;
  }
  const rt = row.getBoundingClientRect();
  const rowAt = rt.top - lt.top + list.scrollTop;   // the row, in the list's content
  const lead = Math.min(24, rt.height / 2);          // the row's first line of text
  const d = lt.top - st.top;                         // the list's top, below the scan's top
  const Hl = list.clientHeight, maxL = Math.max(0, list.scrollHeight - Hl);
  const maxS = Math.max(0, scan.scrollHeight - scan.clientHeight);
  // Y: where both sit, measured from the top of the scan box.
  const lo = (a: number, c: number) => Math.max(a, c), hi = (a: number, c: number) => Math.min(a, c);
  // The row in view (its top, and as much of it as fits).
  let yMin = d + lead, yMax = d + lead + Math.max(0, Hl - rt.height);
  // The list can only scroll so far.
  yMin = lo(yMin, rowAt + lead + d - maxL); yMax = hi(yMax, rowAt + lead + d);
  if (yMin > yMax) yMax = yMin;
  // The scan can only scroll so far: as close as possible within the row's range.
  const want = Math.max(mid - maxS, Math.min(mid, d + lead + Hl / 3));
  const Y = Math.max(yMin, Math.min(yMax, want));
  list.scrollTop = Math.max(0, Math.min(maxL, rowAt + lead - (Y - d)));   // at once: stops any smooth scroll
  scan.scrollTo({ top: Math.max(0, Math.min(maxS, mid - Y)), behavior: "smooth" });
}
