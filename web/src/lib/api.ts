// Browser-side calls to the engine, through the local pass-through (/api/engine/...).
import type { Manuscript, Page, PageSummary, Training, Models } from "./types";

export class EngineError extends Error {
  constructor(public status: number, message: string, public detail?: unknown) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`/api/engine/${path}`, init);
  } catch {
    throw new EngineError(0, "אין חיבור לשרת המקומי של העורך. בדוק שהוא רץ (npm run dev).");
  }
  if (!r.ok) {
    let detail: unknown;
    try { detail = (await r.json()).detail; } catch { /* not JSON */ }
    const msg = typeof detail === "string" ? detail : (detail as { message?: string })?.message;
    throw new EngineError(r.status, msg ?? `המנוע החזיר שגיאה ${r.status}`, detail);
  }
  return (await r.json()) as T;
}

/** A scan. `numbering` (how many times the pages were renumbered) is in the address, so that
 *  after a renumbering the browser does not show the scan it kept for the old page number. */
export const imageUrl = (slug: string, page: number, numbering = 0) =>
  `/api/engine/v1/manuscripts/${slug}/pages/${page}/image${numbering ? `?v=${numbering}` : ""}`;
export const thumbUrl = (slug: string, page: number, numbering = 0) =>
  `/api/engine/v1/manuscripts/${slug}/pages/${page}/thumb${numbering ? `?v=${numbering}` : ""}`;

/** A lighter copy of the scan (about a sixth of the size), for the screen until the scan is here. */
export const lightImageUrl = (slug: string, page: number, numbering?: number) => {
  const u = imageUrl(slug, page, numbering);
  return `${u}${u.includes("?") ? "&" : "?"}size=read`;
};

export const getPage = (slug: string, page: number) => call<Page>(`v1/manuscripts/${slug}/pages/${page}`);

export const getPages = (slug: string) => call<PageSummary[]>(`v1/manuscripts/${slug}/pages`);
export const getManuscript = (slug: string) => call<Manuscript>(`v1/manuscripts/${slug}`);

export const savePage = (slug: string, page: number, body: Page) =>
  call<{ revision: number; known_words?: string[] }>(`v1/manuscripts/${slug}/pages/${page}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

export const getTraining = (slug: string) => call<Training>(`v1/manuscripts/${slug}/training`);
export const getModels = (slug: string) => call<Models>(`v1/manuscripts/${slug}/models`);
export const startTraining = (slug: string) =>
  call<{ job_id: string }>(`v1/manuscripts/${slug}/calibrate`, { method: "POST" });
export const recognizeAll = (slug: string) =>
  call<{ pages: number[]; jobs: Record<string, string> }>(`v1/manuscripts/${slug}/recognize-all`, { method: "POST" });
export const recognizePage = (slug: string, page: number) =>
  call<{ job_id: string }>(`v1/manuscripts/${slug}/pages/${page}/recognize`, { method: "POST" });

/** A line's new frame (image pixels), after which the engine reads that line again (a job):
 *  a box [x0, y0, x1, y1], or four free corners (top right, top left, bottom left, bottom right). */
export const rereadLineBox = (slug: string, page: number, lineId: string, revision: number,
                              shape: [number, number, number, number] | [number, number][] | { polygon: [number, number][] } | { baseline: [number, number][] }) =>
  call<{ job_id: string }>(`v1/manuscripts/${slug}/pages/${page}/lines/${lineId}/box`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify("baseline" in shape ? { revision, baseline: shape.baseline } : "polygon" in shape ? { revision, polygon: shape.polygon }
      : typeof shape[0] === "number" ? { revision, box: shape } : { revision, quad: shape }),
  });

/** Lines made in the editor (a missing line added by hand, or the pieces of a split line), already
 *  saved: the engine cuts each around its baseline as the line finder cuts, then reads them. A job;
 *  its result is { status: "ok", revision, lines, uncut } or { status: "conflict", revision }. */
export const cutAndReadLines = (slug: string, page: number, revision: number, lines: { id: string; baseline: [number, number][] }[]) =>
  call<{ job_id: string }>(`v1/manuscripts/${slug}/pages/${page}/lines/cut-and-read`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ revision, lines }),
  });

/** Read the writing that runs sideways on a page (along a margin): a job. */
export const readSideways = (slug: string, page: number) =>
  call<{ job_id: string }>(`v1/manuscripts/${slug}/pages/${page}/sideways`, { method: "POST" });

/** Split the uploaded transcription over the page's lines again, in their current order. */
export const realignPage = (slug: string, page: number, revision: number) =>
  call<{ changed: number; approved: number; suggested: number; unmatched: number; lines: number; page_json: Page }>(
    `v1/manuscripts/${slug}/pages/${page}/realign`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ revision }),
    });

/** The person's own transcription of this one page (pasted), split over its lines in their order. */
export const pastePageTranscription = (slug: string, page: number, revision: number, text: string) =>
  call<{ changed: number; approved: number; suggested: number; unmatched: number; lines: number;
         unused_tail_chars: number; marks_removed: number; page_json: Page }>(
    `v1/manuscripts/${slug}/pages/${page}/transcription`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ revision, text }),
    });

/** Mark (or unmark: page null) the line where the transcription starts or ends. */
export const markTranscription = (slug: string, which: "start" | "end", page: number | null, line: string | null) =>
  call<{ transcription_marks: NonNullable<import("./types").Manuscript["transcription_marks"]> }>(
    `v1/manuscripts/${slug}/transcription-marks`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ which, page, line }),
    });

/** Ask about a job until it is done (about every second, at most `limitMs`). */
export async function waitForJob<T>(jobId: string, limitMs = 5 * 60_000): Promise<T> {
  const until = Date.now() + limitMs;
  for (let wait = 700; Date.now() < until; wait = Math.min(2000, wait + 200)) {
    await new Promise((ok) => setTimeout(ok, wait));
    const j = await call<{ status: string; result?: T; error?: string }>(`v1/jobs/${jobId}`);
    if (j.status === "done") return j.result as T;
    if (j.status === "failed") throw new EngineError(500, j.error ?? "העבודה נכשלה");
  }
  throw new EngineError(504, "המנוע לא סיים בזמן. נסה שוב בעוד רגע.");
}

export function newLineId(): string {
  const b = new Uint8Array(6);
  crypto.getRandomValues(b);
  return "l_" + Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
}

export interface SearchHit { page: number; line_id: string; order: number; text: string; status: "pending" | "approved"; spans: [number, number][] }
export interface SearchResult { hits: SearchHit[]; total: number; truncated: boolean }

export const searchManuscript = (slug: string, q: string, whole: boolean) =>
  call<SearchResult>(`v1/manuscripts/${slug}/search?q=${encodeURIComponent(q)}&whole=${whole}`);

export const replaceInManuscript = (slug: string, body: {
  find: string; replace: string; whole: boolean; targets: { page: number; line_id: string }[];
}) => call<{ lines_changed: number; pages_changed: number; revisions: Record<string, number> }>(
  `v1/manuscripts/${slug}/replace`,
  { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) },
);

export type ExportSource = "current" | "model";
export interface ExportOpts {
  source?: ExportSource;
  pages?: number[] | string;
  approvedOnly?: boolean;
  /** For export.zip: the format of each page's file inside the archive. */
  perPageKind?: "docx" | "txt";
  download?: boolean;
}
export const exportUrl = (slug: string, kind: "docx" | "txt" | "zip", opts: ExportOpts = {}) => {
  const q = new URLSearchParams();
  if (kind === "zip") q.set("kind", opts.perPageKind ?? "txt");
  if (opts.source && opts.source !== "current") q.set("source", opts.source);
  if (opts.approvedOnly) q.set("approved_only", "true");
  if (opts.download) q.set("download", "true");
  if (opts.pages) {
    const p = Array.isArray(opts.pages) ? opts.pages.join(",") : opts.pages.trim();
    if (p) q.set("pages", p);
  }
  const qs = q.toString();
  return `/api/engine/v1/manuscripts/${slug}/export.${kind}${qs ? `?${qs}` : ""}`;
};

/** The owner's assistant: a question about one page, answered as a job. Its suggested actions
 *  are run by the owner's press, with the editor's own tools. */
export type AssistantAction = { action: string; label: string; lines: number[]; why: string; pages?: number[]; paragraphs?: number[] };
export type AssistantReply = { answer?: string; actions?: AssistantAction[]; error?: string; usd?: number; month_usd?: number;
  cap_usd?: number; conversation?: string };
/** conversation: go on with an earlier conversation (null: a new one). */
export const askAssistant = (slug: string, page: number, question: string, conversation: string | null = null) =>
  call<{ job_id: string }>(`v1/manuscripts/${slug}/pages/${page}/assistant`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question, conversation }),
  });
/** The owner's conversations with the assistant on one manuscript, newest first. */
export type ConversationSummary = { id: string; updated: string; pages: number[]; first: string; last: string; turns: number };
export type Conversation = { id: string; started: string; updated: string; turns: { at: string; page: number; q: string; reply: AssistantReply }[] };
export const listConversations = (slug: string) =>
  call<{ conversations: ConversationSummary[] }>(`v1/manuscripts/${slug}/assistant/conversations`);
export const getConversation = (slug: string, id: string) =>
  call<Conversation>(`v1/manuscripts/${slug}/assistant/conversations/${id}`);
export const assistantUsage = () => call<{ month_usd: number; cap_usd: number }>("v1/assistant/usage");

/** Fixing the placement of the transcription across the book (the assistant's fix_file). */
export type FixPage = {
  page: number; changed: number; kept_approved: number; kept: number; held_back_before: number; held_back_after: number;
  examples: { line: number; before: string; after: string }[];
};
export type FixResult = { error?: string; stale?: number[]; dry_run?: boolean; pages?: FixPage[]; paragraphs?: number[];
  revisions?: Record<string, number>; undo?: string };
/** A job. dry_run: what would change (and each page's revision); applying needs those revisions. */
export const fixTranscription = (slug: string, body: { pages: number[]; paragraphs: number[]; dry_run: boolean; revisions?: Record<string, number> }) =>
  call<{ job_id: string }>(`v1/manuscripts/${slug}/transcription/fix`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
/** Undo a fix (a job): pages changed again since are left as they are. */
export const undoFixTranscription = (slug: string, undo: string) =>
  call<{ job_id: string }>(`v1/manuscripts/${slug}/transcription/fix/undo`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ undo }),
  });

// ---------------------------------------------------------------- the dictionary
/** Words added to the dictionary are not marked as doubtful any more, on any page. */
export type DictionaryWord = { w: string; at: string; by: string; slug?: string };
export const addToDictionary = (word: string, slug?: string) =>
  call<{ word: string; count: number }>("v1/dictionary", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ word, slug }),
  });
export const removeFromDictionary = (word: string) =>
  call<{ word: string; count: number }>("v1/dictionary/remove", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ word }),
  });

/** AI review of a page (engine/maatik_engine/review.py). */
export type ReviewItem = {
  id: string; line_id: string; line_no: number | null; from: string; to: string; kind: string; kind_label: string;
  why: string; mechanical: boolean; status: "applied" | "auto" | "suggested" | "accepted" | "rejected"; approved_line: boolean;
  /** Test site: a correction a code gate stopped, offered as a doubt (gate = why); the
   *  image-fit check's doubts come ticked (preticked). */
  doubt?: boolean; gate?: string; preticked?: boolean;
};
export type Review = {
  at: string; by: string | null; model: string; bands: number; errors: string[]; usd: number; revision: number;
  items: ReviewItem[]; lines: { line_no: number; id: string; text: string; engine_text: string; status: string }[];
};
/** What the AI check learns about a manuscript (engine/maatik_engine/learning.py). */
export type Learning = {
  name: string; model: string; score_over: number; updated_at: string;
  approved_lines: number; compared_lines: number; reviews: number; vocab_words: number;
  /** [read, approved, times wrong, times the engine read that form (since 22.12.2026)] */
  engine_mistakes: { letters: [string, string, number, number?][]; words: [string, string, number, number?][] };
  glossary: { abbreviations: [string, number][]; words: [string, number][]; names?: [string, number][] };
  /** Which rules the AI check of this manuscript uses (rules_v2.py; v1 is the default). */
  rules?: string;
  own_mistakes: { from: string; to: string; approved: string; why: string }[];
  decisions: Record<string, { right: number; harmful: number }>;
  kinds_off: string[];
};
export const startReview = (slug: string, page: number) =>
  call<{ job_id: string }>(`v1/manuscripts/${slug}/pages/${page}/review`, { method: "POST" });
export const getReview = (slug: string, page: number) => call<Review>(`v1/manuscripts/${slug}/pages/${page}/review`);
export const decideReview = (slug: string, page: number, revision: number, accept: string[], reject: string[]) =>
  call<{ page_json: Page; review: Review; result: { accepted: number; undone: number; rejected: number; missing: string[] } }>(
    `v1/manuscripts/${slug}/pages/${page}/review/decide`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ revision, accept, reject }),
    });

export type ReviewScope = "unreviewed" | "unapproved" | "all";
export interface ReviewEstimate {
  scope: ReviewScope;
  pages: number[];
  page_count: number;
  counts: { total: number; unapproved: number; unreviewed: number; already_approved: number; already_reviewed: number };
  usd_per_page: number | null;
  usd: number | null;
  seconds_per_page: number | null;
  minutes: number | null;
  based_on_pages: number;
  basis: string | null;
  month_usd: number;
  cap_usd: number;
  remaining_usd: number;
  over_cap: boolean;
  model: string;
  effort: string;
}
export interface ReviewBatchStatus {
  status: "running" | "done" | "failed";
  job_id?: string;
  total: number;
  done: number;
  done_pages: number[];
  failed: { page: number; error: string }[];
  suggestions: number;
  usd: number;
  current_pages: number[];
  stopped_cap: boolean;
  error: string | null;
  month_usd?: number;
  cap_usd?: number;
  started_at?: string;
  updated_at?: string;
}
export const getReviewEstimate = (slug: string, scope: ReviewScope = "unreviewed") =>
  call<ReviewEstimate>(`v1/manuscripts/${slug}/review/estimate?scope=${scope}`);
export const getReviewBatchStatus = (slug: string) =>
  call<{ batch: ReviewBatchStatus | null }>(`v1/manuscripts/${slug}/review/status`);
export const startReviewAll = (slug: string, scope: ReviewScope) =>
  call<{ job_id: string; pages: number[] }>(`v1/manuscripts/${slug}/review`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ scope }),
  });
