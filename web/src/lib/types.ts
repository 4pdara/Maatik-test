// Page JSON, schema 1 (docs/SPEC.md, "מבנה הנתונים").
export type Point = [number, number];
export type Region = "main" | "margin" | "interlinear" | "heading" | "folio" | "catchword" | "decoration" | "signature";

export interface Word {
  text: string;
  confidence: number | null;
  box: [number, number, number, number] | null; // x, y, width, height
  alternatives: string[];
  doubtful: boolean;
}

/** What the proofreader marked inside a line's text (engine/maatik_engine/textmarks.py): a word
 *  the writer erased or struck out, or a hole in the paper. [start, end) of `text`; start == end
 *  where nothing could be read. `t` is the marked text, `box` its place on the scan if known. */
export type TextMarkKind = "erased" | "hole";
export interface TextMark { kind: TextMarkKind; start: number; end: number; t: string; box?: [number, number, number, number] }

export interface Line {
  id: string;
  order: number;
  region: Region;
  baseline: Point[];
  boundary: Point[];
  text: string;
  words: Word[];
  engine_text: string;
  llm: unknown;
  source: "engine" | "manual";
  status: "pending" | "approved";
  model_version: string | null;
  /** Lines this one was merged from or split off (set by the editor, kept by the engine). */
  derived_from?: string[];
  /** From the transcription, not sure on its own but between two lines whose split is sure:
   *  "likely right", for a quick look and approval together. */
  likely?: boolean;
  /** Cut by the engine right after reading, at the gap between two columns (a line of each
   *  column read as one): shown until approved, so a wrong cut is seen and merged back. */
  auto_split?: boolean;
  /** Added by the engine right after reading: writing no line covered (missing.py). Shown until
   *  approved, so a wrong one is seen and deleted. */
  /** A word between the lines ("interlinear") kept with a line: that line's id. Read right after
   *  it (engine wrap.left_out, 16.12.2026). */
  of?: string | null;
  auto_added?: boolean;
  /** The column the person set for this line (right, left, or across the page); none: found
   *  from where the line stands. */
  column?: "R" | "L" | "full";
  /** Corrections made by the AI review (or taken from it by the owner), with the words they replaced. */
  ai_fixes?: { from: string; to: string; kind: string; at: string; by: string; why?: string; gate?: string }[];
  /** Erased words and holes marked in the text (16.12.2026). */
  marks?: TextMark[];
  /** The split of the transcription gave this line text very far from what the engine read
   *  (another line's text), so it was held back: the line shows what the engine read. */
  unplaced?: boolean;
}

export interface Page {
  schema_version: 1;
  revision: number;
  image: { file: string; width: number; height: number };
  lines: Line[];
  /** Lines deleted in the editor, kept by the engine so an undo restores them. Read only. */
  removed_lines?: Line[];
  /** The person checked that the lines on this page were found right (true/false to change it). */
  layout_checked?: { by: string | null; at: string } | boolean | null;
  /** Doubt marks from the engine (maatik_engine/doubt.py), per line id, one per engine word. Read only. */
  /** Per line: for each word the engine read, its doubt score and level, and for a marked word
   *  up to three readings to offer from the lexicon (alt). */
  doubt?: Record<string, { s: number; level: "high" | "check" | null; alt?: string[]; joined?: boolean }[]>;
  /** The page's words that are in the dictionary ("הוסף למילון"): never marked. Read only. */
  known_words?: string[];
}

export interface Manuscript {
  slug: string;
  name: string | null;
  active_model: string | null;
  split: { test: number[]; train: number[] } | null;
  page_labels: Record<string, string>;
  script_type?: string | null;
  training_permission?: string;
  /** Who wrote it (the hand on the pages); teaches the writer finder. */
  writer?: string | null;
  /** Who wrote each page, where the manuscript has more than one hand ({"12": "name"}). */
  page_writers?: Record<string, string>;
  /** Test site: which rules the AI check uses (engine rules_v2.py); v1 unless set (22.12.2026). */
  review_rules?: "v1" | "v2";
  /** Pages moved aside (maatik_engine/pagestore.py); they can be restored. */
  deleted_pages?: DeletedPage[];
  /** A transcription file was brought in (the editor can split it over a page again). */
  has_transcription?: boolean;
  /** How many times the pages were renumbered (part of the scans' addresses). */
  numbering?: number;
  /** Where the transcription starts and ends, when the person marked it on a line. */
  transcription_marks?: { start?: { page: number; line: string }; end?: { page: number; line: string } };
}

export interface DeletedPage {
  page: number; label: string | null; deleted_at: string; by: string | null;
  test_page: boolean; lines: number; approved: number;
}

export interface PageSummary {
  page: number;
  label: string | null;
  test: boolean;
  recognized: boolean;
  lines: number;
  approved: number;
  revision: number | null;
  /** The engine found only slivers of lines, or none ("lines not found well"); worth reading again. */
  poor_lines?: boolean;
  /** Lines whose text is very far from what the engine read there (text of another line);
   *  off: several of them on the page, so the split of the transcription has slipped here. */
  placement?: { suspect: number; main: number; off: boolean } | null;
}

export interface Score { cer: number | null; wer: number | null; lines: number; chars: number; words: number }

export interface Version {
  version: string;
  trained_from: string;
  created_at: string;
  train_lines: number;
  test_lines: number;
  test_pages: number[];
  before: Score;
  after: Score | null;
  promoted: boolean;
  seconds: number;
  training: { seconds: number; weights: string[] };
}

export interface Models { active_model: string | null; split: Manuscript["split"]; versions: Version[] }

export interface Training {
  approved_train_lines: number;
  last_trained_lines: number;
  last_version: string | null;
  job: null | {
    job_id: string;
    epochs: number;
    started_at: string;
    status: "running" | "done" | "failed";
    epochs_done?: { epoch: number; val_accuracy: number }[];
    error?: string;
    result?: { status: string; metrics?: Version; seconds?: number; estimated_usd?: number; rerecognize_pages?: number[] };
  };
}

export const REGION_LABEL: Record<Region, string> = {
  main: "גוף", margin: "שוליים", interlinear: "בין השורות",
  heading: "כותרת", folio: "מספר עמוד", catchword: "מילת קישור", decoration: "עיטור / לא טקסט",
  signature: "חתימה",
};
/** On the page but not part of the delivered text. */
export const UNSURE_BELOW = 0.8;
