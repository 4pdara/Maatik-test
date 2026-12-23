"use client";

import { markTitle } from "@/lib/textmarks";
import { useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Line, Point } from "@/lib/types";
import { lineBox } from "@/lib/geometry";
import { DoubtContext, scanClass, scanMarks } from "./doubt";

/** The whole scan with every line's shape on it. The active line is framed, and the
 *  view scrolls to it whenever it changes. In drawing mode clicks become points. */
export type Box4 = [number, number, number, number]; // x0, y0, x1, y1 in image pixels
/** A line's frame as four corners, each moved on its own: top right, top left, bottom left,
 *  bottom right (image pixels). A rectangle is the usual case; a slanted or uneven frame fits
 *  a slanted line or a signature. */
export type Quad = [Point, Point, Point, Point];
export const quadOf = ([x0, y0, x1, y1]: Box4): Quad => [[x1, y0], [x0, y0], [x0, y1], [x1, y1]];
/** Four corner points of a frame in any order, as a Quad: around the centre in turn, starting
 *  from the upper right one (so a slanted frame keeps its shape). */
export function quadFrom(points: Point[]): Quad {
  const cx = points.reduce((s, p) => s + p[0], 0) / points.length;
  const cy = points.reduce((s, p) => s + p[1], 0) / points.length;
  // Angles with y pointing up: upper right ~45°, upper left ~135°, lower left ~225°, lower right ~315°.
  const turn = [...points].sort((a, b) => Math.atan2(cy - a[1], a[0] - cx) - Math.atan2(cy - b[1], b[0] - cx));
  const first = turn.reduce((best, p, i) => (p[0] - p[1] > turn[best][0] - turn[best][1] ? i : best), 0);
  return [0, 1, 2, 3].map((i) => turn[(first + i) % 4]) as Quad;
}

/** The quad as a box, when it still is an upright rectangle. */
export function boxOf(q: Quad): Box4 | null {
  const [tr, tl, bl, br] = q;
  return tr[1] === tl[1] && bl[1] === br[1] && tl[0] === bl[0] && tr[0] === br[0] ? [tl[0], tl[1], br[0], br[1]] : null;
}

export function ScanView({
  src, width, height, lines, activeId, zoom, onZoom, minZoom = 0.5, maxZoom = 4, showOrder, drawing, onPick, onPoint, frameRef, box, onBox, outline, onLasso,
  baseline, onBaselineEnd, follow = true, ordSize = "m", marks = true,
}: {
  src: string; width: number; height: number; lines: Line[]; activeId: string | null; zoom: number;
  /** Called when the user zooms with the mouse wheel (fromWheel = true). When omitted, ScanView keeps its own zoom. */
  onZoom?: (z: number, fromWheel?: boolean) => void;
  minZoom?: number; maxZoom?: number;
  showOrder: boolean; drawing: Point[] | null; onPick: (id: string) => void; onPoint: (p: Point) => void;
  /** Editing the active line's box: the frame with handles, and where a drag moves it. */
  box?: Quad | null; onBox?: (b: Quad) => void;
  /** The active line's outline as the person is drawing it (no handles then), and, while drawing
   *  is on, the loop drawn with the mouse or a finger around an area to add to it. */
  outline?: Point[] | null; onLasso?: ((loop: Point[]) => void) | null;
  /** The active line's baseline while its ends are moved (the engine then cuts the line again
   *  around it), and where an end was dragged to (0: the first point, 1: the last). */
  baseline?: Point[] | null; onBaselineEnd?: (which: 0 | 1, to: Point, done: boolean) => void;
  /** Scroll to the active line by itself (off when the editor puts it level with its text row). */
  follow?: boolean;
  /** The size of the line numbers: small, medium or large (the person's choice). */
  ordSize?: "s" | "m" | "l";
  /** The line frames and the doubt marks on the scan; off: only the current line, thin. */
  marks?: boolean;
  /** The scroll box, for scrolling it together with the transcription. */
  frameRef?: React.MutableRefObject<HTMLDivElement | null>;
}) {
  const frame = useRef<HTMLDivElement | null>(null);
  const svg = useRef<SVGSVGElement>(null);
  const [localZoom, setLocalZoom] = useState(zoom);
  useEffect(() => { if (!onZoom) setLocalZoom(zoom); }, [zoom, onZoom]);
  const effZoom = onZoom ? zoom : localZoom;
  const zoomRef = useRef(effZoom);
  zoomRef.current = effZoom;
  const applyZoomRef = useRef((next: number, fromWheel: boolean) => {
    if (onZoom) onZoom(next, fromWheel);
    else setLocalZoom(next);
  });
  applyZoomRef.current = (next: number, fromWheel: boolean) => {
    if (onZoom) onZoom(next, fromWheel);
    else setLocalZoom(next);
  };
  // Anchor the scan under the mouse cursor during wheel zoom, and avoid jumping back to the active line.
  const wheelAnchor = useRef<{ rx: number; ry: number; cx: number; cy: number } | null>(null);
  const skipAutoScroll = useRef(false);
  // Click-and-drag panning with the mouse (threshold 5px so ordinary clicks still select lines).
  const pan = useRef<{ id: number; x: number; y: number; sl: number; st: number; moved: boolean } | null>(null);
  const suppressClick = useRef(false);
  const [panning, setPanning] = useState(false);

  // Image pixels per screen pixel, so handles stay the same size on screen at any zoom.
  const [k, setK] = useState(1);
  useEffect(() => {
    const el = svg.current;
    if (!el) return;
    const fit = () => setK(width / Math.max(1, el.getBoundingClientRect().width));
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, [width, effZoom]);
  const drag = useRef<{ edge: string; start: Point; box: Quad } | null>(null);
  const endDrag = useRef<0 | 1 | null>(null);
  const [loop, setLoop] = useState<Point[] | null>(null);

  useEffect(() => {
    const el = frame.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (e.deltaY === 0) return;
      e.preventDefault();
      const rect = el.getBoundingClientRect();
      const cx = e.clientX - rect.left;
      const cy = e.clientY - rect.top;
      const imgEl = el.querySelector("img");
      const iw = imgEl?.clientWidth || el.scrollWidth || 1;
      const ih = imgEl?.clientHeight || el.scrollHeight || 1;
      const cur = zoomRef.current;
      const delta = Math.max(-180, Math.min(180, e.deltaY));
      const factor = Math.exp(-delta * (e.ctrlKey ? 0.008 : 0.0014));
      const next = Math.round(Math.max(minZoom, Math.min(maxZoom, cur * factor)) * 100) / 100;
      if (next === cur) return;
      wheelAnchor.current = { rx: (el.scrollLeft + cx) / iw, ry: (el.scrollTop + cy) / ih, cx, cy };
      applyZoomRef.current(next, true);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    // Two fingers on a phone: the same zoom, around the point between them (the owner, 19.12.2026:
    // what the mouse wheel does on a computer). One finger still scrolls the scan as before.
    let pinch: { d: number; z: number } | null = null;
    const dist = (t: TouchList) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY) || 1;
    const onTouchStart = (e: TouchEvent) => {
      if (e.touches.length !== 2) return;
      e.preventDefault();
      pinch = { d: dist(e.touches), z: zoomRef.current };
    };
    const onTouchMove = (e: TouchEvent) => {
      if (e.touches.length !== 2 || !pinch) return;
      e.preventDefault();
      const next = Math.round(Math.max(minZoom, Math.min(maxZoom, (pinch.z * dist(e.touches)) / pinch.d)) * 100) / 100;
      const cur = zoomRef.current;
      if (Math.abs(next - cur) < 0.02) return;
      const rect = el.getBoundingClientRect();
      const cx = (e.touches[0].clientX + e.touches[1].clientX) / 2 - rect.left;
      const cy = (e.touches[0].clientY + e.touches[1].clientY) / 2 - rect.top;
      const imgEl = el.querySelector("img");
      const iw = imgEl?.clientWidth || el.scrollWidth || 1;
      const ih = imgEl?.clientHeight || el.scrollHeight || 1;
      wheelAnchor.current = { rx: (el.scrollLeft + cx) / iw, ry: (el.scrollTop + cy) / ih, cx, cy };
      applyZoomRef.current(next, true);
    };
    const onTouchEnd = (e: TouchEvent) => { if (e.touches.length < 2) pinch = null; };
    el.addEventListener("touchstart", onTouchStart, { passive: false });
    el.addEventListener("touchmove", onTouchMove, { passive: false });
    el.addEventListener("touchend", onTouchEnd);
    el.addEventListener("touchcancel", onTouchEnd);
    return () => {
      el.removeEventListener("wheel", onWheel);
      el.removeEventListener("touchstart", onTouchStart);
      el.removeEventListener("touchmove", onTouchMove);
      el.removeEventListener("touchend", onTouchEnd);
      el.removeEventListener("touchcancel", onTouchEnd);
    };
  }, [minZoom, maxZoom]);

  useLayoutEffect(() => {
    const a = wheelAnchor.current;
    const el = frame.current;
    if (!a || !el) return;
    wheelAnchor.current = null;
    skipAutoScroll.current = true;
    const imgEl = el.querySelector("img");
    const iw = imgEl?.clientWidth || el.scrollWidth || 1;
    const ih = imgEl?.clientHeight || el.scrollHeight || 1;
    el.scrollLeft = a.rx * iw - a.cx;
    el.scrollTop = a.ry * ih - a.cy;
  }, [effZoom]);

  function toImage(e: { clientX: number; clientY: number }): Point | null {
    const m = svg.current?.getScreenCTM();
    if (!m) return null;
    const pt = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse());
    return [pt.x, pt.y];
  }
  /** A corner moves on its own, freely; a side moves its two corners, straight across. */
  function moved(b: Quad, edge: string, dx: number, dy: number): Quad {
    const corner: Record<string, number> = { ne: 0, nw: 1, sw: 2, se: 3 };
    const side: Record<string, [number, number, "x" | "y"]> = { n: [0, 1, "y"], s: [2, 3, "y"], e: [0, 3, "x"], w: [1, 2, "x"] };
    const c = (v: number, hi: number) => Math.round(Math.max(0, Math.min(hi, v)));
    const q = b.map((p) => [...p]) as Quad;
    if (edge in corner) { const i = corner[edge]; q[i] = [q[i][0] + dx, q[i][1] + dy]; }
    else {
      const [i, j, axis] = side[edge];
      for (const n of [i, j]) q[n] = axis === "x" ? [q[n][0] + dx, q[n][1]] : [q[n][0], q[n][1] + dy];
    }
    return q.map(([x, y]) => [c(x, width), c(y, height)]) as Quad;
  }
  const active = lines.find((l) => l.id === activeId) ?? null;

  useEffect(() => {
    if (skipAutoScroll.current) { skipAutoScroll.current = false; return; }
    const f = frame.current;
    if (!f || !active) return;
    const s = (f.querySelector("img")?.clientWidth || f.scrollWidth) / width;
    const b = lineBox(active);
    const left = (b.x + b.w / 2) * s - f.clientWidth / 2;
    f.scrollTo(follow ? { top: (b.y + b.h / 2) * s - f.clientHeight / 2, left, behavior: "smooth" } : { left, behavior: "smooth" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeId, effZoom, width]);

  function click(e: React.MouseEvent<SVGSVGElement>) {
    if (box || !drawing || !svg.current) return;
    const m = svg.current.getScreenCTM();
    if (!m) return;
    const pt = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse());
    onPoint([pt.x, pt.y]);
  }

  // The usual height of a line on this page (image pixels), for the size of the line numbers.
  const ordCap = (() => {
    const hs = lines.map((l) => lineBox(l).h).filter((h) => h > 0).sort((a, b) => a - b);
    return hs.length ? hs[Math.floor(hs.length / 2)] : 40;
  })();
  // Line numbers: to the right of each line (where a Hebrew line starts) when there is room
  // there, else in a narrow strip beside the scan, so a number never covers writing and never
  // stands on the other side of its line. ordPx: their size on screen, the person's choice.
  const ordPx = { s: 12, m: 16, l: 22 }[ordSize];
  const ordFs = Math.max(9 * k, Math.min(ordPx * k, 0.95 * ordCap));
  const ord = (() => {
    const inScan: { id: string; x: number; y: number; n: number }[] = [];
    const inGutter: { y: number; n: number[] }[] = [];
    if (!showOrder) return { inScan, inGutter };
    const boxes = lines.map((l) => lineBox(l));
    const free = (x0: number, x1: number, y0: number, y1: number, self: number) =>
      x1 <= width && boxes.every((o, j) => j === self || o.x >= x1 || o.x + o.w <= x0 || o.y >= y1 || o.y + o.h <= y0);
    lines.forEach((l, i) => {
      const b = boxes[i];
      const wide = ordFs * (String(i + 1).length * 0.62 + 0.4), gap = 5 * k;
      const mid = b.y + b.h / 2;
      if (free(b.x + b.w + gap, b.x + b.w + gap + wide, mid - ordFs / 2, mid + ordFs / 2, i)) {
        inScan.push({ id: l.id, x: b.x + b.w + gap, y: mid + ordFs * 0.36, n: i + 1 });
        return;
      }
      const near = inGutter.find((g) => Math.abs(g.y - mid) < ordFs);
      if (near) near.n.push(i + 1);
      else inGutter.push({ y: mid, n: [i + 1] });
    });
    return { inScan, inGutter };
  })();
  const gutter = ord.inGutter.length ? Math.round(ordPx * 2.6) : 0;
  const doubtMap = useContext(DoubtContext);
  const doubt = active ? scanMarks(active, doubtMap) : [];

  function startPan(e: React.PointerEvent<HTMLDivElement>) {
    if (e.pointerType === "touch") return;
    if (e.button !== 0 && e.button !== 1) return;
    if (e.button === 0 && (drawing || onLasso)) return;
    if ((e.target as Element)?.closest?.(".box-handle, .handle-hit")) return;
    const f = frame.current;
    if (!f) return;
    if (e.button === 1) e.preventDefault();
    pan.current = { id: e.pointerId, x: e.clientX, y: e.clientY, sl: f.scrollLeft, st: f.scrollTop, moved: false };
  }
  function movePan(e: React.PointerEvent<HTMLDivElement>) {
    const p = pan.current, f = frame.current;
    if (!p || !f || p.id !== e.pointerId) return;
    const dx = e.clientX - p.x, dy = e.clientY - p.y;
    if (!p.moved) {
      if (Math.hypot(dx, dy) < 5) return;
      p.moved = true;
      setPanning(true);
      try { f.setPointerCapture(e.pointerId); } catch { /* pointer may have left */ }
    }
    e.preventDefault();
    f.scrollLeft = p.sl - dx;
    f.scrollTop = p.st - dy;
  }
  function endPan(e: React.PointerEvent<HTMLDivElement>) {
    const p = pan.current;
    if (!p || p.id !== e.pointerId) return;
    if (p.moved) {
      suppressClick.current = true;
      setTimeout(() => { suppressClick.current = false; }, 0);
    }
    pan.current = null;
    setPanning(false);
  }

  return (
    // The scan is a picture, not text: it is laid out left to right so scrolling maths is simple.
    <div ref={(el) => { frame.current = el; if (frameRef) frameRef.current = el; }} dir="ltr"
         onPointerDown={startPan} onPointerMove={movePan} onPointerUp={endPan} onPointerCancel={endPan}
         onClickCapture={(e) => { if (suppressClick.current) { e.stopPropagation(); e.preventDefault(); suppressClick.current = false; } }}
         className={`relative min-h-0 flex-1 overflow-auto border border-line bg-scan ${drawing || onLasso ? "cursor-crosshair" : panning ? "cursor-grabbing select-none" : "cursor-grab"}`}>
      <div className="relative" style={{ width: `${effZoom * 100}%`, paddingInlineEnd: gutter }}>
        <div className="relative">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={src} alt="סריקת העמוד" className="block h-auto w-full max-w-none select-none" draggable={false} />
        <svg ref={svg} viewBox={`0 0 ${width} ${height}`} className={`absolute inset-0 h-full w-full ${marks ? "" : "marks-off"}`} onClick={click}
             role="group" aria-label="השורות על הסריקה" style={onLasso ? { touchAction: "none" } : undefined}
             onPointerDown={onLasso ? (e) => {
               const p = toImage(e);
               if (!p) return;
               e.preventDefault();
               (e.currentTarget as Element).setPointerCapture(e.pointerId);
               setLoop([[Math.round(Math.max(0, Math.min(width, p[0]))), Math.round(Math.max(0, Math.min(height, p[1])))]]);
             } : undefined}
             onPointerMove={onLasso ? (e) => {
               const p = toImage(e);
               if (!p || !loop) return;
               const last = loop[loop.length - 1];
               const q: Point = [Math.round(Math.max(0, Math.min(width, p[0]))), Math.round(Math.max(0, Math.min(height, p[1])))];
               if (Math.hypot(q[0] - last[0], q[1] - last[1]) >= 3 * k) setLoop([...loop, q]);
             } : undefined}
             onPointerUp={onLasso ? () => { if (loop && loop.length >= 3) onLasso(loop); setLoop(null); } : undefined}>
          {lines.map((l, i) => (
            <polygon key={l.id} points={(l.boundary.length ? l.boundary : l.baseline).map((p) => p.join(",")).join(" ")}
                     className={`ln ${l.status === "approved" ? "ln-done" : ""} ${l.source === "manual" ? "ln-manual" : ""} ${l.region === "decoration" ? "ln-deco" : ""} ${l.region === "signature" ? "ln-sig" : ""} ${l.id === activeId ? "ln-on" : ""}`}
                     onClick={(e) => { if (!drawing && !box) { e.stopPropagation(); onPick(l.id); } }}
                     style={drawing || box || outline || onLasso || baseline ? { pointerEvents: "none" } : undefined}>
              <title>{`שורה ${i + 1}`}</title>
            </polygon>
          ))}
          {marks && doubt.map((w, i) => (
            // Under the word, a little below its box: the writing itself stays clear.
            <g key={i}>
              <line className={scanClass(w.level)} x1={w.box[0]} x2={w.box[0] + w.box[2]}
                    y1={w.box[1] + w.box[3] + 6 * k} y2={w.box[1] + w.box[3] + 6 * k} />
              {w.level === "code" && <line className={scanClass(w.level)} x1={w.box[0]} x2={w.box[0] + w.box[2]}
                    y1={w.box[1] + w.box[3] + 10 * k} y2={w.box[1] + w.box[3] + 10 * k} />}
            </g>
          ))}
          {lines.flatMap((l) => (l.marks ?? []).filter((m) => m.box).map((m, j) => (
            // Erased words and holes the editor marked: a frame around the place on the scan.
            <rect key={`${l.id}-t${j}`} className={`tbox-${m.kind}`} x={m.box![0] - 3 * k} y={m.box![1] - 3 * k}
                  width={m.box![2] + 6 * k} height={m.box![3] + 6 * k} rx={2 * k}>
              <title>{markTitle(m)}</title>
            </rect>
          )))}
          {showOrder && ord.inScan.map(({ id, x, y, n }) => (
            <text key={id} className="ord" x={x} y={y} style={{ fontSize: ordFs, strokeWidth: ordFs / 3.5 }}>{n}</text>
          ))}
          {outline && <polygon className="box-edit" points={outline.map((p) => p.join(",")).join(" ")} />}
          {loop && loop.length > 1 && <polyline className="lasso" points={loop.map((p) => p.join(",")).join(" ")} />}
          {baseline && baseline.length >= 2 && onBaselineEnd && (() => {
            const hs = 28 * k;   // the area that can be grabbed; what shows is a thin ring and a dot
            const ends: [0 | 1, Point][] = [[0, baseline[0]], [1, baseline[baseline.length - 1]]];
            const right = baseline[0][0] >= baseline[baseline.length - 1][0] ? 0 : 1;
            const clampPt = (p: Point): Point => [Math.round(Math.max(0, Math.min(width, p[0]))), Math.round(Math.max(0, Math.min(height, p[1])))];
            return (
              <g>
                <polyline className="bl-edit" points={baseline.map((p) => p.join(",")).join(" ")} />
                {ends.map(([which, p]) => (
                  <g key={which}>
                  <circle className="handle-ring" cx={p[0]} cy={p[1]} r={7 * k} />
                  <circle className="handle-dot" cx={p[0]} cy={p[1]} r={1.8 * k} />
                  <circle className="handle-hit" cx={p[0]} cy={p[1]} r={hs / 2}
                          tabIndex={0} role="slider"
                          aria-label={`${which === right ? "תחילת השורה" : "סוף השורה"}: קצה קו הכתיבה. גרור עד המילה, או הזז בחצים`}
                          aria-valuenow={Math.round(p[0])}
                          style={{ cursor: "move", touchAction: "none" }}
                          onPointerDown={(e) => { e.preventDefault(); e.stopPropagation(); (e.target as Element).setPointerCapture(e.pointerId); endDrag.current = which; }}
                          onPointerMove={(e) => { const q = toImage(e); if (endDrag.current === which && q) onBaselineEnd(which, clampPt(q), false); }}
                          onPointerUp={(e) => { const q = toImage(e); if (endDrag.current === which && q) onBaselineEnd(which, clampPt(q), true); endDrag.current = null; }}
                          onKeyDown={(e) => {
                            const step = e.shiftKey ? 12 : 3;
                            const d = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key];
                            if (!d) return;
                            e.preventDefault(); e.stopPropagation();
                            onBaselineEnd(which, clampPt([p[0] + d[0], p[1] + d[1]]), true);
                          }} />
                  </g>
                ))}
              </g>
            );
          })()}
          {drawing && drawing.length === 1 && <circle cx={drawing[0][0]} cy={drawing[0][1]} r={8} fill="var(--accent)" />}
          {box && onBox && (() => {
            const [tr, tl, bl, br] = box;
            const mid = (a: Point, b: Point) => ({ x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2 });
            const hs = 11 * k; // handle size: 11 screen pixels, hollow, so the writing shows through
            const handles: { edge: string; x: number; y: number; label: string; cursor: string }[] = [
              { edge: "e", ...mid(tr, br), label: "הקצה הימני (תחילת השורה)", cursor: "ew-resize" },
              { edge: "w", ...mid(tl, bl), label: "הקצה השמאלי (סוף השורה)", cursor: "ew-resize" },
              { edge: "n", ...mid(tr, tl), label: "הקצה העליון", cursor: "ns-resize" },
              { edge: "s", ...mid(bl, br), label: "הקצה התחתון", cursor: "ns-resize" },
              { edge: "ne", x: tr[0], y: tr[1], label: "הפינה הימנית העליונה, זזה לבד", cursor: "move" },
              { edge: "nw", x: tl[0], y: tl[1], label: "הפינה השמאלית העליונה, זזה לבד", cursor: "move" },
              { edge: "se", x: br[0], y: br[1], label: "הפינה הימנית התחתונה, זזה לבד", cursor: "move" },
              { edge: "sw", x: bl[0], y: bl[1], label: "הפינה השמאלית התחתונה, זזה לבד", cursor: "move" },
            ];
            return (
              <g>
                <polygon className="box-edit" points={box.map((p) => p.join(",")).join(" ")} />
                {handles.map((h) => (
                  <rect key={h.edge} className="box-handle" x={h.x - hs / 2} y={h.y - hs / 2} width={hs} height={hs}
                        tabIndex={0} role="slider" aria-label={`${h.label}. החצים מזיזים אותו`} aria-valuenow={Math.round(h.edge.includes("e") || h.edge.includes("w") ? h.x : h.y)}
                        style={{ cursor: h.cursor, touchAction: "none" }}
                        onPointerDown={(e) => {
                          const p = toImage(e);
                          if (!p) return;
                          e.preventDefault(); e.stopPropagation();
                          (e.target as Element).setPointerCapture(e.pointerId);
                          drag.current = { edge: h.edge, start: p, box };
                        }}
                        onPointerMove={(e) => {
                          const d = drag.current, p = toImage(e);
                          if (!d || !p || d.edge !== h.edge) return;
                          onBox(moved(d.box, d.edge, p[0] - d.start[0], p[1] - d.start[1]));
                        }}
                        onPointerUp={() => { drag.current = null; }}
                        onKeyDown={(e) => {
                          const step = e.shiftKey ? 10 : 2;
                          const d = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key];
                          if (!d) return;
                          e.preventDefault(); e.stopPropagation();
                          onBox(moved(box, h.edge, d[0], d[1]));
                        }} />
                ))}
              </g>
            );
          })()}
        </svg>
        {/* The strip beside the scan, for numbers of lines with no room beside them. */}
        {ord.inGutter.map((g) => (
          <span key={g.n.join("-")} className="ord-gutter" aria-hidden="true"
                style={{ top: `${(g.y / height) * 100}%`, fontSize: ordPx, insetInlineStart: "100%" }}>
            {g.n.join(" · ")}
          </span>
        ))}
        </div>
      </div>
    </div>
  );
}
