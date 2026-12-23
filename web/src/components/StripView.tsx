"use client";

import { useContext, useEffect, useMemo, useRef, useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import type { Line } from "@/lib/types";
import { lineBox } from "@/lib/geometry";
import { DoubtContext, scanMarks } from "./doubt";

/** A scan on the screen: a picture of it, and the size of the scan itself, which is what the lines'
 *  places are measured in. The picture may be a lighter copy, smaller than the scan. */
export interface Scan { el: HTMLImageElement; width: number; height: number }

/** Load a picture. If loading fails (the engine was restarting, a dropped connection) it tries
 *  again, up to three times, instead of leaving the strip empty until the page is reloaded.
 *  `decode()` is only a speed-up: on some phones it fails for large images that load fine, so the
 *  load event is enough. Returns the way to stop. */
function loadPicture(src: string, done: (i: HTMLImageElement) => void): () => void {
  let alive = true;
  let timer: ReturnType<typeof setTimeout> | null = null;
  const load = (attempt: number) => {
    const i = new Image();
    i.onload = () => {
      if (!alive) return;
      i.decode().catch(() => undefined).finally(() => { if (alive) done(i); });
    };
    i.onerror = () => {
      if (!alive || attempt >= 3) return;
      timer = setTimeout(() => load(attempt + 1), 1500 * (attempt + 1));
    };
    i.src = attempt ? `${src}${src.includes("?") ? "&" : "?"}retry=${attempt}` : src;
  };
  load(0);
  return () => { alive = false; if (timer) clearTimeout(timer); };
}

/** How long the page is on the screen before the whole scan is brought too: only enough that someone
 *  leafing through the pages does not load megabytes for each. Proofreading is done on the whole
 *  scan (the owner, 22.12.2026), so it always comes, also when the phone saves data. */
const WHOLE_AFTER_MS = 700;

/** The scan, for showing and for cutting lines out of it: first `light`, a copy about a sixth of the
 *  size (22.12.2026: on a phone the lines' pictures waited for the whole scan), then the scan
 *  itself, for zooming in. `size`: the scan's, known once the page is. `src`: what to show now. */
export function useScan(whole: string, light: string | null, size: { width: number; height: number } | null): { scan: Scan | null; src: string } {
  const [got, setGot] = useState<{ el: HTMLImageElement; src: string; of: string; whole: boolean } | null>(null);
  useEffect(() => {
    const stops: (() => void)[] = [];
    const bringWhole = () => stops.push(loadPicture(whole, (el) => setGot({ el, src: whole, of: whole, whole: true })));
    if (light) {
      stops.push(loadPicture(light, (el) => {
        // Brought at a second try: from that address, or the picture on screen stays broken.
        setGot({ el, src: el.src.endsWith(light) ? light : el.src, of: whole, whole: false });
        const t = setTimeout(bringWhole, WHOLE_AFTER_MS);
        stops.push(() => clearTimeout(t));
      }));
    } else bringWhole();
    return () => stops.forEach((stop) => stop());
  }, [whole, light]);
  const now = got?.of === whole ? got : null;
  const w = size?.width, h = size?.height;
  const scan = useMemo<Scan | null>(() => {
    if (!now) return null;
    const natural = { width: now.el.naturalWidth, height: now.el.naturalHeight };
    return { el: now.el, ...(now.whole || !w || !h ? natural : { width: w, height: h }) };
  }, [now, w, h]);
  return { scan, src: now?.src ?? light ?? whole };
}

/** Draw a part of the scan, given in the scan's own pixels, from whichever picture of it is here. */
function drawPart(g: CanvasRenderingContext2D, scan: Scan, x: number, y: number, w: number, h: number, dx: number, dy: number) {
  const fx = scan.el.naturalWidth / scan.width, fy = scan.el.naturalHeight / scan.height;
  g.drawImage(scan.el, x * fx, y * fy, w * fx, h * fy, dx, dy, w, h);
}

/** Height of the baseline at x (scan pixels), between its points; null without a baseline. */
function baselineAt(line: Line, x: number): number | null {
  const pts = [...line.baseline].sort((p, q) => p[0] - q[0]);
  if (!pts.length) return null;
  if (x <= pts[0][0]) return pts[0][1];
  for (let i = 1; i < pts.length; i++) {
    const [x0, y0] = pts[i - 1], [x1, y1] = pts[i];
    if (x <= x1) return x1 === x0 ? y1 : y0 + ((y1 - y0) * (x - x0)) / (x1 - x0);
  }
  return pts[pts.length - 1][1];
}

/** One line cut from the scan, as wide as its box allows and at most `maxHeight` pixels tall.
 *  When the whole line would come out lower than `minHeight` (a long line on a phone), it is
 *  folded into two or three rows, the right part first, so it is all in view, readable, without
 *  scrolling (the owner, 11.12.2026: one row on a phone came out too small).
 *  The words the engine was unsure of are underlined (only on the line being edited): a thin
 *  line right under the word's own writing, along the line's baseline, in whichever row the
 *  word is, so it points at that word and not at the line below it (the owner, 10.12.2026).
 *  Nothing is drawn over the letters (the owner, 10.12.2026: frames on the words hid them). */
export function LineCrop({ img, line, maxHeight, minHeight = 0, marks = true, label, highlight = null, zoom = 1 }: {
  img: Scan; line: Line; maxHeight: number; marks?: boolean; label: string;
  /** Larger than the fitted size (pinch zoom on a phone): the line comes out wider than its
   *  place, and the box around it scrolls. The rows stay as they were at the fitted size. */
  zoom?: number;
  /** Never lower than this: a longer line is folded into rows instead. */
  minHeight?: number;
  /** One place on the scan to point at (a word of the AI review's table): underlined like a mark. */
  highlight?: [number, number, number, number] | null;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const doubt = useContext(DoubtContext);
  const [avail, setAvail] = useState(0);
  const [cssW, setCssW] = useState(0);
  // Redraw when the space for the line changes (window resized, side panel opened).
  useEffect(() => {
    // The place the line fits in: its parent, or a box that zooms around it (ZoomLineCrop).
    const parent = ref.current?.closest<HTMLElement>("[data-crop-fit]") ?? ref.current?.parentElement;
    if (!parent) return;
    const fit = () => setAvail(parent.clientWidth);
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(parent);
    return () => ro.disconnect();
  }, []);
  useEffect(() => {
    const c = ref.current;
    if (!c || !avail) return;
    const pad = 6;
    const b = lineBox(line);
    const sx = Math.max(0, b.x - pad), sy = Math.max(0, b.y - pad);
    const sw = Math.min(img.width - sx, b.w + 2 * pad), sh = Math.min(img.height - sy, b.h + 2 * pad);
    if (sw <= 0 || sh <= 0) return;
    const fit = Math.min(avail / sw, maxHeight / sh);
    // Rows: one if the line fits readably; otherwise as many (at most 3) as keep it readable.
    const rows = minHeight && fit * sh < minHeight ? Math.min(3, Math.ceil((sw * minHeight) / sh / avail)) : 1;
    const overlap = rows > 1 ? Math.round(0.03 * sw) : 0; // a little of each cut shows twice
    const segW = Math.ceil(sw / rows) + overlap;
    const scale = Math.min(avail / segW, maxHeight / sh, 2.5) * zoom;
    const gap = rows > 1 ? 6 : 0;
    const rowH = sh * scale;
    const dpr = Math.min(devicePixelRatio || 1, 2);
    c.width = Math.round(segW * scale * dpr);
    c.height = Math.round((rows * rowH + (rows - 1) * gap) * dpr);
    setCssW(Math.round(segW * scale));
    const g = c.getContext("2d")!;
    const css = getComputedStyle(c);
    const ms: { box: [number, number, number, number] | null; level: string }[] = marks ? scanMarks(line, doubt) : [];
    if (highlight) ms.push({ box: highlight, level: "ai" });
    // In scan pixels: the underline sits this far under the baseline, and is this thick, on screen.
    const below = 3 / scale, inset = 2 / scale;
    for (let r = 0; r < rows; r++) {
      // Hebrew reads from the right: the first row is the right end of the line.
      const right = sx + sw - r * (segW - overlap);
      const x0 = Math.max(sx, right - segW);
      const w = right - x0;
      const top = r * (rowH + gap);
      const dx = segW - w - x0; // scan x to x in this row
      g.setTransform(scale * dpr, 0, 0, scale * dpr, 0, top * dpr);
      drawPart(g, img, x0, sy, w, sh, segW - w, 0);
      g.lineCap = "round";
      for (const m of ms) {
        // The part of the word in this row (a word cut by the fold is marked in both rows).
        const [wx, wy, ww, wh] = m.box!;
        const a = Math.max(wx + inset, x0), z = Math.min(wx + ww - inset, right);
        if (z <= a) continue;
        // Under the word: its baseline there, or, without a baseline, the bottom of its box.
        const ya = (baselineAt(line, a) ?? wy + wh) + below, yz = (baselineAt(line, z) ?? wy + wh) + below;
        // Each source in its own shape, as in the text (doubt.tsx, Level): the engine solid, the
        // AI dashed, a code check double, a change that went in a thin accent line (dotted for code).
        const lv = m.level, high = lv === "high", aiq = lv === "aidoubt", ai = lv === "ai" || aiq;
        const code = lv === "code", put = lv === "applied" || lv === "codeapplied";
        const doubtLine = css.getPropertyValue("--doubt-line").trim() || "#8a5a00";
        const accent = css.getPropertyValue("--accent").trim() || "#1e3557";
        g.lineWidth = (put ? 2 : code ? 1.6 : high || ai ? 3 : 2.5) / scale;
        g.strokeStyle = put ? accent : aiq || code ? doubtLine : ai ? accent
          : high ? (css.getPropertyValue("--danger").trim() || "#9b2c1f") : doubtLine;
        g.setLineDash(ai ? [8 / scale, 5 / scale] : lv === "codeapplied" ? [2 / scale, 4 / scale] : []);
        const y = (v: number) => Math.min(v - sy, sh - g.lineWidth / 2);
        for (const off of code ? [0, 4 / scale] : [0]) {
          g.beginPath();
          g.moveTo(a + dx, y(ya) - off);
          g.lineTo(z + dx, y(yz) - off);
          g.stroke();
        }
      }
    }
  }, [img, line, maxHeight, minHeight, marks, doubt, avail, highlight, zoom]);
  return <canvas ref={ref} style={{ width: cssW || undefined, maxWidth: zoom > 1 ? "none" : "100%", height: "auto", display: "block", flex: "none" }} role="img" aria-label={label} />;
}

/** The line being edited, cut from the scan, with zoom by two fingers (pinch) and moving around
 *  it by one finger while zoomed: on a phone the line comes out small, like the whole scan with
 *  the mouse wheel on a computer (the owner, 16.12.2026 on a computer; 19.12.2026 the phone).
 *  A long line is folded into rows first (`minHeight`), as in the line view (11.12.2026). The
 *  zoom goes back to the fitted size for another line, or by the button that shows it. */
export function ZoomLineCrop(props: Omit<Parameters<typeof LineCrop>[0], "zoom">) {
  const box = useRef<HTMLDivElement>(null);
  const inner = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState(1);
  const zoomRef = useRef(1);
  zoomRef.current = zoom;
  // Where the fingers were, as a share of the line, so that place stays under them.
  const anchor = useRef<{ rx: number; ry: number; cx: number; cy: number } | null>(null);
  useEffect(() => { setZoom(1); }, [props.line.id]);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    let start: { d: number; z: number } | null = null;
    const dist = (t: TouchList) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY) || 1;
    const onStart = (e: TouchEvent) => {
      if (e.touches.length !== 2) return;
      e.preventDefault(); // the page itself does not zoom
      start = { d: dist(e.touches), z: zoomRef.current };
    };
    const onMove = (e: TouchEvent) => {
      if (e.touches.length !== 2 || !start) return;
      e.preventDefault();
      const next = Math.round(Math.max(1, Math.min(4, (start.z * dist(e.touches)) / start.d)) * 100) / 100;
      if (Math.abs(next - zoomRef.current) < 0.02) return;
      const r = el.getBoundingClientRect();
      const cx = (e.touches[0].clientX + e.touches[1].clientX) / 2 - r.left;
      const cy = (e.touches[0].clientY + e.touches[1].clientY) / 2 - r.top;
      anchor.current = { rx: (el.scrollLeft + cx) / Math.max(1, el.scrollWidth), ry: (el.scrollTop + cy) / Math.max(1, el.scrollHeight), cx, cy };
      setZoom(next);
    };
    const onEnd = (e: TouchEvent) => { if (e.touches.length < 2) start = null; };
    el.addEventListener("touchstart", onStart, { passive: false });
    el.addEventListener("touchmove", onMove, { passive: false });
    el.addEventListener("touchend", onEnd);
    el.addEventListener("touchcancel", onEnd);
    return () => {
      el.removeEventListener("touchstart", onStart);
      el.removeEventListener("touchmove", onMove);
      el.removeEventListener("touchend", onEnd);
      el.removeEventListener("touchcancel", onEnd);
    };
  }, []);
  // The line is drawn again at the new size a moment later: keep the place under the fingers then.
  useEffect(() => {
    const el = box.current, inn = inner.current;
    if (!el || !inn) return;
    const ro = new ResizeObserver(() => {
      const a = anchor.current;
      if (!a) return;
      anchor.current = null;
      el.scrollLeft = a.rx * el.scrollWidth - a.cx;
      el.scrollTop = a.ry * el.scrollHeight - a.cy;
    });
    ro.observe(inn);
    return () => ro.disconnect();
  }, []);
  return (
    <div className="relative w-full min-w-0">
      {/* Laid out left to right so the scrolling maths is simple (as the whole scan); the line
          keeps to the right, where Hebrew starts, until it is wider than its place. */}
      <div ref={box} dir="ltr" className="max-h-[50dvh] w-full overflow-auto" data-crop-fit data-zoom={zoom}>
        <div ref={inner} className="flex w-max min-w-full">
          <div style={{ marginInlineStart: "auto" }}>
            <LineCrop {...props} zoom={zoom} />
          </div>
        </div>
      </div>
      {zoom > 1 && (
        <button type="button" onClick={() => setZoom(1)} title="חזרה לגודל הרגיל"
                className="num absolute end-1 top-1 border border-line bg-surface px-1.5 py-0.5 text-[13px] text-ink">
          {Math.round(zoom * 100)}%
        </button>
      )}
    </div>
  );
}

/** One word (or a few) cut from the scan, with a little of the writing on both sides, as tall
 *  as the line: for comparing a correction with what is written (the AI review's table). */
export function WordCrop({ img, line, box, height, label }: {
  img: Scan; line: Line; box: [number, number, number, number]; height: number; label: string;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [cssW, setCssW] = useState(0);
  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const lb = lineBox(line);
    const sy = Math.max(0, Math.min(lb.y, box[1]) - 4), ey = Math.min(img.height, Math.max(lb.y + lb.h, box[1] + box[3]) + 4);
    const sh = ey - sy, side = Math.round(0.6 * sh);
    const sx = Math.max(0, box[0] - side), ex = Math.min(img.width, box[0] + box[2] + side);
    const sw = ex - sx;
    if (sw <= 0 || sh <= 0) return;
    const scale = Math.min(height / sh, 3);
    const dpr = Math.min(devicePixelRatio || 1, 2);
    c.width = Math.round(sw * scale * dpr);
    c.height = Math.round(sh * scale * dpr);
    setCssW(Math.round(sw * scale));
    const g = c.getContext("2d")!;
    g.setTransform(scale * dpr, 0, 0, scale * dpr, 0, 0);
    drawPart(g, img, sx, sy, sw, sh, 0, 0);
    // The sides, outside the word, a little paler: the eye goes to the word.
    g.fillStyle = "rgba(251, 248, 242, 0.45)";
    g.fillRect(0, 0, box[0] - sx, sh);
    g.fillRect(box[0] + box[2] - sx, 0, ex - (box[0] + box[2]), sh);
  }, [img, line, box, height]);
  return <canvas ref={ref} style={{ width: cssW || undefined, maxWidth: "100%", height: "auto", display: "block" }} role="img" aria-label={label} />;
}

/** The scan strip of the line view: the line before (small, faded), the line being edited
 *  (large), the text field right under it, and the line after. The eye moves a few pixels
 *  between the writing and the transcription, not across the screen. */
export function StripScan({ img, lines, index, onGo, marks = true, onMarks, children }: {
  img: Scan | null; lines: Line[]; index: number; onGo: (i: number) => void; children: React.ReactNode;
  /** The doubt underlines under the line ("marks on the scan", the same choice as in the page view). */
  marks?: boolean; onMarks?: (on: boolean) => void;
}) {
  const narrow = useNarrow();
  const prev = lines[index - 1], cur = lines[index], next = lines[index + 1];
  const ctx = (l: Line | undefined, i: number, where: string) => l && (
    <button type="button" onClick={() => onGo(i)} title={`ל${where}, שורה ${i + 1}`}
            className="grid w-full cursor-pointer grid-cols-[36px_minmax(0,1fr)] items-center gap-2 px-3 py-1 text-start opacity-55 hover:opacity-80 phone:grid-cols-[24px_minmax(0,1fr)] phone:px-1.5">
      <span className="num text-center text-[13px] text-muted">{i + 1}</span>
      <span className="flex min-w-0 justify-start">
        {img ? <LineCrop img={img} line={l} maxHeight={34} marks={false} label={`שורה ${i + 1} בסריקה`} /> : <span className="block h-8" />}
      </span>
    </button>
  );
  return (
    <div className="border border-line bg-scan">
      {ctx(prev, index - 1, "שורה הקודמת")}
      <div className={`grid grid-cols-[36px_minmax(0,1fr)] items-center gap-2 px-3 pt-2 phone:grid-cols-[24px_minmax(0,1fr)] phone:px-1.5 ${prev ? "border-t border-line/60" : ""}`}>
        <span className="grid justify-items-center gap-1">
          <span className="num text-center text-[15px] font-bold text-accent">{index + 1}</span>
          {onMarks && (
            <button type="button" onClick={() => onMarks(!marks)} aria-pressed={marks}
                    title={marks ? "הסתר את סימוני הספק מתחת לשורה" : "הצג את סימוני הספק מתחת לשורה"}
                    className="grid h-7 w-7 cursor-pointer place-items-center text-muted hover:text-ink phone:h-6 phone:w-6">
              {marks ? <Eye size={16} strokeWidth={1.5} aria-hidden="true" /> : <EyeOff size={16} strokeWidth={1.5} aria-hidden="true" />}
              <span className="sr-only">{marks ? "סימונים על הסריקה: מוצגים" : "סימונים על הסריקה: מוסתרים"}</span>
            </button>
          )}
        </span>
        {/* The whole line is in view: a long line on a narrow screen is folded into rows. */}
        <span className="flex min-w-0 justify-start">
          {cur && (img ? <LineCrop img={img} line={cur} maxHeight={narrow ? 64 : 96} minHeight={narrow ? 44 : 52} marks={marks} label={`שורה ${index + 1} בסריקה`} /> : <span className="block h-20" />)}
        </span>
      </div>
      <div className="px-3 pb-3 ps-[56px] pt-1 phone:px-2">{children}</div>
      {ctx(next, index + 1, "שורה הבאה")}
    </div>
  );
}

/** A phone: narrow, or a phone turned on its side (touch, low). Same as the "phone" variant in globals.css. */
export function useNarrow(): boolean {
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    const q = matchMedia("(max-width: 639px), (pointer: coarse) and (max-height: 500px)");
    const set = () => setNarrow(q.matches);
    set();
    q.addEventListener("change", set);
    return () => q.removeEventListener("change", set);
  }, []);
  return narrow;
}
