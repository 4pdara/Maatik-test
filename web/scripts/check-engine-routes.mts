// Before a deploy: every engine path the site calls through /api/engine must be allowed by the
// pass-through (src/lib/engine-routes.ts). Otherwise the browser gets "not allowed" (14.12.2026:
// the cut-and-read of a new line and three assistant routes were missing). Run with
//   node --experimental-strip-types scripts/check-engine-routes.mts
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { isAllowed } from "../src/lib/engine-routes.ts";

// Sample values for the ${...} in a path, by the expression's text.
const SAMPLE: [RegExp, string][] = [
  [/slug/i, "ms-20261206-dfe7"],
  [/^(page|n|i \+ 1|pageNo)$/, "10"],
  [/lineId/, "l_0123456789ab"],
  [/^id$/, "c-20261213T101010-abcdef"],
  [/job/i, "fc-Abc123"],
  [/username/, "uriel"],
  [/^kind$/, "txt"],
  [/layer/, "general"],
];
// Paths built entirely at run time (a helper's own argument); its callers are checked instead.
const DYNAMIC = new Set(["${path}"]);

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? files(p) : /\.(ts|tsx)$/.test(f) ? [p] : [];
  });
}

function concrete(tpl: string): string | null {
  let unknown = false;
  const s = tpl
    .replace(/\$\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}/g, (m, expr: string, off: number, all: string) => {
      const q = all.indexOf("?");
      if (q !== -1 && off > q) return "x"; // inside the query string
      if (/\?.*:/.test(expr)) return ""; // `${numbering ? `?v=...` : ""}`: a query suffix
      if (expr.trim() === "id" && /invites\/$/.test(all.slice(0, off))) return "0123abcd";
      const hit = SAMPLE.find(([re]) => re.test(expr.trim()));
      if (!hit) unknown = true;
      return hit ? hit[1] : "x";
    })
    .split("?")[0];
  return unknown ? null : s;
}

const problems: string[] = [];
let checked = 0;
for (const f of files("src")) {
  if (f.includes("engine-routes") || f.includes(join("api", "engine"))) continue;
  const text = readFileSync(f, "utf8");
  // fetch(`/api/engine/...`), call<...>(`v1/...`), send("v1/...", "PUT", ...)
  const re = /(?:fetch\(\s*|call(?:<[^()]*?>)?\(\s*|send\(\s*)([`"])(?:\/api\/engine\/)?((?:v1|\$\{path\})[^`"]*)\1([^;]{0,300})/g;
  for (const m of text.matchAll(re)) {
    const [, , raw, rest] = m;
    if (DYNAMIC.has(raw)) continue;
    const method = (/method:\s*"([A-Z]+)"/.exec(rest) ?? /^,\s*"(POST|PUT|DELETE)"/.exec(rest))?.[1] ?? "GET";
    const path = concrete(raw);
    const line = text.slice(0, m.index).split("\n").length;
    if (path === null) {
      problems.push(`${f}:${line}: no sample value for a part of ${raw} (add one to SAMPLE)`);
      continue;
    }
    checked++;
    if (!isAllowed(method, path)) problems.push(`${f}:${line}: ${method} ${path} is not allowed by src/lib/engine-routes.ts`);
  }
}
if (checked < 40) problems.push(`only ${checked} calls found: the search above probably broke`);
if (problems.length) {
  console.error(problems.join("\n"));
  process.exit(1);
}
console.log(`engine routes: all ${checked} calls the site makes are allowed`);
