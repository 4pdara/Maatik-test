import type { Line, Point } from "./types";

export type Box = { x: number; y: number; w: number; h: number };

export function bbox(points: Point[]): Box {
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const x = Math.min(...xs), y = Math.min(...ys);
  return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
}

export const lineBox = (l: Line) => bbox(l.boundary.length ? l.boundary : l.baseline);

/** Side of a line on a page with two columns: full width, right column or left column.
 *  (By width and side: full lines, and the rest by which half they stand in. The reading
 *  order itself is columnOrder.) Same rule as engine columns.kinds. */
export function columnKinds(lines: Line[]): Map<string, "full" | "R" | "L"> {
  const out = new Map<string, "full" | "R" | "L">();
  if (!lines.length) return out;
  const boxes = lines.map(lineBox);
  const lefts = boxes.map((b) => b.x).sort((a, b) => a - b);
  const rights = boxes.map((b) => b.x + b.w).sort((a, b) => a - b);
  const tl = lefts[Math.floor(lefts.length / 10)];
  const tr = rights[Math.floor((rights.length * 9) / 10)];
  const width = Math.max(tr - tl, 1), mid = (tl + tr) / 2;
  lines.forEach((l, i) => {
    const b = boxes[i];
    // A column the person set on the line wins (the owner, 15.12.2026: per line, not per page).
    out.set(l.id, l.column ?? (b.w >= 0.75 * width ? "full" : b.x + b.w / 2 >= mid ? "R" : "L"));
  });
  return out;
}

/** A line drawn in the editor: a baseline between two clicks, and a box above it as tall as a typical line. */
export function drawnLine(a: Point, b: Point, lines: Line[]): { baseline: Point[]; boundary: Point[] } {
  const heights = lines.map((l) => lineBox(l).h).filter((h) => h > 0).sort((x, y) => x - y);
  const h = heights.length ? heights[Math.floor(heights.length / 2)] : 50;
  const [p, q] = a[0] <= b[0] ? [a, b] : [b, a];
  const r = (v: number) => Math.round(v);
  const baseline: Point[] = [[r(p[0]), r(p[1])], [r(q[0]), r(q[1])]];
  const up = r(h * 0.8), down = r(h * 0.2);
  const boundary: Point[] = [
    [r(p[0]), r(p[1] - up)], [r(q[0]), r(q[1] - up)], [r(q[0]), r(q[1] + down)], [r(p[0]), r(p[1] + down)],
  ];
  return { baseline, boundary };
}

export function clampPoint(p: Point, w: number, h: number): Point {
  return [Math.max(0, Math.min(w, Math.round(p[0]))), Math.max(0, Math.min(h, Math.round(p[1])))];
}

const ri = (v: number) => Math.round(v);

/** Convex hull of points (monotone chain), counter-clockwise. */
function hull(points: Point[]): Point[] {
  const pts = [...points].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (pts.length < 3) return pts;
  const cross = (o: Point, a: Point, b: Point) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lower: Point[] = [], upper: Point[] = [];
  for (const p of pts) { while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], p) <= 0) lower.pop(); lower.push(p); }
  for (const p of [...pts].reverse()) { while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], p) <= 0) upper.pop(); upper.push(p); }
  return lower.slice(0, -1).concat(upper.slice(0, -1));
}

/** Two pieces of one line in reading order: side by side, the right one first; otherwise by order. */
export function readingPair(a: Line, b: Line): [Line, Line] {
  // Same row when the baselines are at about the same height (outlines of neighbouring rows
  // overlap, so they cannot tell).
  const A = lineBox(a), B = lineBox(b);
  const baseY = (l: Line) => l.baseline.reduce((s, p) => s + p[1], 0) / Math.max(l.baseline.length, 1);
  if (Math.abs(baseY(a) - baseY(b)) < 0.4 * Math.min(A.h, B.h)) return A.x + A.w / 2 >= B.x + B.w / 2 ? [a, b] : [b, a];
  return a.order <= b.order ? [a, b] : [b, a];
}

/** One line made of two that the engine cut apart: the outline around both, one baseline. */
export function mergedGeometry(a: Line, b: Line): { baseline: Point[]; boundary: Point[] } {
  const baseline = [...a.baseline, ...b.baseline].sort((p, q) => p[0] - q[0]).map(([x, y]) => [ri(x), ri(y)] as Point);
  const boundary = hull([...(a.boundary.length ? a.boundary : a.baseline), ...(b.boundary.length ? b.boundary : b.baseline)])
    .map(([x, y]) => [ri(x), ri(y)] as Point);
  return { baseline, boundary };
}

/** Clip a polygon to one side of the vertical line x = X (Sutherland–Hodgman). */
function clip(poly: Point[], X: number, keepRight: boolean): Point[] {
  const inside = (p: Point) => (keepRight ? p[0] >= X : p[0] <= X);
  const out: Point[] = [];
  poly.forEach((cur, i) => {
    const prev = poly[(i + poly.length - 1) % poly.length];
    const cross = (): Point => { const t = (X - prev[0]) / (cur[0] - prev[0]); return [X, prev[1] + t * (cur[1] - prev[1])]; };
    if (inside(cur)) { if (!inside(prev)) out.push(cross()); out.push(cur); }
    else if (inside(prev)) out.push(cross());
  });
  return out.map(([x, y]) => [ri(x), ri(y)] as Point);
}

function baselineAt(baseline: Point[], X: number): number {
  const pts = [...baseline].sort((a, b) => a[0] - b[0]);
  for (let i = 1; i < pts.length; i++) {
    const [p, q] = [pts[i - 1], pts[i]];
    if (X >= p[0] && X <= q[0]) return p[1] + ((X - p[0]) / Math.max(q[0] - p[0], 1)) * (q[1] - p[1]);
  }
  return pts[X < pts[0][0] ? 0 : pts.length - 1][1];
}

/** A line cut in two at x = X: the right piece (read first) and the left piece, or null when
 *  the cut is too near an end to leave two real pieces. */
export function splitGeometry(l: Line, X: number): { right: { baseline: Point[]; boundary: Point[] }; left: { baseline: Point[]; boundary: Point[] } } | null {
  const b = lineBox(l);
  if (X <= b.x + 10 || X >= b.x + b.w - 10) return null;
  const pts = [...l.baseline].sort((p, q) => p[0] - q[0]);
  const y = ri(baselineAt(pts, X));
  const left: Point[] = [...pts.filter((p) => p[0] < X), [ri(X), y]];
  const right: Point[] = [[ri(X), y], ...pts.filter((p) => p[0] > X)];
  const poly = l.boundary.length ? l.boundary : l.baseline;
  const L = clip(poly, X, false), R = clip(poly, X, true);
  if (left.length < 2 || right.length < 2 || L.length < 3 || R.length < 3) return null;
  return { right: { baseline: right, boundary: R }, left: { baseline: left, boundary: L } };
}

/** The text of a line cut at x = X: by the engine's word boxes while the text is still the
 *  engine's, otherwise at the space nearest the same share of the line. */
export function splitText(l: Line, X: number): [string, string] {
  if (l.text === l.engine_text && l.words.length && l.words.every((w) => w.box)) {
    const right = l.words.filter((w) => w.box![0] + w.box![2] / 2 >= X).map((w) => w.text);
    const left = l.words.filter((w) => w.box![0] + w.box![2] / 2 < X).map((w) => w.text);
    return [right.join(" "), left.join(" ")];
  }
  const b = lineBox(l);
  const share = (b.x + b.w - X) / Math.max(b.w, 1);
  const words = l.text.split(/\s+/).filter(Boolean);
  if (words.length < 2) return [l.text, ""];
  const cut = Math.min(words.length - 1, Math.max(1, Math.round(words.length * share)));
  return [words.slice(0, cut).join(" "), words.slice(cut).join(" ")];
}

/** The fold of a scan of two pages side by side: an x between 30% and 70% of the text's width
 *  that no line crosses, with a band at least 1.5% of the width empty around it and five lines
 *  or more on each side. null for a single page. Same rule as engine layout.fold. */
export function foldX(lines: Line[]): number | null {
  const body = lines.filter((l) => l.region !== "decoration" && l.baseline.length);
  if (body.length < 10) return null;
  const spans = body.map((l) => { const b = lineBox(l); return [b.x, b.x + b.w] as [number, number]; });
  const lo = Math.min(...spans.map((s) => s[0])), hi = Math.max(...spans.map((s) => s[1]));
  const W = Math.max(hi - lo, 1);
  let best: [number, number] | null = null;  // [x, width of the empty band]
  const step = Math.max(2, Math.round(W / 400));
  let start: number | null = null;
  for (let x = lo + 0.3 * W; x <= lo + 0.7 * W + step; x += step) {
    const free = x <= lo + 0.7 * W && !spans.some(([a, b]) => a < x && b > x);
    if (free && start === null) start = x;
    if (!free && start !== null) {
      const width = x - start;
      if (!best || width > best[1]) best = [(start + x - step) / 2, width];
      start = null;
    }
  }
  if (!best || best[1] < 0.015 * W) return null;
  const X = best[0];
  const right = spans.filter(([a]) => a >= X).length, left = spans.filter(([, b]) => b <= X).length;
  return right >= 5 && left >= 5 ? Math.round(X) : null;
}

/** The lines of each page of the scan, right page first (one group for a single page). */
export function pagesOfScan<T extends Line>(lines: T[]): T[][] {
  const X = foldX(lines);
  if (X === null) return [lines];
  const right = lines.filter((l) => !l.baseline.length || lineBox(l).x + lineBox(l).w / 2 >= X);
  return [right, lines.filter((l) => !right.includes(l))];
}

/** Reading order of a page: each page of the scan (right page first), each by blockOrder.
 *  Page numbers and catchwords go above or below their page's text by where they stand, notes
 *  in the margin after their page's text. Specks ("decoration") go after the text, lines
 *  written sideways after the text in the order they have, and lines with no place on the scan
 *  keep their place at the end. Same rule as engine/maatik_engine/layout.py (reading_order,
 *  column_order, block_order); keep the two in step. Returns the lines with "order" renumbered. */
export function columnOrder(lines: Line[]): Line[] {
  const sorted = [...lines].sort((a, b) => a.order - b.order);
  const placed = sorted.filter((l) => l.baseline.length && (l.boundary.length || l.baseline.length));
  const rest = sorted.filter((l) => !placed.includes(l));
  const top = (l: Line) => Math.min(...l.baseline.map((p) => p[1]));
  // Lines written up or down the page (sideways writing in a margin) come after the text, in
  // the order they have. Same rule as layout.is_sideways in the engine.
  const sideways = (l: Line) => l.baseline.length >= 2
    && Math.abs(l.baseline[l.baseline.length - 1][1] - l.baseline[0][1]) > Math.abs(l.baseline[l.baseline.length - 1][0] - l.baseline[0][0]);
  const side = placed.filter((l) => l.region !== "decoration" && sideways(l));
  const text = placed.filter((l) => l.region !== "decoration" && !sideways(l));
  const decor = placed.filter((l) => l.region === "decoration").sort((a, b) => top(a) - top(b));
  return afterTheirLine([...scanOrder(text), ...side, ...decor, ...rest]);
}

/** The line a word between the lines belongs to ("of"), if it is still on the page. */
export function attachedTo(l: Line, ids: Set<string>): string | null {
  return l.region === "interlinear" && l.of && l.of !== l.id && ids.has(l.of) ? l.of : null;
}

/** The lines in the same order, except that a word between the lines that belongs to a line comes
 *  right after it; "order" renumbered. Same rule as layout.after_their_line in the engine. */
export function afterTheirLine(lines: Line[]): Line[] {
  const ids = new Set(lines.map((l) => l.id));
  const attached = new Map<string, Line[]>();
  for (const l of lines) {
    const of = attachedTo(l, ids);
    if (of) attached.set(of, [...(attached.get(of) ?? []), l]);
  }
  const out: Line[] = [];
  const placed = new Set<string>();
  const put = (l: Line) => {
    if (placed.has(l.id)) return;
    placed.add(l.id);
    out.push(l);
    for (const a of attached.get(l.id) ?? []) put(a);
  };
  for (const l of lines) if (!attachedTo(l, ids)) put(l);
  for (const l of lines) if (!placed.has(l.id)) { placed.add(l.id); out.push(l); } // a loop: kept where it was
  return out.map((l, i) => ({ ...l, order: i }));
}

// Lines that are not running text: placed around the text, never used to find the columns.
const ASIDE = new Set(["folio", "catchword", "margin"]);
const xspan = (l: Line): [number, number] => { const b = lineBox(l); return [b.x, b.x + b.w]; };
const midX = (l: Line) => { const [a, b] = xspan(l); return (a + b) / 2; };
/** The height of a line: the middle of its baseline (the boundary if it has none). */
const yOf = (l: Line) => { const p = l.baseline.length ? l.baseline : l.boundary; return p.length ? p.reduce((s, q) => s + q[1], 0) / p.length : 0; };
/** The height of a line's baseline at x (its nearest end outside it): a slanted scan. */
function yAt(l: Line, x: number): number {
  const pts = [...(l.baseline.length ? l.baseline : l.boundary)].sort((a, b) => a[0] - b[0]);
  if (!pts.length) return 0;
  if (x <= pts[0][0]) return pts[0][1];
  for (let i = 0; i + 1 < pts.length; i++) {
    const [ax, ay] = pts[i], [bx, by] = pts[i + 1];
    if (ax <= x && x <= bx) return ay + ((x - ax) / Math.max(bx - ax, 1)) * (by - ay);
  }
  return pts[pts.length - 1][1];
}
const byY = (a: Line, b: Line) => yOf(a) - yOf(b);

/** Text lines of a scan: the right page, then the left (layout.column_order). */
function scanOrder(lines: Line[]): Line[] {
  const core = lines.filter((l) => !ASIDE.has(l.region));
  if (!core.length) return [...lines].sort(byY);
  const X = foldX(core);
  const pages = X === null ? [lines] : [lines.filter((l) => midX(l) >= X), lines.filter((l) => midX(l) < X)];
  const spacing = rowSpacing(core);
  const out: Line[] = [];
  for (const page of pages) {
    const text = page.filter((l) => !ASIDE.has(l.region));
    if (!text.length) { out.push(...[...page].sort(byY)); continue; }
    const ys = text.map(yOf);
    const half = (Math.min(...ys) + Math.max(...ys)) / 2;
    const furn = page.filter((l) => l.region === "folio" || l.region === "catchword");
    out.push(...furn.filter((l) => yOf(l) < half).sort(byY), ...blockOrder(text, spacing),
             ...page.filter((l) => l.region === "margin").sort(byY), ...furn.filter((l) => yOf(l) >= half).sort(byY));
  }
  return out;
}

/** The usual distance between one row of writing and the next: for each line, the nearest
 *  line below it in the same place across (columns side by side do not count), the median. */
function rowSpacing(lines: Line[]): number {
  const spans = lines.map(xspan), ys = lines.map(yOf);
  const steps: number[] = [];
  lines.forEach((_, i) => {
    const [a, b] = spans[i];
    let best = Infinity;
    lines.forEach((__, j) => {
      const d = ys[j] - ys[i];
      if (d > 8 && Math.min(b, spans[j][1]) - Math.max(a, spans[j][0]) > 0.3 * Math.min(b - a, spans[j][1] - spans[j][0])) best = Math.min(best, d);
    });
    if (best < Infinity) steps.push(best);
  });
  if (!steps.length) return 60;
  steps.sort((p, q) => p - q);
  return Math.max(steps[Math.floor(steps.length / 2)], 12);
}

/** How far a's writing is below b's where they meet: at the middle of the part they share
 *  across, or, side by side, at their facing ends (a slanted scan lowers one end of a row). */
function yDiff(a: Line, b: Line): number {
  const [a0, a1] = xspan(a), [b0, b1] = xspan(b);
  const lo = Math.max(a0, b0), hi = Math.min(a1, b1);
  if (hi > lo) { const x = (lo + hi) / 2; return yAt(a, x) - yAt(b, x); }
  if (a0 >= b1) return yAt(a, a0) - yAt(b, b1);
  return yAt(a, a1) - yAt(b, b0);
}
function overlaps(a: Line, b: Line): boolean {
  const [a0, a1] = xspan(a), [b0, b1] = xspan(b);
  return Math.min(a1, b1) - Math.max(a0, b0) > 0.3 * Math.min(a1 - a0, b1 - b0);
}

/** Top to bottom by rows; pieces of one row (side by side, at the same height) right to left.
 *  Heights are compared where two lines meet, so a slanted row stays one row. */
function rowsOrder(lines: Line[], spacing: number): Line[] {
  const cmp = (a: Line, b: Line) => { const d = overlaps(a, b) ? yDiff(a, b) : yOf(a) - yOf(b); return Math.sign(d); };
  const rightFirst = (r: Line[]) => [...r].sort((p, q) => midX(q) - midX(p));
  const out: Line[] = [];
  let row: Line[] = [];
  for (const l of [...lines].sort(byY).sort(cmp)) {
    if (row.length) {
      const near = row.reduce((m, q) => (Math.abs(midX(q) - midX(l)) < Math.abs(midX(m) - midX(l)) ? q : m));
      if (row.some((q) => overlaps(l, q)) || Math.abs(yDiff(l, near)) > 0.45 * spacing) { out.push(...rightFirst(row)); row = []; }
    }
    row.push(l);
  }
  return [...out, ...rightFirst(row)];
}

/** How far past a gap a line must reach, on both sides, to run across it: a line of one
 *  column that sticks out a little into the gap does not. */
function reach(spans: [number, number][]): number {
  const lo = Math.min(...spans.map((s) => s[0])), hi = Math.max(...spans.map((s) => s[1]));
  const widths = spans.map(([a, b]) => b - a).sort((p, q) => p - q);
  return Math.max(0.01 * (hi - lo), 0.08 * widths[Math.floor(widths.length / 2)]);
}

/** The x of a gap between columns (or between a column and a window beside it): where pieces
 *  side by side on one row leave a gap at the same x on three rows or more, or on two rows next
 *  to each other when both edges of the gap line up and every piece beside it is a real
 *  column's width (a window of two lines beside the text). Of all such gaps, the one fewest
 *  lines run across, then the one most rows show. null for one column. Same as layout.find_gutter. */
function findGutter(lines: Line[], spacing: number): number | null {
  if (lines.length < 6) return null;
  const spans = lines.map(xspan), ys = lines.map(yOf);
  const lo = Math.min(...spans.map((s) => s[0])), hi = Math.max(...spans.map((s) => s[1]));
  const W = Math.max(hi - lo, 1);
  const gaps: [number, number, number, number][] = [];  // left end, right end, height, narrower piece
  const order = lines.map((_, i) => i).sort((i, j) => ys[i] - ys[j]);
  for (let n = 0; n < order.length; n++) {
    const i = order[n];
    for (const j of order.slice(n + 1)) {
      if (ys[j] - ys[i] > 0.45 * spacing) break;
      let [a1, b1] = spans[i], [a2, b2] = spans[j];
      if (a1 > a2) [a1, b1, a2, b2] = [a2, b2, a1, b1];
      if (a2 - b1 < -0.01 * W) continue;
      if (lines.some((_, k) => k !== i && k !== j && Math.abs(ys[k] - ys[i]) <= 0.45 * spacing && spans[k][0] < a2 && spans[k][1] > b1)) continue;
      gaps.push([b1, a2, (ys[i] + ys[j]) / 2, Math.min(b1 - a1, b2 - a2)]);
    }
  }
  if (gaps.length < 2) return null;
  const tol = reach(spans);
  let best: { key: [number, number]; x: number } | null = null;
  for (const [g0, g1] of gaps) {
    const x = (g0 + g1) / 2;
    let rows = new Set(gaps.filter((g) => g[0] - 0.01 * W <= x && x <= g[1] + 0.01 * W).map((g) => Math.round(g[2] / (0.5 * spacing))));
    if (rows.size < 3) {
      const at = gaps.filter((g) => g[0] - 0.04 * W <= x && x <= g[1] + 0.04 * W);
      rows = new Set(at.map((g) => Math.round(g[2] / (0.5 * spacing))));
      if (rows.size !== 2 || at.length !== 2) continue;
      const [r0, r1] = [...rows].sort((p, q) => p - q);
      if (!(r1 - r0 <= 3 && at.every((g) => g[3] >= 0.15 * W)
            && Math.abs(at[0][0] - at[1][0]) <= 0.04 * W && Math.abs(at[0][1] - at[1][1]) <= 0.04 * W)) continue;
    }
    const cross = spans.filter(([a, b]) => a < x - tol && b > x + tol).length;
    const key: [number, number] = [cross, -rows.size];
    if (!best || key[0] < best.key[0] || (key[0] === best.key[0] && key[1] < best.key[1])) best = { key, x };
  }
  return best ? best.x : null;
}

/** Reading order of the text lines of one page, right to left and top to bottom. Where the page
 *  has a gap between columns, the lines that run across it cut the page into bands; in each band
 *  the part right of the gap is read before the part left of it, each part ordered the same way
 *  again (a window inside a column). A narrow strip of notes on the right is read after the
 *  text beside it. With no gap: rows top to bottom, pieces of a row right to left.
 *  Same rule as layout.block_order. */
function blockOrder(lines: Line[], spacing: number, depth = 0): Line[] {
  const X = depth < 8 ? findGutter(lines, spacing) : null;
  if (X === null) return rowsOrder(lines, spacing);
  const tol = reach(lines.map(xspan));
  const across = lines.filter((l) => xspan(l)[0] < X - tol && xspan(l)[1] > X + tol).sort(byY);
  const bands: Line[][] = across.map(() => []).concat([[]]);
  for (const l of lines) {
    if (across.includes(l)) continue;
    const cx = midX(l);
    bands[across.filter((a) => yAt(a, cx) < yOf(l)).length].push(l);
  }
  const width = (ls: Line[]) => Math.max(...ls.map((l) => xspan(l)[1])) - Math.min(...ls.map((l) => xspan(l)[0]));
  const out: Line[] = [];
  bands.forEach((band, k) => {
    const right = band.filter((l) => midX(l) >= X), left = band.filter((l) => midX(l) < X);
    const parts = right.length && left.length && width(right) < 0.35 * width(left) ? [left, right] : [right, left];
    for (const part of parts) {
      if (part.length) out.push(...(part.length < lines.length ? blockOrder(part, spacing, depth + 1) : rowsOrder(part, spacing)));
    }
    if (k < across.length) out.push(across[k]);
  });
  return out;
}

/** Whether the lines are already in column order (same sequence of ids). */
export function inColumnOrder(lines: Line[]): boolean {
  const now = [...lines].sort((a, b) => a.order - b.order).map((l) => l.id);
  const col = columnOrder(lines).map((l) => l.id);
  return now.every((id, i) => id === col[i]);
}

/** The x of the gap between two columns: where pieces side by side on the same row leave the
 *  same gap on three rows or more. null on a page with one column. */
export function gutterX(lines: Line[], pageWidth: number): number | null {
  const body = lines.filter((l) => l.region === "main" && l.baseline.length);
  const box = new Map(body.map((l) => [l.id, lineBox(l)]));
  const baseY = (l: Line) => l.baseline.reduce((s, p) => s + p[1], 0) / l.baseline.length;
  const mids: number[] = [];
  for (let i = 0; i < body.length; i++) {
    for (let j = i + 1; j < body.length; j++) {
      let A = box.get(body[i].id)!, B = box.get(body[j].id)!;
      let a = body[i], b = body[j];
      if (A.x < B.x) { [a, b] = [b, a]; [A, B] = [B, A]; }
      if (Math.abs(baseY(a) - baseY(b)) >= 0.45 * Math.min(A.h, B.h)) continue;
      const gap = A.x - (B.x + B.w);
      if (gap < -0.05 * Math.min(A.w, B.w) || gap > 0.45 * pageWidth) continue;
      mids.push((A.x + B.x + B.w) / 2);
    }
  }
  let best: number[] = [];
  for (const m of mids) {
    const near = mids.filter((n) => Math.abs(n - m) < 0.04 * pageWidth);
    if (near.length > best.length) best = near;
  }
  if (best.length < 3) return null;
  best.sort((a, b) => a - b);
  return Math.round(best[Math.floor(best.length / 2)]);
}

/** Whether the page has two columns: at least three lines in each column, and the narrow
 *  column lines are at least a quarter of the lines. */
export function isTwoColumns(lines: Line[]): boolean {
  const kinds = [...columnKinds(lines.filter((l) => l.region === "main")).values()];
  const r = kinds.filter((k) => k === "R").length, l = kinds.filter((k) => k === "L").length;
  return r >= 3 && l >= 3 && r + l >= 0.25 * kinds.length;
}

/** The gap between the columns on a two-column page, even when the columns are ragged (their
 *  edges do not line up row by row): between where most right-column lines start and where
 *  most left-column lines end. null on a page with one column. */
export function columnGap(lines: Line[], pageWidth: number): number | null {
  // Only on a page with two columns: on one column, gaps lining up on a few rows (a margin note,
  // windows) are not a gutter. Same rule as engine/maatik_engine/columns.py.
  if (!isTwoColumns(lines)) return null;
  const exact = gutterX(lines, pageWidth);
  if (exact !== null) return exact;
  const body = lines.filter((l) => l.region === "main" && l.baseline.length);
  const kinds = columnKinds(body);
  const rStarts = body.filter((l) => kinds.get(l.id) === "R").map((l) => lineBox(l).x).sort((a, b) => a - b);
  const lEnds = body.filter((l) => kinds.get(l.id) === "L").map((l) => lineBox(l).x + lineBox(l).w).sort((a, b) => a - b);
  const r = rStarts[Math.floor(rStarts.length * 0.2)], l = lEnds[Math.floor((lEnds.length - 1) * 0.8)];
  return Math.round((r + l) / 2);
}

/** Where a line's words leave a space much wider than its other spaces (1.6 times the usual
 *  space, and half a word high at least): the middle x of each such space. From the engine's
 *  word boxes. */
function wideSpaces(l: Line): number[] {
  const boxes = l.words.filter((w) => w.box).map((w) => w.box!).sort((p, q) => p[0] - q[0]);
  if (boxes.length < 3) return [];
  const gaps = boxes.slice(1).map((bx, i) => [boxes[i][0] + boxes[i][2], bx[0]] as [number, number]);
  const sizes = gaps.map(([a, b]) => b - a).filter((g) => g > 0).sort((p, q) => p - q);
  const usual = sizes.length ? sizes[Math.floor(sizes.length / 2)] : 0;
  const high = [...boxes.map((bx) => bx[3])].sort((p, q) => p - q)[Math.floor(boxes.length / 2)];
  return gaps.filter(([a, b]) => b - a >= Math.max(1.6 * usual, 0.5 * high)).map(([a, b]) => (a + b) / 2);
}

/** Two columns on part of a page only (a poem beside its commentary at the top, full lines
 *  below: Birdugo p. 26, 09.12.2026). Evidence at one x: rows where the engine found the two
 *  columns as separate lines (one at least), and lines with a space there much wider than their
 *  other spaces. Real columns make a block of rows one under the other; a window in the writing
 *  or a wide space in one line makes rows here and there (Ibn Danan p. 12, rows 4 and 14). So
 *  only a block counts: three rows or more, none more than two and a half lines from the next.
 *  The x of the gap and the rows of the block (y from-to), or null. */
export function partialGap(lines: Line[], pageWidth: number): { x: number; y0: number; y1: number } | null {
  const body = lines.filter((l) => l.region === "main" && l.baseline.length);
  const box = new Map(body.map((l) => [l.id, lineBox(l)]));
  const baseY = (l: Line) => l.baseline.reduce((s, p) => s + p[1], 0) / l.baseline.length;
  const pairs: { x: number; y: number }[] = [];
  for (let i = 0; i < body.length; i++) {
    for (let j = i + 1; j < body.length; j++) {
      let A = box.get(body[i].id)!, B = box.get(body[j].id)!;
      let a = body[i], b = body[j];
      if (A.x < B.x) { [a, b] = [b, a]; [A, B] = [B, A]; }
      if (Math.abs(baseY(a) - baseY(b)) >= 0.45 * Math.min(A.h, B.h)) continue;
      const gap = A.x - (B.x + B.w);
      if (gap < -0.05 * Math.min(A.w, B.w) || gap > 0.15 * pageWidth) continue;
      pairs.push({ x: (A.x + B.x + B.w) / 2, y: (baseY(a) + baseY(b)) / 2 });
    }
  }
  if (!pairs.length) return null;
  const ys = body.map(baseY).sort((p, q) => p - q);
  const steps = ys.slice(1).map((y, i) => y - ys[i]).filter((d) => d > 10).sort((p, q) => p - q);
  const spacing = steps.length ? steps[Math.floor(steps.length / 2)] : 60;
  const all = [...pairs, ...body.flatMap((l) => wideSpaces(l).map((x) => ({ x, y: baseY(l) })))];
  let best: { x: number; y: number }[] = [];
  for (const m of pairs) {
    const near = all.filter((n) => Math.abs(n.x - m.x) < 0.03 * pageWidth).sort((p, q) => p.y - q.y);
    // The block of rows one under the other that holds this pair.
    let block: { x: number; y: number }[] = [];
    let cur: { x: number; y: number }[] = [];
    for (const n of near) {
      if (cur.length && n.y - cur[cur.length - 1].y > 2.5 * spacing) cur = [];
      cur.push(n);
      if (cur.includes(m)) block = cur;
    }
    const rows = new Set(block.map((n) => Math.round(n.y / (0.5 * spacing)))).size;
    if (rows >= 3 && block.length > best.length) best = block;
  }
  if (!best.length) return null;
  const xs = best.map((n) => n.x).sort((p, q) => p - q);
  return { x: Math.round(xs[Math.floor(xs.length / 2)]), y0: best[0].y - spacing, y1: best[best.length - 1].y + spacing };
}

/** Of `ids` (lines across the gap at X), those whose rows nearby show the gap too: within
 *  three lines above or below, two rows or more where the engine found the columns apart or a
 *  line has a wide space at the same x. A real gap between columns runs down the page; a
 *  window or a wide space in one line of a page of one column does not (09.12.2026: five lines
 *  on pages of one column, Dsali 4, Toledano 1, Ibn Danan 5, Chiki 2, were taken as across). */
export function backedAcross(lines: Line[], X: number, ids: string[]): string[] {
  const body = lines.filter((l) => l.region === "main" && l.baseline.length);
  if (!ids.length || !body.length) return [];
  const box = new Map(body.map((l) => [l.id, lineBox(l)]));
  const baseY = (l: Line) => l.baseline.reduce((s, p) => s + p[1], 0) / l.baseline.length;
  const lo = Math.min(...body.map((l) => box.get(l.id)!.x)), hi = Math.max(...body.map((l) => box.get(l.id)!.x + box.get(l.id)!.w));
  const near = 0.03 * Math.max(hi - lo, 1);
  const ys = body.map(baseY).sort((p, q) => p - q);
  const steps = ys.slice(1).map((y, i) => y - ys[i]).filter((d) => d > 10).sort((p, q) => p - q);
  const spacing = steps.length ? steps[Math.floor(steps.length / 2)] : 60;
  // Rows that show the gap at X.
  const rows: { y: number; id: string }[] = [];
  for (const l of body) {
    const b = box.get(l.id)!;
    if (wideSpaces(l).some((x) => Math.abs(x - X) < near)) rows.push({ y: baseY(l), id: l.id });
    // A line of the right column that starts at the gap, or of the left column that ends there.
    else if ((Math.abs(b.x - X) < 3 * near && b.x >= X - near) || (Math.abs(b.x + b.w - X) < 3 * near && b.x + b.w <= X + near)) rows.push({ y: baseY(l), id: l.id });
  }
  return ids.filter((id) => {
    const l = body.find((x) => x.id === id);
    if (!l) return false;
    const y = baseY(l);
    const others = new Set(rows.filter((r) => r.id !== id && Math.abs(r.y - y) <= 3 * spacing).map((r) => Math.round(r.y / (0.5 * spacing))));
    return others.size >= 2;
  });
}

/** The gap between the columns of each page of the scan that has two columns, with that
 *  page's lines and the lines that run across it. Where the columns cover part of the page
 *  only, only the lines in that part count. Empty when no page of the scan has two columns. */
export function columnGaps(lines: Line[], pageWidth: number): { x: number; lines: Line[]; across: string[] }[] {
  const out: { x: number; lines: Line[]; across: string[] }[] = [];
  const baseY = (l: Line) => l.baseline.reduce((s, p) => s + p[1], 0) / l.baseline.length;
  for (const half of pagesOfScan(lines)) {
    const x = columnGap(half, pageWidth);
    if (x !== null) { out.push({ x, lines: half, across: backedAcross(half, x, acrossColumns(half, x)) }); continue; }
    const part = partialGap(half, pageWidth);
    if (!part) continue;
    const band = half.filter((l) => l.baseline.length && baseY(l) >= part.y0 && baseY(l) <= part.y1);
    out.push({ x: part.x, lines: half, across: backedAcross(half, part.x, acrossGutter(band, part.x)) });
  }
  return out;
}

/** Whether any page of the scan has two columns. */
export function hasTwoColumns(lines: Line[]): boolean {
  return pagesOfScan(lines).some((half) => isTwoColumns(half));
}

/** Lines that run across the gap between the columns (the engine took a line of each column
 *  as one): they reach well into both columns, and no word the engine read sits on the gap. */
export function acrossGutter(lines: Line[], X: number): string[] {
  const body = lines.filter((l) => l.region === "main" && l.baseline.length);
  const widths = body.map((l) => lineBox(l).w).sort((a, b) => a - b);
  const typical = widths.length ? widths[Math.floor(widths.length / 2)] : 0;
  const reach = Math.max(30, 0.15 * typical);
  return body.filter((l) => {
    const b = lineBox(l);
    if (b.x > X - reach || b.x + b.w < X + reach) return false;
    // The engine's word boxes are where it read the words on this same line (also after the
    // text was corrected). A word on the gap: one line. Otherwise the space the gap falls in
    // must be wider than the spaces between words: a full-width line (a heading, text above
    // the columns) has ordinary spaces all along (Birdugo, 09.12.2026).
    const boxes = l.words.filter((w) => w.box).map((w) => w.box!).sort((p, q) => p[0] - q[0]);
    if (!boxes.length) return true;
    if (boxes.some(([x, , w]) => x + 4 < X && x + w - 4 > X)) return false;
    const spaces = boxes.slice(1).map((bx, i) => bx[0] - (boxes[i][0] + boxes[i][2])).filter((g) => g > 0).sort((p, q) => p - q);
    const typicalSpace = spaces.length ? spaces[Math.floor(spaces.length / 2)] : 0;
    const before = boxes.filter(([x, , w]) => x + w <= X + 4).map(([x, , w]) => x + w);
    const after = boxes.filter(([x]) => x >= X - 4).map(([x]) => x);
    // Too few words to know what a usual space is: the line runs across.
    if (!before.length || !after.length || spaces.length < 2) return true;
    const gap = Math.min(...after) - Math.max(...before);
    const heights = boxes.map((bx) => bx[3]).sort((p, q) => p - q);
    return gap >= Math.max(1.6 * typicalSpace, 0.5 * heights[Math.floor(heights.length / 2)]);
  }).map((l) => l.id);
}

/** acrossGutter, but only when those lines are the exception (at most 40% of the body lines):
 *  when most lines run across, the page is one column after all. */
export function acrossColumns(lines: Line[], X: number): string[] {
  const ids = acrossGutter(lines, X);
  const body = lines.filter((l) => l.region === "main" && l.baseline.length);
  return ids.length <= 0.4 * body.length ? ids : [];
}

/** Lines the engine cut where the writer left a window (a gap inside a line): pieces on the
 *  same row, side by side, that are really one line. Returns groups of line ids, each in
 *  reading order (right to left). Gaps that line up on several rows are a column gutter
 *  (two columns), not windows, and are left alone. Only body lines are considered. */
export function windowGroups(lines: Line[], pageWidth: number): string[][] {
  const body = lines.filter((l) => l.region === "main" && (l.boundary.length || l.baseline.length));
  if (body.length < 2) return [];
  // On a page with two columns, a line of the right column beside a line of the left one is
  // two lines, not one line with a window, even where the columns are ragged.
  const colGap = isTwoColumns(body) ? columnGap(body, pageWidth) : null;
  const box = new Map(body.map((l) => [l.id, lineBox(l)]));
  const baseY = (l: Line) => l.baseline.length ? l.baseline.reduce((s, p) => s + p[1], 0) / l.baseline.length : box.get(l.id)!.y + box.get(l.id)!.h * 0.8;
  const pairs: { a: Line; b: Line; gap: [number, number] }[] = [];
  for (let i = 0; i < body.length; i++) {
    for (let j = i + 1; j < body.length; j++) {
      let a = body[i], b = body[j];
      let A = box.get(a.id)!, B = box.get(b.id)!;
      if (A.x < B.x) { [a, b] = [b, a]; [A, B] = [B, A]; } // a is the right piece
      const sameRow = Math.abs(baseY(a) - baseY(b)) < 0.45 * Math.min(A.h, B.h);
      const gap: [number, number] = [B.x + B.w, A.x];
      const width = gap[1] - gap[0];
      if (!sameRow || width < -0.05 * Math.min(A.w, B.w) || width > 0.45 * pageWidth) continue;
      if (colGap !== null && colGap > B.x + B.w * 0.5 && colGap < A.x + A.w * 0.5) continue;
      // Nothing else on that row between them.
      const between = body.some((c) => c !== a && c !== b && Math.abs(baseY(c) - baseY(a)) < 0.45 * A.h
        && box.get(c.id)!.x + box.get(c.id)!.w / 2 > gap[0] && box.get(c.id)!.x + box.get(c.id)!.w / 2 < gap[1]);
      if (!between) pairs.push({ a, b, gap });
    }
  }
  // A column gutter: the same gap on three rows or more.
  const mid = (g: [number, number]) => (g[0] + g[1]) / 2;
  const windows = pairs.filter((p) => pairs.filter((q) => Math.abs(mid(q.gap) - mid(p.gap)) < 0.04 * pageWidth).length < 3);
  // Join chains (a line cut by two windows has three pieces).
  const parent = new Map<string, string>();
  const find = (x: string): string => { const p = parent.get(x) ?? x; if (p === x) return x; const r = find(p); parent.set(x, r); return r; };
  windows.forEach(({ a, b }) => parent.set(find(a.id), find(b.id)));
  const groups = new Map<string, Line[]>();
  windows.flatMap(({ a, b }) => [a, b]).forEach((l) => {
    const r = find(l.id);
    const g = groups.get(r) ?? [];
    if (!g.includes(l)) g.push(l);
    groups.set(r, g);
  });
  return [...groups.values()].map((g) => g.sort((x, y) => (box.get(y.id)!.x + box.get(y.id)!.w) - (box.get(x.id)!.x + box.get(x.id)!.w)).map((l) => l.id));
}

// ---------------------------------------------------------------- drawing an area onto a line

/** Where a vertical line at x crosses a polygon's edges: the y's. */
function crossingsAt(poly: Point[], x: number): number[] {
  const ys: number[] = [];
  for (let i = 0; i < poly.length; i++) {
    const a = poly[i], b = poly[(i + 1) % poly.length];
    if ((a[0] <= x && x <= b[0]) || (b[0] <= x && x <= a[0])) {
      if (a[0] === b[0]) ys.push(a[1], b[1]);
      else ys.push(a[1] + ((x - a[0]) / (b[0] - a[0])) * (b[1] - a[1]));
    }
  }
  return ys;
}

function inside(poly: Point[], [x, y]: Point): boolean {
  let hit = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j];
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
  }
  return hit;
}

/** Douglas–Peucker: fewer points along a chain, none further than `tol` from the original. */
function simplify(chain: Point[], tol: number): Point[] {
  if (chain.length < 3) return chain;
  const [a, b] = [chain[0], chain[chain.length - 1]];
  const len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  let far = 0, at = 0;
  for (let i = 1; i < chain.length - 1; i++) {
    const d = Math.abs((b[0] - a[0]) * (a[1] - chain[i][1]) - (a[0] - chain[i][0]) * (b[1] - a[1])) / len;
    if (d > far) { far = d; at = i; }
  }
  if (far <= tol) return [a, b];
  return [...simplify(chain.slice(0, at + 1), tol).slice(0, -1), ...simplify(chain.slice(at), tol)];
}

/** A line's outline with an area the person drew around a word it missed. Column by column
 *  across the page, the new outline runs from the highest to the lowest point of the two, so the
 *  line keeps its own shape where nothing was added and takes in the drawn area where it was.
 *  Null when the drawn area neither touches the line nor overlaps it: an area apart from the
 *  line would join it across whatever lies between them. */
export function addArea(base: Point[], add: Point[]): Point[] | null {
  if (base.length < 3 || add.length < 3) return null;
  const box = (ps: Point[]) => [Math.min(...ps.map((p) => p[0])), Math.min(...ps.map((p) => p[1])),
                                 Math.max(...ps.map((p) => p[0])), Math.max(...ps.map((p) => p[1]))];
  const [ax0, ay0, ax1, ay1] = box(base), [bx0, , bx1] = box(add);
  const near = Math.max(8, 0.25 * (ay1 - ay0));
  const touches = add.some((p) => inside(base, p)) || base.some((p) => inside(add, p))
    || add.some((p) => p[0] >= ax0 - near && p[0] <= ax1 + near && p[1] >= ay0 - near && p[1] <= ay1 + near);
  if (!touches) return null;
  const lo = Math.min(ax0, bx0), hi = Math.max(ax1, bx1);
  const xs = new Set<number>([...base, ...add].map((p) => Math.round(p[0])));
  for (let x = Math.ceil(lo); x <= hi; x += 4) xs.add(x);
  const top: Point[] = [], bottom: Point[] = [];
  for (const x of [...xs].sort((p, q) => p - q)) {
    const ys = [...crossingsAt(base, x), ...crossingsAt(add, x)];
    if (!ys.length) continue;
    top.push([x, Math.round(Math.min(...ys))]);
    bottom.push([x, Math.round(Math.max(...ys))]);
  }
  if (top.length < 2) return null;
  return [...simplify(top, 1.5), ...simplify(bottom.reverse(), 1.5)];
}

/** The part of a line's outline that a loop the person drew does not cover, column by column:
 *  where the loop covers the top of a column, the outline starts below it; where it covers the
 *  bottom, the outline ends above it; a column the loop covers whole is dropped. A loop in the
 *  middle of a column (with outline above and below it) leaves that column as it was. Null when
 *  nothing is left, or the loop touches nothing. */
export function removeArea(base: Point[], cut: Point[]): Point[] | null {
  if (base.length < 3 || cut.length < 3) return null;
  const xs = new Set<number>([...base, ...cut].map((p) => Math.round(p[0])));
  const lo = Math.min(...base.map((p) => p[0])), hi = Math.max(...base.map((p) => p[0]));
  for (let x = Math.ceil(lo); x <= hi; x += 4) xs.add(x);
  const top: Point[] = [], bottom: Point[] = [];
  let changed = false;
  for (const x of [...xs].filter((x) => x >= lo && x <= hi).sort((p, q) => p - q)) {
    const ys = crossingsAt(base, x);
    if (!ys.length) continue;
    let t = Math.min(...ys), b = Math.max(...ys);
    const cs = crossingsAt(cut, x);
    if (cs.length >= 2) {
      const ct = Math.min(...cs), cb = Math.max(...cs);
      if (ct <= t && cb >= b) { changed = true; continue; }
      if (ct <= t && cb > t) { t = cb; changed = true; }
      else if (cb >= b && ct < b) { b = ct; changed = true; }
    }
    top.push([x, Math.round(t)]);
    bottom.push([x, Math.round(b)]);
  }
  if (!changed || top.length < 2) return null;
  return [...simplify(top, 1.5), ...simplify(bottom.reverse(), 1.5)];
}

/** A baseline with one end moved to `to`. Moving an end outward adds a point there and keeps
 *  the old end as a bend, so the rest of the line does not tilt (a word beyond the end, higher
 *  or lower, is reached by a bend at the end); moving it inward shortens the line, dropping the
 *  points it passes. `which` is 0 for the first point, 1 for the last. */
export function movedBaselineEnd(orig: Point[], which: 0 | 1, to: Point): Point[] {
  const pts = which === 0 ? [...orig].reverse() : [...orig];   // the moved end is last
  const a = pts[0], z = pts[pts.length - 1];
  const len = Math.hypot(z[0] - a[0], z[1] - a[1]) || 1;
  const u = [(z[0] - a[0]) / len, (z[1] - a[1]) / len];
  const along = (p: Point) => (p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1];
  const t = along(to);
  const out: Point[] = t >= along(z) ? [...pts, to] : [...pts.filter((p, i) => i === 0 || along(p) < t - 2), to];
  return which === 0 ? out.reverse() : out;
}

/** A frame that follows a slanted line: a rectangle turned to the line's baseline, just around
 *  its outline. Four corners in any order (quadFrom puts them in order); null when the
 *  baseline is too short to give a direction. */
export function slantedFrame(line: Line): Point[] | null {
  const bl = line.baseline, pts = line.boundary.length >= 3 ? line.boundary : bl;
  if (bl.length < 2 || pts.length < 2) return null;
  const [a, z] = [bl[0], bl[bl.length - 1]];
  const len = Math.hypot(z[0] - a[0], z[1] - a[1]);
  if (len < 20) return null;
  const u: Point = [(z[0] - a[0]) / len, (z[1] - a[1]) / len];
  let n: Point = [-u[1], u[0]];
  if (n[1] < 0) n = [-n[0], -n[1]];
  let s0 = Infinity, s1 = -Infinity, t0 = Infinity, t1 = -Infinity;
  for (const p of pts) {
    const dx = p[0] - a[0], dy = p[1] - a[1];
    const s = dx * u[0] + dy * u[1], t = dx * n[0] + dy * n[1];
    s0 = Math.min(s0, s); s1 = Math.max(s1, s); t0 = Math.min(t0, t); t1 = Math.max(t1, t);
  }
  const at = (s: number, t: number): Point => [Math.round(a[0] + u[0] * s + n[0] * t), Math.round(a[1] + u[1] * s + n[1] * t)];
  return [at(s0, t0), at(s1, t0), at(s1, t1), at(s0, t1)];
}
