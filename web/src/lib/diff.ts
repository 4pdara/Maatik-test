/** Character differences between an approved text (ref) and a reading (hyp), as runs:
 *  {t: "same"|"diff", ref, hyp}. Same alignment as the engine's error_report.diff_segments. */
export interface Seg { t: "same" | "diff"; ref: string; hyp: string }

export function diffSegments(hyp: string, ref: string): Seg[] {
  const n = ref.length, m = hyp.length;
  if (n * m > 250_000) return [{ t: hyp === ref ? "same" : "diff", ref, hyp }];
  const d: number[][] = Array.from({ length: n + 1 }, (_, i) => Array.from({ length: m + 1 }, (_, j) => (i === 0 ? j : j === 0 ? i : 0)));
  for (let i = 1; i <= n; i++)
    for (let j = 1; j <= m; j++)
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (ref[i - 1] === hyp[j - 1] ? 0 : 1));
  const ops: [boolean, string, string][] = [];
  let i = n, j = m;
  while (i || j) {
    if (i && j && d[i][j] === d[i - 1][j - 1] + (ref[i - 1] === hyp[j - 1] ? 0 : 1)) {
      ops.push([ref[i - 1] === hyp[j - 1], ref[i - 1], hyp[j - 1]]); i--; j--;
    } else if (i && d[i][j] === d[i - 1][j] + 1) { ops.push([false, ref[i - 1], ""]); i--; }
    else { ops.push([false, "", hyp[j - 1]]); j--; }
  }
  const out: Seg[] = [];
  for (const [same, r, h] of ops.reverse()) {
    const t = same ? "same" : "diff";
    const last = out[out.length - 1];
    if (last && last.t === t) { last.ref += r; last.hyp += h; } else out.push({ t, ref: r, hyp: h });
  }
  return out;
}
