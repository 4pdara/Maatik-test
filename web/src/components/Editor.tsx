"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ListChecks, ScanLine, ScanSearch, Sparkles, Check, CheckCheck, ClipboardPaste, Eraser, PenLine, ChevronLeft, ChevronRight, CircleHelp, Combine, Crop, ListOrdered, CircleDashed, Download, Eye, FileText, Keyboard, Plus, Scissors, Search, SkipBack, Strikethrough, Trash2, ZoomIn, ZoomOut, Undo2 } from "lucide-react";
import { PAGE_OFF_LINES, PAGE_OFF_SHARE, suspectPlacement } from "@/lib/placement";
import { addToDictionary, cutAndReadLines, decideReview, EngineError, getManuscript, getPage, getPages, getReview, imageUrl, lightImageUrl, markTranscription, newLineId, pastePageTranscription, readSideways, realignPage, recognizePage, rereadLineBox, savePage, waitForJob, type AssistantAction, type Review } from "@/lib/api";
import { bringPage, forgetPage, keepPage, keptPage } from "@/lib/page-ahead";
import { broughtBefore, useAhead } from "./AheadLink";
import { afterTheirLine, hasTwoColumns, gutterX, isTwoColumns, pagesOfScan, addArea, clampPoint, columnGaps, columnOrder, inColumnOrder, movedBaselineEnd, removeArea, slantedFrame, columnKinds, drawnLine, lineBox, mergedGeometry, readingPair, splitGeometry, splitText, windowGroups } from "@/lib/geometry";
import { alignScanToRow, useScrollSync } from "@/lib/scroll-sync";
import type { Line, Manuscript, Page, PageSummary, Point, Region, TextMarkKind } from "@/lib/types";
import { carryMarks, joinMarks, pieceMarks, toggleMark, TEXT_MARK_LABEL } from "@/lib/textmarks";
import { DoubtContext, dictionaryOnly, firstDoubtSpan, formOf, spanBox, wordMarks, type AiApplied, type AiSuggestion, type DoubtMap } from "./doubt";
import { ScanView, boxOf, quadFrom, quadOf, type Quad } from "./ScanView";
import { StripScan, useScan } from "./StripView";
import { ToolBelt, ToolStrip, useBars, useToolbox, type Tool, type ToolGroup } from "./Toolbox";
import { LAST_KEY } from "./MobileNav";
import { Sheet } from "./MobileMenu";
import { Modal } from "./Modal";
import { canRunCostly } from "@/lib/roles";
import { AssistantDialog } from "./Assistant";
import { ExportDialog } from "./ExportDialog";
import { ReviewDialog } from "./ReviewDialog";
import { SearchDialog } from "./SearchDialog";
import { TopBar, type BarUser } from "./TopBar";
import { TrainButton } from "./TrainButton";
import { Toast, useToast } from "./Toast";
import { LineBar, PagePanel, PageStrip, PageText, PageTools, SaveBadge, ViewSwitch } from "./editor/PageParts";
import { Suggestions } from "./editor/Suggestions";
import { LineList } from "./editor/LineList";
import { LineField } from "./editor/LineField";
import { LineActions, MoreMenu } from "./editor/LineActions";
import { KeysDialog } from "./editor/KeysDialog";
import { ICON, VIEW_LABEL, type SaveState, type ScanFilter } from "./editor/shared";
import { calibratedName } from "@/lib/modelName";
/** "strip": one line at a time, the field inside the scan strip (the default).
 *  "side": the whole scan beside the list of lines (also where lines are drawn, split and boxed). */
type Mode = "strip" | "side";

// Headings, page numbers and catchwords: approved one by one, never by "approve the page".
const OUTSIDE_TEXT: Region[] = ["heading", "folio", "catchword", "decoration"];
const sortLines = (ls: Line[]) => [...ls].sort((a, b) => a.order - b.order).map((l, i) => ({ ...l, order: i }));

/** Whether an editor was opened in this tab before: the first one comes straight from the server,
 *  a later one may have been brought ahead a few minutes ago. */
let openedBefore = false;

export function Editor({ slug, pageNo, manuscript, pages: pagesAsSent, user }: {
  slug: string; pageNo: number; manuscript: Manuscript; pages: PageSummary[]; user?: BarUser | null;
}) {
  const [page, setPage] = useState<Page | null>(null);
  // The manuscript's pages (what is approved, for the strip of pages): as sent, then as they are now.
  const [pages, setPages] = useState(pagesAsSent);
  // The words of the dictionary seen on this page (and those added here): never marked.
  const [known, setKnown] = useState<Set<string>>(() => new Set());
  // The AI review of this page (its last check): the corrections still offered are marked in
  // the lines themselves, beside the dictionary's marks (the owner, 15.12.2026).
  const [aiReview, setAiReview] = useState<Review | null>(null);
  useEffect(() => {
    let alive = true;
    setAiReview(null);
    // After the text: the engine answers one request at a time, and the text and the scan come first.
    if (page) getReview(slug, pageNo).then((r) => { if (alive) setAiReview(r); }).catch(() => { /* no check yet */ });
    return () => { alive = false; };
  }, [slug, pageNo, !page]); // eslint-disable-line react-hooks/exhaustive-deps
  // Still offered (a doubt among them is marked amber), and taken (a soft highlight with what was
  // there and why: the owner, 22.12.2026).
  const [aiMap, appliedMap] = useMemo(() => {
    const m = new Map<string, AiSuggestion[]>();
    const a = new Map<string, AiApplied[]>();
    for (const it of aiReview?.items ?? []) {
      if (it.status === "suggested") m.set(it.line_id, [...(m.get(it.line_id) ?? []), it]);
      else if (it.status === "accepted" || it.status === "applied" || it.status === "auto")
        a.set(it.line_id, [...(a.get(it.line_id) ?? []), { id: it.id, from: it.from, to: it.to, why: it.why, kind_label: it.kind_label, gate: it.gate }]);
    }
    return [m, a];
  }, [aiReview]);
  // The engine's own doubt marks shown or hidden (the owner, 23.12.2026: "להוסיף מתג"): the AI's and
  // the code checks' marks stay. Kept on this device.
  const [engineMarks, setEngineMarks] = useState(true);
  useEffect(() => { try { setEngineMarks(localStorage.getItem("maatik-engine-marks") !== "off"); } catch { /* no storage */ } }, []);
  const changeEngineMarks = (on: boolean) => { setEngineMarks(on); try { localStorage.setItem("maatik-engine-marks", on ? "on" : "off"); } catch { /* */ } };
  // Taking or turning down the AI's corrections right on the transcription (the owner, 23.12.2026:
  // "למה זה לא נמצא כאופציה תיקון מיד על התעתוק"): through a ref, so the map keeps one identity.
  const aiActs = useRef<{ one: (s: AiSuggestion, take: boolean) => void; all: (lineId: string) => void }>({ one: () => {}, all: () => {} });
  const [aiBusyNow, setAiBusyNow] = useState(false);
  const doubtMap: DoubtMap = useMemo(() => (page ? { marks: page.doubt, known, ai: aiMap, applied: appliedMap, engine: engineMarks, onEngine: changeEngineMarks,
    onAi: (s: AiSuggestion, take: boolean) => aiActs.current.one(s, take), onAiAll: (lineId: string) => aiActs.current.all(lineId), aiBusy: aiBusyNow } : undefined),
    [page?.doubt, known, aiMap, appliedMap, engineMarks, aiBusyNow]); // eslint-disable-line react-hooks/exhaustive-deps
  const [loadError, setLoadError] = useState<string | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>("strip");
  // The size of the transcription in the line view's field (remembered).
  const [fsize, setFsize] = useState(30);
  const [panelTab, setPanelTab] = useState<"text" | "scan">("text");
  // On a phone, "the whole page" opens as a sheet from the bottom.
  const [pageSheet, setPageSheet] = useState(false);
  const [zoom, setZoom] = useState(1);
  // Line numbers on the scan: on unless the person turned them off (remembered).
  const [showOrder, setShowOrder] = useState(true);
  // The frames and doubt marks drawn on the scan (off: the writing is seen as it is).
  const [showMarks, setShowMarks] = useState(true);
  useEffect(() => { try { if (localStorage.getItem("maatik-show-marks") === "0") setShowMarks(false); } catch { /* no storage */ } }, []);
  const changeMarks = (on: boolean) => { setShowMarks(on); try { localStorage.setItem("maatik-show-marks", on ? "1" : "0"); } catch { /* no storage */ } };
  /** The size of the line numbers on the scan (the person's choice, kept in the browser). */
  const [ordSize, setOrdSize] = useState<"s" | "m" | "l">("m");
  // How the scan is shown, for reading only. Recognition and training always use the scan itself.
  const [view, setView] = useState<ScanFilter>("original");
  // Show, under every line, what the model read on its own where it differs from the text.
  const [showModel, setShowModel] = useState(false);
  // Scroll the transcription and the scan together (on by default).
  const [together, setTogether] = useState(true);
  const listBox = useRef<HTMLDivElement | null>(null);
  const scanBox = useRef<HTMLDivElement | null>(null);
  const [drawing, setDrawing] = useState<Point[] | null>(null);
  // Fixing the lines the engine found: merge the active line with one the person picks,
  // or cut it in two where the person clicks on the scan.
  const [tool, setTool] = useState<"merge" | "split" | "order" | null>(null);
  /** Putting lines in order by clicking them: the line the new order continues from (null: the
   *  top of the page), and the lines clicked so far, in order. */
  const [orderFrom, setOrderFrom] = useState<string | null>(null);
  const [placed, setPlaced] = useState<string[]>([]);
  /** After the lines were put in order on a manuscript with an uploaded transcription: offer
   *  to split the transcription over them again (it was split in the old order). */
  const [realignAsk, setRealignAsk] = useState<boolean | "added">(false);
  const [realignBusy, setRealignBusy] = useState(false);
  /** "Paste this page's transcription": the window, and what is typed in it. */
  const [pasteOpen, setPasteOpen] = useState(false);
  const [pasteText, setPasteText] = useState("");
  const [pasteBusy, setPasteBusy] = useState(false);
  /** Where the transcription starts and ends, as the person marked it (for the next split). */
  const [spanMarks, setSpanMarks] = useState(manuscript.transcription_marks ?? {});
  // Changing the active line's box on the scan; the engine then reads that line again.
  /** Changing the active line's frame: four corners (box), or, once the person drew an area onto
   *  it, the line's outline with that area (outline); draw: drawing is on. */
  const [boxEdit, setBoxEdit] = useState<{
    id: string; box: Quad; start: Quad; outline?: Point[]; draw?: "add" | "remove";
    /** "line": the ends of the baseline are moved and the engine cuts the line again around it
     *  (as the line finder does); "frame": the frame is shaped by hand. */
    kind: "line" | "frame"; bl?: Point[]; blStart?: Point[]; ends?: [Point | null, Point | null];
  } | null>(null);
  const [boxBusy, setBoxBusy] = useState(false);
  /** Lines the engine is cutting to the writing and reading now (added by hand, or split). */
  const [reading, setReading] = useState<string[]>([]);
  const [keysOpen, setKeysOpen] = useState(false);
  const [save, setSave] = useState<SaveState>({ kind: "saved" });
  const [trainOpen, setTrainOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState<string | null>(null);
  const [confirmPage, setConfirmPage] = useState(false);
  const toast = useToast();

  const pageRef = useRef<Page | null>(null);
  const history = useRef<Line[][]>([]);
  const lastEdited = useRef<string | null>(null);
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const inFlight = useRef(false);
  const dirty = useRef(false);
  /** While the engine cuts and reads lines it writes the page itself: saves wait until its
   *  answer is in, so neither write overwrites the other. */
  const holdSave = useRef(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const draftKey = `maatik-draft-${slug}-${pageNo}`;

  // ---------------------------------------------------------------- load
  useEffect(() => {
    try { setMode(localStorage.getItem("maatik-mode") === "side" ? "side" : "strip"); } catch { /* no storage */ }
    try { const f = Number(localStorage.getItem("maatik-field-size")); if (f >= 22 && f <= 42) setFsize(f); } catch { /* no storage */ }
    try { const v = localStorage.getItem("maatik-view") as ScanFilter | null; if (v && v in VIEW_LABEL) setView(v); } catch { /* no storage */ }
    try { setShowModel(localStorage.getItem("maatik-show-model") === "1"); } catch { /* no storage */ }
    try { setTogether(localStorage.getItem("maatik-scroll-together") !== "0"); } catch { /* no storage */ }
    try { const z = localStorage.getItem("maatik-ord-size"); if (z === "s" || z === "m" || z === "l") setOrdSize(z); } catch { /* no storage */ }
    try { setShowOrder(localStorage.getItem("maatik-show-order") !== "0"); } catch { /* no storage */ }
  }, []);
  function changeShowModel(on: boolean) {
    setShowModel(on);
    try { localStorage.setItem("maatik-show-model", on ? "1" : "0"); } catch { /* no storage */ }
  }
  function changeFsize(d: number) {
    setFsize((f) => {
      const n = Math.max(22, Math.min(42, f + d));
      try { localStorage.setItem("maatik-field-size", String(n)); } catch { /* no storage */ }
      return n;
    });
  }
  function changeView(v: ScanFilter) {
    setView(v);
    try { localStorage.setItem("maatik-view", v); } catch { /* no storage */ }
  }
  const scanSrc = imageUrl(slug, pageNo, manuscript.numbering) + (view === "original" ? "" : `${manuscript.numbering ? "&" : "?"}filter=${view}`);

  useEffect(() => {
    let cancelled = false;
    const which = { slug, page: pageNo, numbering: manuscript.numbering };
    const show = (p: Page) => {
      p = { ...p, lines: sortLines(p.lines) };
      let restored = false;
      try {
        const raw = localStorage.getItem(draftKey);
        if (raw) {
          const d = JSON.parse(raw) as { revision: number; lines: Line[] };
          if (d.revision === p.revision) { p.lines = d.lines; restored = true; dirty.current = true; }
          else localStorage.removeItem(draftKey);
        }
      } catch { /* no storage */ }
      pageRef.current = p;
      setPage(p);
      setKnown(new Set(p.known_words ?? []));
      const asked = new URLSearchParams(location.search).get("line");
      const first = p.lines.find((l) => l.id === asked)
        ?? p.lines.find((l) => l.status !== "approved" && !OUTSIDE_TEXT.includes(l.region))
        ?? p.lines.find((l) => l.status !== "approved") ?? p.lines[0];
      setActiveId(first?.id ?? null);
      if (restored) { toast.show("שוחזרו שינויים שלא נשמרו בפעם הקודמת. שומר אותם עכשיו."); scheduleSave(0); }
    };
    // A page brought ahead or left a moment ago is shown at once, and asked for again. Not when
    // there are unsaved changes in the browser: those are matched to the page as the engine has it.
    let early: Page | null = null;
    try { if (!localStorage.getItem(draftKey)) early = keptPage(which); } catch { /* no storage */ }
    if (early) show(early);
    (async () => {
      try {
        const p = await getPage(slug, pageNo);
        if (cancelled) return;
        if (!early) { show(p); return; }
        // Changed elsewhere since: shown, unless the person already works on the page (then the
        // save says so, as for any page changed in two places).
        if (p.revision !== pageRef.current?.revision && !dirty.current && !inFlight.current && !holdSave.current
            && pageRef.current?.revision === early.revision) show(p);
        else if (p.revision === pageRef.current?.revision) setKnown((k) => new Set([...k, ...(p.known_words ?? [])]));
      } catch (e) {
        if (!cancelled && !early) setLoadError((e as Error).message);
      }
    })();
    return () => {
      cancelled = true;
      // Kept for coming back, only as it was saved.
      if (pageRef.current && !dirty.current && !inFlight.current) keepPage(which, pageRef.current);
      else forgetPage(which);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slug, pageNo]);

  // ---------------------------------------------------------------- save
  const doSave = useCallback(async () => {
    const p = pageRef.current;
    if (!p || inFlight.current || !dirty.current || holdSave.current) return;
    inFlight.current = true;
    dirty.current = false;
    setSave({ kind: "saving" });
    try {
      const { revision, known_words } = await savePage(slug, pageNo, p);
      // The words of the lines just approved are dictionary words now (engine approved_words.py):
      // not marked any more, on the rest of this page too.
      if (known_words?.length) setKnown((k) => { const n = new Set(k); known_words.forEach((w) => n.add(w)); return n.size === k.size ? k : n; });
      const next = { ...pageRef.current!, revision };
      pageRef.current = next;
      setPage(next);
      try { localStorage.removeItem(draftKey); } catch { /* no storage */ }
      setSave({ kind: dirty.current ? "pending" : "saved" });
    } catch (e) {
      dirty.current = true;
      const conflict = e instanceof EngineError && e.status === 409;
      try { localStorage.setItem(draftKey, JSON.stringify({ revision: p.revision, lines: p.lines })); } catch { /* no storage */ }
      setSave({
        kind: "error", conflict,
        message: conflict
          ? "העמוד נשמר בינתיים ממקום אחר, ולכן השינויים שלך לא נשמרו. הם עדיין כאן ושמורים בדפדפן."
          : `השמירה נכשלה (${(e as Error).message}). השינויים עדיין כאן ושמורים בדפדפן.`,
      });
    } finally {
      inFlight.current = false;
      if (dirty.current && saveTimer.current === null) scheduleSave(1500);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slug, pageNo, draftKey]);

  function scheduleSave(ms = 700) {
    if (saveTimer.current) clearTimeout(saveTimer.current);
    saveTimer.current = setTimeout(() => { saveTimer.current = null; void doSave(); }, ms);
  }

  /** Save now and wait for it. True when nothing is left unsaved. */
  async function flush(): Promise<boolean> {
    if (saveTimer.current) { clearTimeout(saveTimer.current); saveTimer.current = null; }
    for (let i = 0; i < 100 && inFlight.current; i++) await new Promise((ok) => setTimeout(ok, 100));
    for (let i = 0; i < 3000 && holdSave.current; i++) await new Promise((ok) => setTimeout(ok, 100));
    if (dirty.current) await doSave();
    return !dirty.current && !inFlight.current;
  }

  /** Load the page again from the engine (after a change made elsewhere, e.g. a replace). */
  async function reload() {
    const p = await getPage(slug, pageNo);
    p.lines = sortLines(p.lines);
    pageRef.current = p;
    setPage(p);
    setKnown(new Set(p.known_words ?? []));
    history.current = [];
    lastEdited.current = null;
    setSave({ kind: "saved" });
    if (!p.lines.some((l) => l.id === activeId)) setActiveId(p.lines[0]?.id ?? null);
  }

  /** A correction the AI review offers on a word of the line, taken or turned down there. The
   *  engine puts it in (review/decide), as from the review's table: kept with the words it
   *  replaced, and it can be taken back there. Taking it does not approve the line. */
  const [aiBusy, setAiBusyState] = useState(false);
  const setAiBusy = (b: boolean) => { setAiBusyState(b); setAiBusyNow(b); };
  /** Every change of the AI in one line taken back together (23.12.2026: they go in by themselves). */
  async function decideAiAll(lineId: string) {
    if (aiBusy) return;
    const ids = (aiReview?.items ?? []).filter((i) => i.line_id === lineId && (i.status === "auto" || i.status === "accepted" || i.status === "applied")).map((i) => i.id);
    if (!ids.length) return;
    setAiBusy(true);
    try {
      if (!(await flush())) { toast.show("לא הצלחתי לשמור קודם את השינויים בעמוד. נסה שוב."); return; }
      const p = await getPage(slug, pageNo);
      const r = await decideReview(slug, pageNo, p.revision, [], ids);
      setAiReview(r.review);
      await reload();
      const missed = r.result.missing.length;
      toast.show(`${r.result.undone} שינויים של ה-AI בוטלו בשורה${missed ? `, ${missed} כבר לא היו בשורה כמו שנכנסו` : ""}.`, 6000);
    } catch (e) {
      toast.show(e instanceof EngineError && e.status === 409 ? "העמוד השתנה בינתיים. נסה שוב." : (e as Error).message);
    } finally {
      setAiBusy(false);
    }
  }
  aiActs.current = { one: (s, take) => { void decideAi(s, take); }, all: (id) => { void decideAiAll(id); } };
  async function decideAi(s: AiSuggestion, take: boolean) {
    if (aiBusy) return;
    setAiBusy(true);
    try {
      if (!(await flush())) { toast.show("לא הצלחתי לשמור קודם את השינויים בעמוד. נסה שוב."); return; }
      const p = await getPage(slug, pageNo);
      const r = await decideReview(slug, pageNo, p.revision, take ? [s.id] : [], take ? [] : [s.id]);
      setAiReview(r.review);
      if (take) {
        await reload();
        toast.show(r.result.missing.length ? `"${s.from}" כבר לא בשורה, ולכן התיקון לא נכנס.`
          : `"${s.from}" הוחלף ב"${s.to}". השורה עוד לא אושרה. ביטול: בטבלת בדיקת ה-AI.`, 6000);
      } else if (r.result.undone) {
        await reload();
        toast.show(`השינוי בוטל: חזר "${s.from}". אפשר להחזיר אותו בטבלת בדיקת ה-AI.`);
      } else {
        toast.show(`ההצעה "${s.to}" נדחתה. אפשר להחזיר אותה בטבלת בדיקת ה-AI.`);
      }
    } catch (e) {
      toast.show(e instanceof EngineError && e.status === 409 ? "העמוד השתנה בינתיים. נסה שוב." : (e as Error).message);
    } finally {
      setAiBusy(false);
    }
  }

  // Working time: once a minute, if the person typed or clicked in the last two minutes and
  // the page is visible, tell the engine. Idle time is not counted.
  useEffect(() => {
    let last = Date.now();
    const touch = () => { last = Date.now(); };
    const events = ["keydown", "pointerdown", "input", "wheel"] as const;
    events.forEach((ev) => addEventListener(ev, touch, { passive: true }));
    const t = setInterval(() => {
      if (document.visibilityState !== "visible" || Date.now() - last > 120_000) return;
      void fetch("/api/engine/v1/activity", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: "active", slug, page: pageNo }),
      }).catch(() => { /* a missed minute is not worth an error */ });
    }, 60_000);
    return () => { clearInterval(t); events.forEach((ev) => removeEventListener(ev, touch)); };
  }, [slug, pageNo]);

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty.current || inFlight.current) e.preventDefault(); };
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, []);

  /** Every change goes through here: it records undo history and schedules a save. */
  function change(lines: Line[], { record = true } = {}) {
    const p = pageRef.current;
    if (!p) return;
    if (record) {
      history.current.push(p.lines);
      if (history.current.length > 100) history.current.shift();
    }
    // Erased words and holes move with the text when it changes (typing, a replace, a reading).
    const next = { ...p, lines: sortLines(carryMarks(p.lines, lines)) };
    pageRef.current = next;
    setPage(next);
    dirty.current = true;
    if (save.kind !== "error" || !save.conflict) setSave({ kind: "pending" });
    scheduleSave();
  }

  function undo() {
    const prev = history.current.pop();
    if (!prev) { toast.show("אין מה לבטל."); return; }
    lastEdited.current = null;
    change(prev, { record: false });
    if (tool === "order") setPlaced((ps) => ps.slice(0, -1));
    if (!prev.some((l) => l.id === activeId)) setActiveId(prev[0]?.id ?? null);
    toast.show("בוטל.");
  }

  // ---------------------------------------------------------------- line actions
  const lines = page?.lines ?? [];
  const idx = lines.findIndex((l) => l.id === activeId);
  const active = idx >= 0 ? lines[idx] : null;

  /** Put the cursor in the field after moving to a line. On a touch screen only if the person
   *  was already typing (the keyboard is open), or asked for a word: otherwise moving between
   *  lines would open the phone's keyboard every time. */
  const focusField = (select?: [number, number]) => {
    const typing = document.activeElement === field.current;
    const touch = typeof matchMedia === "function" && matchMedia("(pointer: coarse)").matches;
    if (touch && !typing && !select) return;
    requestAnimationFrame(() => {
      field.current?.focus({ preventScroll: true });
      if (select) field.current?.setSelectionRange(select[0], select[1]);
    });
  };
  function go(i: number) {
    if (!lines.length) return;
    const j = Math.max(0, Math.min(lines.length - 1, i));
    setActiveId(lines[j].id);
    lastEdited.current = null;
    focusField();
  }
  const update = (id: string, patch: Partial<Line>, record = true) =>
    change(lines.map((l) => (l.id === id ? { ...l, ...patch } : l)), { record });

  function editText(text: string) {
    if (!active) return;
    // One undo step per line edited, not per keystroke (the text field has its own undo for that).
    const first = lastEdited.current !== active.id;
    lastEdited.current = active.id;
    update(active.id, { text }, first);
  }
  function approve() {
    if (!active) return;
    const text = active.text.replace(/\s+/g, " ").trim();
    if (!text) { toast.show("שורה ריקה לא מאושרת. הקלד את מה שכתוב, או מחק את השורה."); return; }
    update(active.id, { text, status: "approved" });
    if (idx < lines.length - 1) go(idx + 1);
    else toast.show("זו השורה האחרונה בעמוד.");
  }
  /** "הוסף למילון": the word is correct, the dictionary did not know it. It is not marked any
   *  more, on this page at once and on every page from now on; "בטל" takes it out again. */
  async function addWord(word: string) {
    const f = formOf(word);
    if (!f) return;
    setKnown((k) => new Set(k).add(f));
    try {
      await addToDictionary(f, slug);
      toast.show(`"${f}" נוסף למילון ולא יסומן יותר. אפשר להוציא אותו בעמוד "המילון" (עוד).`, 6000);
    } catch (e) {
      setKnown((k) => { const n = new Set(k); n.delete(f); return n; });
      toast.show(`"${f}" לא נוסף למילון: ${(e as Error).message}`);
    }
  }
  /** Alt+4: the marked word under the cursor (or the line's only marked word) to the dictionary. */
  function addWordAtCursor() {
    if (!active) return;
    const marks = dictionaryOnly(wordMarks(active, doubtMap));
    const at = field.current?.selectionStart ?? -1;
    const m = marks.find((x) => at >= x.start && at <= x.end) ?? (marks.length === 1 ? marks[0] : null);
    if (!m) { toast.show(marks.length ? "שים את הסמן על המילה המסומנת, ואז Alt+4." : "אין בשורה הזו מילה מסומנת."); return; }
    void addWord(m.text);
  }
  /** To the next line (after this one, wrapping) with a word the engine was unsure of,
   *  with that word selected, so typing replaces it. */
  function nextDoubt() {
    if (!lines.length) return;
    for (let k = 1; k <= lines.length; k++) {
      const l = lines[(idx + k + lines.length) % lines.length];
      const span = OUTSIDE_TEXT.includes(l.region) ? null : firstDoubtSpan(l, doubtMap);
      if (span) {
        setActiveId(l.id);
        lastEdited.current = null;
        focusField(span);
        return;
      }
    }
    toast.show(pending.length ? "אין עוד מילים מסופקות בעמוד. אפשר לקרוא את השאר ולאשר את העמוד." : "כל השורות בעמוד מאושרות.");
  }

  function approvePage() {
    const ok = lines.map((l) => (l.status !== "approved" && l.text.trim() && !OUTSIDE_TEXT.includes(l.region)
      ? { ...l, text: l.text.replace(/\s+/g, " ").trim(), status: "approved" as const } : l));
    const n = ok.filter((l, i) => l.status !== lines[i].status).length;
    setConfirmPage(false);
    if (!n) { toast.show("אין שורות לאשר."); return; }
    change(ok);
    const empty = lines.filter((l) => l.status !== "approved" && !l.text.trim() && !OUTSIDE_TEXT.includes(l.region)).length;
    toast.show(`אושרו ${n} שורות.${empty ? ` ${empty} שורות ריקות לא אושרו.` : ""} Ctrl+Z מבטל.`, 6000);
  }

  /** Choosing lines to approve together: a tick on each line in the list, Shift+click for a run. */
  const [picking, setPicking] = useState(false);
  const suspectIds = useMemo(() => lines.filter(suspectPlacement).map((l) => l.id), [lines]);
  // Several such lines on one page: the transcription has slipped here, not one stray line.
  const mainCount = useMemo(() => lines.filter((l) => l.region === "main").length, [lines]);
  const placementOff = suspectIds.length >= PAGE_OFF_LINES && suspectIds.length >= PAGE_OFF_SHARE * mainCount;
  // A line whose text looks like another line's is never offered as "likely right".
  const likelyIds = useMemo(() => lines.filter((l) => l.likely && l.status !== "approved" && l.text.trim() && !suspectPlacement(l)).map((l) => l.id), [lines]);
  // Lines the model is sure of (the owner, 14.12.2026): still as the engine read them, the doubt
  // check ran on them (its score weighs the lexicon, BEREL and a second model) and marked no word.
  // Never approved by themselves: they are only chosen, for a look and one approval (Ctrl+Z undoes).
  const sureIds = useMemo(() => lines.filter((l) => l.status !== "approved" && l.source === "engine" && !OUTSIDE_TEXT.includes(l.region)
    && l.text.trim() && l.text === l.engine_text && !l.unplaced && !suspectPlacement(l)
    && !!page?.doubt && l.id in page.doubt && page.doubt[l.id].length === 0 && !aiMap.get(l.id)?.length).map((l) => l.id), [lines, page?.doubt, aiMap]);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const lastPicked = useRef<string | null>(null);
  function togglePick(id: string, range: boolean) {
    const anchor = lastPicked.current;  // read now: the update below runs later
    setPicked((cur) => {
      const next = new Set(cur);
      if (range && anchor) {
        const a = lines.findIndex((l) => l.id === anchor), b = lines.findIndex((l) => l.id === id);
        const [lo, hi] = a < b ? [a, b] : [b, a];
        lines.slice(lo, hi + 1).forEach((l) => next.add(l.id));
      } else if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
    lastPicked.current = id;
  }
  function stopPicking() { setPicking(false); setPicked(new Set()); lastPicked.current = null; }
  /** Choose lines to approve together: the list of lines shows the ticks, so the page view opens. */
  function startPicking(ids: string[]) {
    if (mode !== "side") switchMode("side");
    setPicking(true); setPicked(new Set(ids));
  }
  function approvePicked() {
    const ok = lines.map((l) => (picked.has(l.id) && l.status !== "approved" && l.text.trim()
      ? { ...l, text: l.text.replace(/\s+/g, " ").trim(), status: "approved" as const } : l));
    const n = ok.filter((l, i) => l.status !== lines[i].status).length;
    const empty = lines.filter((l) => picked.has(l.id) && l.status !== "approved" && !l.text.trim()).length;
    if (n) change(ok);
    stopPicking();
    toast.show(n ? `${n === 1 ? "אושרה שורה אחת" : `אושרו ${n} שורות`}.${empty ? ` ${empty} שורות ריקות לא אושרו.` : ""} Ctrl+Z מבטל.`
      : "אין בין השורות שנבחרו שורות לאשר.", 6000);
  }

  function leaveUnsure() {
    if (!active) return;
    if (active.status === "approved") update(active.id, { status: "pending" });
    if (idx < lines.length - 1) go(idx + 1);
    toast.show("השורה נשארה לא מאושרת, ולא תיכנס לאימון.");
  }
  /** Mark an erased word or a hole in the paper (Moti, 16.12.2026), on the selected text; with
   *  no selection, on the word the cursor is inside, or, between words, at that place (letters
   *  that could not be read). The same again on a marked place takes the mark off. */
  function markText(kind: TextMarkKind) {
    if (!active) return;
    const el = field.current;
    const t = active.text;
    let s = el ? el.selectionStart : t.length, e = el ? el.selectionEnd : s;
    if (s === e) {
      const letter = (i: number) => i >= 0 && i < t.length && !/\s/.test(t[i]);
      if (letter(s - 1) && letter(s)) {
        while (letter(s - 1)) s--;
        while (letter(e)) e++;
      }
    }
    let box = s < e ? spanBox(active, s, e) : null;
    if (s === e) {
      // Between the word before and the word after, on the scan (Hebrew: the earlier word is to the right).
      const before = [...t.slice(0, s).matchAll(/\S+/g)].pop();
      const after = t.slice(s).match(/\S+/);
      const a = before?.index !== undefined ? spanBox(active, before.index, before.index + before[0].length) : null;
      const b = after?.index !== undefined ? spanBox(active, s + after.index, s + after.index + after[0].length) : null;
      if (a && b && b[0] + b[2] < a[0]) {
        const y0 = Math.min(a[1], b[1]), y1 = Math.max(a[1] + a[3], b[1] + b[3]);
        box = [b[0] + b[2], y0, a[0] - (b[0] + b[2]), y1 - y0];
      }
    }
    const { marks, added } = toggleMark(active, kind, s, e, box ?? undefined);
    update(active.id, { marks });
    const m = added ? marks?.find((x) => x.kind === kind && x.start <= Math.max(s, e) && x.end >= Math.min(s, e)) : null;
    requestAnimationFrame(() => {
      el?.focus({ preventScroll: true });
      if (m) el?.setSelectionRange(m.end, m.end);
    });
    const key = kind === "erased" ? "Alt+5" : "Alt+6";
    if (!added) { toast.show(`הסימון "${TEXT_MARK_LABEL[kind]}" הוסר. ${key} באותו מקום מחזיר אותו.`); return; }
    const what = kind === "erased"
      ? (m?.t ? `המילים "${m.t}" סומנו כמחוקות` : "סומן מקום של מחיקה שאי אפשר לקרוא")
      : (m?.t ? `"${m.t}" סומן כחור בנייר (מה שהשלמת)` : "סומן חור בנייר במקום הזה");
    const train = kind === "hole" || !m?.t ? " השורה לא תיכנס לאימון." : "";
    toast.show(`${what}.${train} ${key} שוב באותו מקום מוריד את הסימון.`);
  }
  function remove() {
    if (!active) return;
    const next = lines[idx + 1] ?? lines[idx - 1] ?? null;
    change(lines.filter((l) => l.id !== active.id));
    setActiveId(next?.id ?? null);
    toast.show("השורה נמחקה. Ctrl+Z מחזיר אותה.");
  }
  function setRegion(region: Region) { if (active) update(active.id, { region }); }

  function startDrawing() {
    setMode("side");
    setDrawing([]);
    toast.show("לחץ בסריקה על תחילת השורה החסרה ואחר כך על סופה, על קו הכתיבה.", 6000);
  }
  function addPoint(p: Point) {
    if (!drawing || !page) return;
    const pt = clampPoint(p, page.image.width, page.image.height);
    if (drawing.length === 0) { setDrawing([pt]); return; }
    const geo = drawnLine(drawing[0], pt, lines);
    const fit = (ps: Point[]) => ps.map((q) => clampPoint(q, page.image.width, page.image.height));
    const line: Line = {
      id: newLineId(), order: active ? active.order + 0.5 : lines.length, region: "main",
      baseline: fit(geo.baseline), boundary: fit(geo.boundary), text: "", words: [], engine_text: "",
      llm: null, source: "manual", status: "pending", model_version: null,
    };
    // Put where its place on the page puts it: inside a window or a column, not just after
    // the line that happened to be selected (Birdugo p10, 13.12.2026).
    change(placedByColumns(lines, [...lines, line], [line.id]));
    setDrawing(null);
    setActiveId(line.id);
    focusField();
    toast.show("נוספה שורה. המודל חותך אותה לפי הכתב וקורא אותה, וזה לוקח עד חצי דקה. אפשר להקליד בינתיים.", 8000);
    void cutAndRead([{ id: line.id, fill: true }], "added");
  }

  /** Lines made here (a missing line added with two clicks, or the pieces of a split line):
   *  saved first, then the engine cuts each to the writing around its baseline, as the line
   *  finder cuts, and reads it. Text typed meanwhile stays; "fill" lines whose text was not
   *  touched take what the engine read. */
  async function cutAndRead(items: { id: string; fill: boolean }[], what: "added" | "split") {
    if (!items.length) return;
    const ids = items.map((i) => i.id);
    setReading((r) => [...r, ...ids]);
    const one = what === "added" ? "השורה החדשה" : items.length === 2 ? "שני החלקים" : "החלקים";
    try {
      if (!(await flush())) { toast.show(`לא הצלחתי לשמור את העמוד, ולכן המודל לא קרא את ${one}. נסה "התאם את גבולות השורה" ב"עוד פעולות".`, 8000); return; }
      const p = pageRef.current!;
      const asked = items.map((i) => ({ ...i, line: p.lines.find((l) => l.id === i.id) })).filter((i) => i.line);
      if (!asked.length) return; // undone before it was saved
      const sent = new Map(asked.map((i) => [i.id, i.line!.text]));
      holdSave.current = true;
      const { job_id } = await cutAndReadLines(slug, pageNo, p.revision, asked.map((i) => ({ id: i.id, baseline: i.line!.baseline })));
      const r = await waitForJob<{ status: string; revision: number; lines?: Line[]; uncut?: string[] }>(job_id);
      if (r.status === "conflict" || !r.lines) {
        holdSave.current = false;
        toast.show("העמוד השתנה בינתיים ממקום אחר. טוען אותו מחדש.", 6000);
        await reload();
        return;
      }
      const got = new Map(r.lines.map((l) => [l.id, l]));
      const fill = new Map(asked.map((i) => [i.id, i.fill]));
      const cur = pageRef.current!;
      let differs = false;
      const merged = cur.lines.map((l) => {
        const n = got.get(l.id);
        if (!n) return l;
        const take = fill.get(l.id) && l.status !== "approved" && l.text === sent.get(l.id) && n.engine_text.trim() !== "";
        const m = { ...l, baseline: n.baseline, boundary: n.boundary, words: n.words, engine_text: n.engine_text,
                    model_version: n.model_version, text: take ? n.engine_text : l.text };
        if (m.text !== n.text || m.status !== n.status || m.region !== n.region) differs = true;
        return m;
      });
      const next = { ...cur, revision: r.revision, lines: merged };
      pageRef.current = next;
      setPage(next);
      holdSave.current = false;
      if (differs) dirty.current = true;
      if (dirty.current) { setSave({ kind: "pending" }); scheduleSave(0); }
      const uncut = (r.uncut ?? []).filter((i) => got.has(i)).length;
      const read = r.lines.filter((l) => l.engine_text.trim()).length;
      if (what === "added") {
        const n = r.lines[0];
        toast.show((uncut ? "לא הצלחתי לחתוך את השורה סביב הקו שסימנת, ולכן היא נקראה בתוך המסגרת שלה. " : "השורה נחתכה לפי הכתב. ")
          + (n.engine_text.trim() ? `המודל קרא: ${n.engine_text}` : "המודל לא קרא בה מילים. בדוק ב\"התאם את גבולות השורה\" שהיא מסומנת על הכתב."), 9000);
        if (manuscript.has_transcription) setRealignAsk("added");
      } else {
        toast.show(`${r.lines.length === 2 ? "שני החלקים" : `${r.lines.length} החלקים`} נחתכו לפי הכתב ונקראו מחדש`
          + (read < r.lines.length ? ` (ב-${r.lines.length - read} המודל לא קרא מילים)` : "")
          + (uncut ? `. ${uncut === 1 ? "חלק אחד לא נחתך ונקרא" : `${uncut} חלקים לא נחתכו ונקראו`} בתוך המסגרת שלו` : "") + ".", 8000);
      }
    } catch (e) {
      toast.show(`המודל לא הצליח לחתוך ולקרוא את ${one}: ${(e as Error).message}. אפשר להקליד, או לנסות שוב ב"התאם את גבולות השורה".`, 9000);
    } finally {
      if (holdSave.current) { holdSave.current = false; if (dirty.current) scheduleSave(0); }
      setReading((r) => r.filter((x) => !ids.includes(x)));
    }
  }

  // ---------------------------------------------------------------- fixing the lines
  /** Two lines the engine cut apart become one. What the engine read is kept (the engine
   *  takes it from the two originals); an undo brings the two back. */
  /** Pieces of one line (in reading order) as one line. */
  function joined(pieces: Line[]): Line {
    const geo = pieces.slice(1).reduce((g, p) => mergedGeometry({ ...pieces[0], ...g }, p),
                                       { baseline: pieces[0].baseline, boundary: pieces[0].boundary });
    return {
      id: newLineId(), order: Math.min(...pieces.map((p) => p.order)), region: pieces[0].region,
      baseline: geo.baseline, boundary: geo.boundary, text: pieces.map((p) => p.text).filter((t) => t.trim()).join(" "),
      words: pieces.flatMap((p) => p.words), engine_text: pieces.map((p) => p.engine_text).filter(Boolean).join(" "),
      llm: null, source: pieces.every((p) => p.source === "engine") ? "engine" : "manual",
      status: "pending", model_version: pieces[0].model_version, derived_from: pieces.map((p) => p.id),
      marks: joinMarks(pieces),
    };
  }
  function mergeWith(otherId: string) {
    setTool(null);
    if (!active || otherId === active.id) return;
    const other = lines.find((l) => l.id === otherId);
    if (!other) return;
    const pair = readingPair(active, other);
    const merged = joined(pair);
    change([...lines.filter((l) => l.id !== pair[0].id && l.id !== pair[1].id), merged]);
    setActiveId(merged.id);
    focusField();
    toast.show("השורות אוחדו. בדוק את הטקסט ואשר. Ctrl+Z מחזיר אותן.", 6000);
  }
  /** Lines cut by a window in the writing: join every such group into one line (one undo). */
  function mergeWindows(groups: string[][]) {
    if (!groups.length) return;
    const byId = new Map(lines.map((l) => [l.id, l]));
    const gone = new Set(groups.flat());
    const made = groups.map((g) => joined(g.map((id) => byId.get(id)!).filter(Boolean)));
    change([...lines.filter((l) => !gone.has(l.id)), ...made]);
    const keep = made.find((m) => m.derived_from!.includes(activeId ?? "")) ?? made[0];
    setActiveId(keep.id);
    focusField();
    toast.show(groups.length === 1 ? "השורה אוחדה לשורה אחת. Ctrl+Z מחזיר את החלקים." : `${groups.length} שורות אוחדו, כל אחת לשורה אחת. Ctrl+Z מחזיר את החלקים.`, 6000);
  }
  function mergeNext() {
    const next = lines[idx + 1];
    if (!next) { toast.show("זו השורה האחרונה בעמוד."); return; }
    mergeWith(next.id);
  }
  /** Cut the active line in two at the clicked point (image x). */
  function splitAt(p: Point) {
    setTool(null);
    if (!active || !page) return;
    const geo = splitGeometry(active, p[0]);
    if (!geo) { toast.show("לחץ בתוך השורה המסומנת, לא קרוב מדי לקצה שלה."); return; }
    const [rightText, leftText] = splitText(active, p[0]);
    const piece = (g: { baseline: Point[]; boundary: Point[] }, text: string, order: number): Line => ({
      id: newLineId(), order, region: active.region, baseline: g.baseline, boundary: g.boundary, text,
      words: [], engine_text: "", llm: null, source: active.source, status: "pending",
      model_version: active.model_version, derived_from: [active.id],
    });
    const right = piece(geo.right, rightText, active.order), left = piece(geo.left, leftText, active.order + 0.5);
    // Erased words and holes go with the piece they are in.
    right.marks = pieceMarks(active.text, active.marks, rightText);
    left.marks = pieceMarks(active.text, active.marks, leftText, Math.max(0, active.text.indexOf(rightText.trim()) + rightText.trim().length));
    const next = placedByColumns(lines, [...lines.filter((l) => l.id !== active.id), right, left], [left.id]);
    change(next);
    setActiveId(right.id);
    // Each piece is cut to its own writing and read again; a piece whose text was still what
    // the engine read takes the new reading.
    const untouched = active.status !== "approved" && active.text === active.engine_text;
    void cutAndRead([{ id: right.id, fill: untouched }, { id: left.id, fill: untouched }], "split");
    focusField();
    const moved = next.find((l) => l.id === left.id)!.order !== next.find((l) => l.id === right.id)!.order + 1;
    toast.show(moved ? "השורה פוצלה לשתיים, והחלק השמאלי עבר לטור השמאלי. בדוק את הטקסט של כל חלק. Ctrl+Z מבטל."
      : "השורה פוצלה לשתיים. בדוק את הטקסט של כל חלק. Ctrl+Z מבטל.", 7000);
    if (moved && manuscript.has_transcription) setRealignAsk(true);
  }
  /** Writing that runs sideways along a margin, which the line finder leaves as specks: the
   *  engine reads the area turned and adds margin lines (nothing else on the page changes). */
  const [sidewaysBusy, setSidewaysBusy] = useState(false);
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [reviewOpen, setReviewOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  // Who wrote this page (the owner, 14.12.2026: a file can hold several hands); the manuscript's
  // writer applies when the page has none of its own.
  const [pageWriters, setPageWriters] = useState<Record<string, string>>(manuscript.page_writers ?? {});
  const [writerOpen, setWriterOpen] = useState(false);
  const [writerDraft, setWriterDraft] = useState("");
  const pageWriter = pageWriters[String(pageNo)] ?? null;
  // Our writer finder's guess for this page (writers.py; not an AI service), made once when the
  // page is read. Opening a page only shows it; a new guess is made only when the owner opens
  // "the page's writer" (the owner, 22.12.2026).
  type WriterGuess = { writer: string | null; closeness: "very" | "close" | "unknown" | "none"; note?: string;
    candidates: { writer: string; distance: number }[]; known_writers?: number };
  const [guessW, setGuessW] = useState<WriterGuess | null>(null);
  const [guessing, setGuessing] = useState(false);
  const guessPage = useRef(pageNo);
  guessPage.current = pageNo;
  const askGuess = useCallback(async (anew: boolean) => {
    if (anew) setGuessing(true);
    try {
      const r = await fetch(`/api/engine/v1/manuscripts/${slug}/pages/${pageNo}/writer-guess${anew ? "?ask=true" : ""}`);
      const g = r.ok ? await r.json() : null;
      if (g && guessPage.current === pageNo) setGuessW(g);  // not the guess of a page left meanwhile
    } catch { /* no guess, nothing shown */ }
    if (anew && guessPage.current === pageNo) setGuessing(false);
  }, [slug, pageNo]);
  useEffect(() => { setGuessW(null); setGuessing(false); }, [pageNo]);
  async function saveWriter(name: string) {
    const r = await fetch(`/api/engine/v1/manuscripts/${slug}/meta`, { method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ page_writers: { [String(pageNo)]: name } }) });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) { toast.show(typeof data.detail === "string" ? data.detail : "לא נשמר.", 6000); return; }
    setPageWriters(data.page_writers ?? {});
    setWriterOpen(false);
    toast.show(name.trim() ? `כותב העמוד: ${name.trim()}.` : "לעמוד אין כותב משלו; חל הכותב של כתב היד.");
  }
  // The AI tools (review, assistant) are open to every signed-in user, editors too (15.12.2026).
  const signedIn = user != null;
  // "Mark doubtful words" on this page (admins only, 15.12.2026: no longer after every reading).
  // First the cost (from the doubt runs logged so far), then the run on the admin's word.
  const [doubtAsk, setDoubtAsk] = useState<{ usd: number | null } | null>(null);
  const [doubtBusy, setDoubtBusy] = useState(false);
  async function askPageDoubt() {
    try {
      const r = await fetch(`/api/engine/v1/manuscripts/${slug}/doubt/estimate`);
      const d = await r.json().catch(() => ({}));
      setDoubtAsk({ usd: r.ok ? d.usd_billed_per_page ?? null : null });
    } catch { setDoubtAsk({ usd: null }); }
  }
  async function runPageDoubt() {
    setDoubtAsk(null);
    setDoubtBusy(true);
    try {
      if (!(await flush())) { toast.show("לא הצלחתי לשמור קודם את השינויים בעמוד. נסה שוב."); return; }
      toast.show("מסמן מילים מסופקות בעמוד… זה לוקח דקה-שתיים.", 120000);
      const r = await fetch(`/api/engine/v1/manuscripts/${slug}/pages/${pageNo}/doubt`, { method: "POST" });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `שגיאה ${r.status}`);
      await waitForJob(d.job_id, 10 * 60_000);
      await reload();
      toast.show("הסימון הסתיים: המילים המסופקות מסומנות בשורות.", 7000);
    } catch (e) {
      toast.show(`הסימון נכשל: ${(e as Error).message}`, 8000);
    } finally {
      setDoubtBusy(false);
    }
  }
  async function readSidewaysNow() {
    if (sidewaysBusy) return;
    setSidewaysBusy(true);
    try {
      if (!(await flush())) { toast.show("לא הצלחתי לשמור קודם את השינויים בעמוד. נסה שוב."); return; }
      toast.show("קורא כתב שכתוב לרוחב… זה לוקח כחצי דקה.", 30000);
      const { job_id } = await readSideways(slug, pageNo);
      const r = await waitForJob<{ status: string; report?: { added?: number; specks_removed?: number; areas?: unknown[] } }>(job_id);
      if (r.status === "conflict") { toast.show("העמוד השתנה בינתיים. טוען אותו מחדש; נסה שוב.", 6000); await reload(); return; }
      const added = r.report?.added ?? 0;
      if (added > 0) {
        await reload();
        toast.show(`נוספו ${added} שורות של כתב לרוחב (שוליים). בדוק אותן. הסימון "השורות בעמוד מזוהות נכון" הוסר עד שתבדוק.`, 9000);
      } else {
        toast.show((r.report?.areas?.length ?? 0) === 0 ? "לא נמצא בעמוד אזור של כתמים שיכול להיות כתב לרוחב."
          : "נבדק האזור שנראה כמו כתב לרוחב, אבל לא נמצאו בו שורות ברורות. לא השתנה כלום.", 7000);
      }
    } catch (e) {
      toast.show(`הקריאה נכשלה: ${(e as Error).message}`, 7000);
    } finally {
      setSidewaysBusy(false);
    }
  }
  /** Every line that runs across the gap between the two columns, cut at the gap, and the page
   *  in column order (right column, then left). One Ctrl+Z brings it all back. */
  function splitAcrossGutter() {
    if (!page || !gapOf.size) return;
    const out: Line[] = [];
    const pieces: { id: string; fill: boolean }[] = [];
    let n = 0;
    for (const l of lines) {
      const X = gapOf.get(l.id);
      const geo = X === undefined ? null : splitGeometry(l, X);
      if (!geo || X === undefined) { out.push(l); continue; }
      const [rt, lt] = splitText(l, X);
      const base = { region: l.region, words: [], engine_text: "", llm: null, source: l.source, status: "pending" as const,
        model_version: l.model_version, derived_from: [l.id] };
      const r = { ...base, id: newLineId(), order: l.order, baseline: geo.right.baseline, boundary: geo.right.boundary, text: rt,
        marks: pieceMarks(l.text, l.marks, rt) };
      const lf = { ...base, id: newLineId(), order: l.order + 0.5, baseline: geo.left.baseline, boundary: geo.left.boundary, text: lt,
        marks: pieceMarks(l.text, l.marks, lt, Math.max(0, l.text.indexOf(rt.trim()) + rt.trim().length)) };
      out.push(r, lf);
      const untouched = l.status !== "approved" && l.text === l.engine_text;
      pieces.push({ id: r.id, fill: untouched }, { id: lf.id, fill: untouched });
      n++;
    }
    if (!n) { toast.show("לא מצאתי שורות שחוצות את הרווח בין הטורים."); return; }
    change(columnOrder(out));
    toast.show(`${n === 1 ? "שורה אחת פוצלה" : `${n} שורות פוצלו`} בין הטורים, והעמוד מסודר: הטור הימני ואחריו השמאלי. המודל חותך עכשיו כל חלק לפי הכתב וקורא אותו מחדש.`, 9000);
    void cutAndRead(pieces, "split");
    if (manuscript.has_transcription) setRealignAsk(true);
  }
  /** The page in column order (right column, then left), keeping texts and approvals. */
  function orderByColumns() {
    if (inColumnOrder(lines)) { toast.show("השורות כבר מסודרות לפי הטורים."); return; }
    change(columnOrder(lines));
    if (manuscript.has_transcription) setRealignAsk(true);
    else toast.show("השורות סודרו: הטור הימני ואחריו השמאלי. Ctrl+Z מבטל.", 6000);
  }
  /** Lines after a split: on a page in column order it stays in column order; otherwise only
   *  the new pieces move, each after the line column order puts before it. */
  function placedByColumns(before: Line[], after: Line[], moved: string[]): Line[] {
    // A line cut into a right-column piece and a left-column piece: the page is read by
    // columns, so all of it is put in column order (Ctrl+Z brings the old order back).
    const kinds = columnKinds(after);
    const across = moved.some((id) => {
      const piece = after.find((l) => l.id === id);
      const sibling = after.find((l) => l.id !== id && piece?.derived_from?.length && l.derived_from?.[0] === piece.derived_from[0]);
      return kinds.get(id) === "L" && !!sibling && kinds.get(sibling.id) === "R";
    });
    if (across || inColumnOrder(before)) return columnOrder(after);
    const col = columnOrder(after);
    const at = new Map(after.map((l) => [l.id, l.order]));
    for (const id of moved) {
      const i = col.findIndex((l) => l.id === id);
      const prev = i > 0 ? col[i - 1].id : null;
      at.set(id, prev === null ? -1 : at.get(prev)! + 0.25);
    }
    return after.map((l) => ({ ...l, order: at.get(l.id)! }));
  }
  /** Put the lines in reading order by clicking them, from the given line on (null: from the top). */
  function startOrder(fromId: string | null) {
    setMode("side");
    setDrawing(null);
    setBoxEdit(null);
    setOrderFrom(fromId);
    setPlaced([]);
    setTool("order");
  }
  function finishOrder() {
    setTool(null);
    if (placed.length > 0 && manuscript.has_transcription) setRealignAsk(true);
    else toast.show("הסדר נשמר.");
  }
  /** The transcription again over this page's lines, in their order now. One undo brings back
   *  the texts as they were. */
  async function realign() {
    if (realignBusy) return;
    setRealignBusy(true);
    try {
      if (!(await flush())) { toast.show("לא הצלחתי לשמור קודם את השינויים בעמוד. נסה שוב."); return; }
      const p = pageRef.current!;
      const r = await realignPage(slug, pageNo, p.revision);
      history.current.push(p.lines);
      const next = { ...p, revision: r.page_json.revision, lines: sortLines(r.page_json.lines) };
      pageRef.current = next;
      setPage(next);
      setRealignAsk(false);
      toast.show(r.changed === 0 ? "התעתוק כבר היה משובץ נכון. לא השתנה כלום."
        : `התעתוק שובץ מחדש: ${r.approved} שורות אושרו, ${r.suggested} מחכות לבדיקה${r.unmatched ? `, ב-${r.unmatched} לא נמצא טקסט מתאים` : ""}. Ctrl+Z מחזיר.`, 9000);
    } catch (e) {
      if (e instanceof EngineError && e.status === 409) { toast.show("העמוד השתנה בינתיים. טוען אותו מחדש; נסה שוב.", 6000); await reload(); }
      else toast.show(`השיבוץ נכשל: ${(e as Error).message}`, 7000);
    } finally {
      setRealignBusy(false);
    }
  }
  /** The person's own transcription of this page, pasted: split over its lines in their order
   *  now. One undo brings back the texts as they were. */
  async function pastePage() {
    if (pasteBusy || !pasteText.trim()) return;
    setPasteBusy(true);
    try {
      if (!(await flush())) { toast.show("לא הצלחתי לשמור קודם את השינויים בעמוד. נסה שוב."); return; }
      const p = pageRef.current!;
      const r = await pastePageTranscription(slug, pageNo, p.revision, pasteText);
      history.current.push(p.lines);
      const next = { ...p, revision: r.page_json.revision, lines: sortLines(r.page_json.lines) };
      pageRef.current = next;
      setPage(next);
      setPasteOpen(false);
      setPasteText("");
      toast.show(`התעתוק שובץ בעמוד: ${r.approved} שורות אושרו, ${r.suggested} מחכות לבדיקה`
        + `${r.unmatched ? `, ב-${r.unmatched} לא נמצא טקסט מתאים` : ""}`
        + `${r.unused_tail_chars > 40 ? `. סוף הטקסט (${r.unused_tail_chars} אותיות) לא שובץ: אולי הוא מהעמוד הבא` : ""}. Ctrl+Z מחזיר.`, 10000);
    } catch (e) {
      if (e instanceof EngineError && e.status === 409) { toast.show("העמוד השתנה בינתיים. טוען אותו מחדש; נסה שוב.", 6000); await reload(); }
      else toast.show(`השיבוץ נכשל: ${(e as Error).message}`, 7000);
    } finally {
      setPasteBusy(false);
    }
  }
  async function markSpan(which: "start" | "end", on: boolean) {
    if (!active) return;
    try {
      const r = await markTranscription(slug, which, on ? pageNo : null, on ? active.id : null);
      setSpanMarks(r.transcription_marks);
      const what = which === "start" ? "מתחיל" : "נגמר";
      toast.show(on
        ? `סומן: התעתוק ${what} בשורה ${idx + 1} בעמוד ${pageNo}. השיבוץ הבא יתחשב בזה: ב-⋮ של כתב היד, "העלה תעתוק" ← "שבץ שוב את התעתוק שהועלה".`
        : `הסימון בוטל. השיבוץ הבא ימצא לבד איפה התעתוק ${what}.`, 10000);
    } catch (e) {
      toast.show(`הסימון לא נשמר: ${(e as Error).message}`, 7000);
    }
  }
  /** The column of one line, set by hand (or back to found automatically). */
  function setLineColumn(id: string, col: "R" | "L" | "full" | null) {
    change(lines.map((l) => {
      if (l.id !== id) return l;
      const { column: _old, ...rest } = l; // eslint-disable-line @typescript-eslint/no-unused-vars
      return col ? { ...rest, column: col } : rest;
    }));
    toast.show(col ? `שורה ${lines.findIndex((l) => l.id === id) + 1}: ${col === "R" ? "טור ימין" : col === "L" ? "טור שמאל" : "רוחב מלא"}. Ctrl+Z מחזיר.` : "הטור של השורה יזוהה שוב לבד.");
  }
  /** A word between the lines attached to line n (right after it), or to no line (n null). */
  function attachTo(id: string, n: number | null) {
    const parent = n === null ? null : lines[n - 1];
    if (parent && parent.id === id) return;
    const next = afterTheirLine(lines.map((l) => (l.id === id ? { ...l, of: parent ? parent.id : null } : l)));
    change(next);
    setActiveId(id);
    if (manuscript.has_transcription) setRealignAsk(true);
    // The line's number after the move (a line after the word moves up by one).
    const at = parent ? next.findIndex((l) => l.id === parent.id) + 1 : 0;
    toast.show(parent ? `המילה שבין השורות שייכת עכשיו לשורה ${at} ובאה מיד אחריה. Ctrl+Z מחזיר.` : "המילה שבין השורות כבר לא משויכת לשורה. Ctrl+Z מחזיר.", 6000);
  }
  /** A line moved to another number on the page; the others keep their order. */
  function moveLineTo(id: string, n: number) {
    const from = lines.findIndex((l) => l.id === id);
    const to = Math.max(0, Math.min(lines.length - 1, n - 1));
    if (from < 0 || from === to) return;
    const rest = lines.filter((l) => l.id !== id);
    const next = [...rest.slice(0, to), lines[from], ...rest.slice(to)].map((l, i) => ({ ...l, order: i }));
    change(next);
    setActiveId(id);
    if (manuscript.has_transcription) setRealignAsk(true);
    toast.show(`שורה ${from + 1} עברה למקום ${to + 1}. Ctrl+Z מחזיר.`, 6000);
  }
  /** The clicked line comes right after the last line placed. The others keep their order. */
  function placeNext(id: string) {
    if (placed.includes(id) || id === orderFrom) { toast.show("השורה הזו כבר במקומה. לחץ על השורה שבאה אחריה."); return; }
    const last = placed[placed.length - 1] ?? orderFrom;
    const rest = lines.filter((l) => l.id !== id);
    const at = last ? rest.findIndex((l) => l.id === last) + 1 : 0;
    const moved = lines.find((l) => l.id === id)!;
    const next = [...rest.slice(0, at), moved, ...rest.slice(at)].map((l, i) => ({ ...l, order: i }));
    change(next);
    setPlaced([...placed, id]);
    setActiveId(id);
  }
  function startTool(t: "merge" | "split") {
    if (t === "split") setMode("side");
    setDrawing(null);
    setBoxEdit(null);
    setTool(t);
  }
  function startBox() {
    if (!active) return;
    setMode("side");
    setDrawing(null);
    setTool(null);
    // A frame shaped freely before (four corners) is shown as it is; otherwise the line's box.
    // Otherwise a frame turned to the line's slant, just around it: an upright box around a
    // slanted line is much taller than the line and covers the lines above and below.
    const own = active.boundary.length === 4 ? quadFrom(active.boundary.map((p) => [Math.round(p[0]), Math.round(p[1])])) : null;
    const slant = own ? null : slantedFrame(active);
    const b = lineBox(active);
    const q = own ?? (slant ? quadFrom(slant) : null) ?? quadOf([Math.round(b.x), Math.round(b.y), Math.round(b.x + b.w), Math.round(b.y + b.h)]);
    const bl = active.baseline.length >= 2 ? active.baseline.map((p) => [Math.round(p[0]), Math.round(p[1])] as Point) : null;
    setBoxEdit({ id: active.id, box: q, start: q, kind: bl ? "line" : "frame", bl: bl ?? undefined, blStart: bl ?? undefined, ends: [null, null] });
  }
  /** An end of the baseline dragged: the baseline with both ends where they are now. */
  function moveBaselineEnd(which: 0 | 1, to: Point) {
    setBoxEdit((x) => {
      if (!x?.blStart) return x;
      const ends: [Point | null, Point | null] = [...(x.ends ?? [null, null])] as [Point | null, Point | null];
      ends[which] = to;
      let bl = x.blStart;
      if (ends[1]) bl = movedBaselineEnd(bl, 1, ends[1]);
      if (ends[0]) bl = movedBaselineEnd(bl, 0, ends[0]);
      return { ...x, ends, bl };
    });
  }
  /** Drawing on: the outline starts from the line's own outline (or from the frame, if its
   *  corners were moved), and each loop drawn adds its area to it. */
  function startDrawArea(mode: "add" | "remove" = "add") {
    setBoxEdit((x) => {
      if (!x) return x;
      const line = lines.find((l) => l.id === x.id);
      const moved = JSON.stringify(x.box) !== JSON.stringify(x.start);
      const base = x.outline ?? (moved || !line || line.boundary.length < 3 ? x.box.map((p) => [...p] as Point) : line.boundary.map((p) => [Math.round(p[0]), Math.round(p[1])] as Point));
      return { ...x, outline: base, draw: mode };
    });
  }
  function addLoop(loop: Point[]) {
    const x = boxEdit;
    if (!x?.outline) return;
    const next = x.draw === "remove" ? removeArea(x.outline, loop) : addArea(x.outline, loop);
    if (!next) {
      toast.show(x.draw === "remove"
        ? "צייר את ההסרה כך שתקיף את החלק שצריך לצאת מהשורה, מלמעלה או מלמטה, ולא את כל השורה."
        : "צייר את התוספת כך שתתחיל בתוך השורה או צמוד אליה, ותקיף את המילה.");
      return;
    }
    setBoxEdit({ ...x, outline: next });
  }
  async function saveBox() {
    if (!boxEdit || boxBusy) return;
    setBoxBusy(true);
    try {
      if (!(await flush())) { toast.show("לא הצלחתי לשמור קודם את השינויים בעמוד. נסה שוב."); return; }
      const rev = pageRef.current!.revision;
      const { job_id } = await rereadLineBox(slug, pageNo, boxEdit.id, rev,
        boxEdit.kind === "line" && boxEdit.bl ? { baseline: boxEdit.bl }
          : boxEdit.outline ? { polygon: boxEdit.outline } : boxOf(boxEdit.box) ?? boxEdit.box);
      const r = await waitForJob<{ status: string; revision: number; line?: Line; wrapped?: boolean; added?: Line[] }>(job_id);
      if (r.status === "conflict" || !r.line) {
        toast.show("העמוד השתנה בינתיים ממקום אחר. טוען אותו מחדש; נסה שוב.", 6000);
        await reload();
        return;
      }
      const added = r.added ?? [];
      if (added.length) {
        // A word between the lines that the frame took in became a line of its own, right after
        // this one (the engine renumbered the page): the page is loaded again as stored.
        await reload();
      } else {
        const p = pageRef.current!;
        const next = { ...p, revision: r.revision, lines: p.lines.map((l) => (l.id === r.line!.id ? r.line! : l)) };
        pageRef.current = next;
        setPage(next);
        history.current = []; // the new box is stored in the engine; an undo could not bring the old one back
      }
      setBoxEdit(null);
      const how = boxEdit.kind === "frame" ? (r.wrapped ? "המסגרת נעטפה לפי הכתב. " : "לא מצאתי כתב בתוך המסגרת, אז היא נשארה כמו שציירת. ") : "";
      const n = (pageRef.current?.lines.findIndex((l) => l.id === r.line!.id) ?? -1) + 1;
      const between = added.length
        ? ` ${added.length === 1 ? "המילה שבין השורות נשמרה" : `${added.length} המילים שבין השורות נשמרו`} כשורה "בין השורות" של שורה ${n}, ומיד אחריה: ${added.map((a) => a.engine_text || "?").join(" · ")}. שייכת לשורה אחרת? משנים את זה בשורה שלה.`
        : "";
      toast.show(how + (r.line.engine_text ? `השורה נקראה מחדש: ${r.line.engine_text}` : "המנוע לא קרא בה מילים.") + between, added.length ? 12000 : 8000);
      focusField();
    } catch (e) {
      toast.show(`הקריאה מחדש נכשלה: ${(e as Error).message}`, 7000);
    } finally {
      setBoxBusy(false);
    }
  }
  function setLayoutChecked(on: boolean) {
    const p = pageRef.current;
    if (!p) return;
    const next = { ...p, layout_checked: on };
    pageRef.current = next;
    setPage(next);
    dirty.current = true;
    setSave({ kind: "pending" });
    scheduleSave();
  }
  const pickLine = (id: string) => {
    if (tool === "merge") { mergeWith(id); return; }
    if (tool === "order") { placeNext(id); return; }
    setActiveId(id); lastEdited.current = null; focusField();
  };

  // ---------------------------------------------------------------- keyboard
  const keys = useRef<(e: KeyboardEvent) => void>(() => {});
  keys.current = (e: KeyboardEvent) => {
    if (trainOpen || searchOpen !== null || pasteOpen) return;
    if (keysOpen) { if (e.key === "Escape") setKeysOpen(false); return; }
    const inField = (e.target as HTMLElement)?.id === "line-field";
    if (e.key === "Escape" && drawing) { setDrawing(null); toast.show("ההוספה בוטלה."); return; }
    if (e.key === "Escape" && tool === "order") { finishOrder(); return; }
    if (e.key === "Escape" && tool) { setTool(null); return; }
    if (e.key === "Escape" && boxEdit && !boxBusy) { setBoxEdit(null); return; }
    if (e.altKey && e.key === "ArrowDown") { e.preventDefault(); go(idx + 1); return; }
    if (e.altKey && e.key === "ArrowUp") { e.preventDefault(); go(idx - 1); return; }
    if (e.altKey && e.code === "Digit1") { e.preventDefault(); approve(); return; }
    if (e.altKey && e.code === "Digit2") { e.preventDefault(); leaveUnsure(); return; }
    if (e.altKey && e.code === "Digit3") { e.preventDefault(); nextDoubt(); return; }
    if (e.altKey && e.code === "Digit4") { e.preventDefault(); addWordAtCursor(); return; }
    if (e.altKey && e.code === "Digit5") { e.preventDefault(); markText("erased"); return; }
    if (e.altKey && e.code === "Digit6") { e.preventDefault(); markText("hole"); return; }
    if (e.altKey && e.code === "KeyF") { e.preventDefault(); openSearch(); return; }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !e.shiftKey && !inField) { e.preventDefault(); undo(); return; }
    if (e.key === "Enter" && inField && !e.isComposing) { e.preventDefault(); approve(); }
    if (e.key === "?" && !inField && !(e.target instanceof HTMLInputElement) && !(e.target instanceof HTMLTextAreaElement)) { e.preventDefault(); setKeysOpen(true); }
  };
  useEffect(() => {
    const h = (e: KeyboardEvent) => keys.current(e);
    addEventListener("keydown", h);
    return () => removeEventListener("keydown", h);
  }, []);

  function openSearch() {
    const f = field.current;
    const sel = f && document.activeElement === f && f.selectionStart !== f.selectionEnd
      ? f.value.slice(f.selectionStart ?? 0, f.selectionEnd ?? 0).trim() : "";
    setSearchOpen(sel);
  }

  function switchMode(m: Mode) {
    setMode(m);
    try { localStorage.setItem("maatik-mode", m); } catch { /* no storage */ }
  }

  // ---------------------------------------------------------------- render
  const approved = lines.filter((l) => l.status === "approved").length;
  const pending = lines.filter((l) => l.status !== "approved" && !OUTSIDE_TEXT.includes(l.region));
  const pendingDoubt = pending.filter((l) => wordMarks(l, doubtMap).length > 0).length;
  const wheelZoom = useRef(false);
  function changeZoom(next: number, fromWheel = false) {
    wheelZoom.current = fromWheel;
    setZoom(next);
  }
  useScrollSync(listBox, scanBox, lines, page?.image.width ?? 1, together && mode === "side");
  // "The page and the scan": the active line on the scan level with its row of text, once the
  // list has scrolled the row into view. Always, also with "scroll together" off (the owner,
  // 15.12.2026: the line of the manuscript stays opposite its line in the editor).
  useEffect(() => {
    if (wheelZoom.current) { wheelZoom.current = false; return; }
    if (mode !== "side" || !active || !page) return;
    const t = setTimeout(() => alignScanToRow(listBox.current, scanBox.current, active, page.image.width), 60);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeId, mode, together, zoom]);
  const modelDiffers = lines.filter((l) => l.source === "engine" && l.engine_text && l.engine_text !== l.text).length;
  const pageNos = pages.map((p) => p.page);
  const pos = pageNos.indexOf(pageNo);
  const prevPage = pos > 0 ? pageNos[pos - 1] : null;
  const nextPage = pos >= 0 && pos < pageNos.length - 1 ? pageNos[pos + 1] : null;
  const label = manuscript.page_labels[String(pageNo)];
  const isTest = manuscript.split?.test.includes(pageNo) ?? false;
  const kinds = useMemo(() => columnKinds(lines), [lines]);
  // A page number or a heading off to one side is not a second column.
  const twoColumns = useMemo(() => hasTwoColumns(lines), [lines]);
  // Lines cut in pieces by a window in the writing (a gap inside the line).
  const windows = useMemo(() => (page ? windowGroups(lines, page.image.width) : []), [lines, page]);
  // Per page of the scan (a scan can hold two pages side by side, each with its own columns).
  const gaps = useMemo(() => (page ? columnGaps(lines, page.image.width) : []), [lines, page]);
  // Column headings ("right column", "left column") only where the page really has a gap between
  // two columns on three rows or more (15.12.2026: short lines of large words beside small text
  // were headed as columns), or where the person set a line's column by hand.
  const autoColumns = useMemo(() => !!page
    && pagesOfScan(lines).some((h) => isTwoColumns(h) && gutterX(h, page.image.width) !== null), [lines, page]);
  const realColumns = autoColumns || lines.some((l) => l.column === "R" || l.column === "L");
  const shownKinds = useMemo(() => new Map(lines.map((l) => [l.id, l.column ?? (autoColumns ? kinds.get(l.id) ?? "full" : "full")] as const)),
    [lines, autoColumns, kinds]);
  const gutter = gaps.length ? gaps[0].x : null;
  const gapOf = useMemo(() => {
    const m = new Map<string, number>();
    for (const g of gaps) for (const id of g.across) m.set(id, g.x);
    return m;
  }, [gaps]);
  const across = useMemo(() => [...gapOf.keys()], [gapOf]);
  /** An action the assistant suggested, run by the owner's press (the dialog asked first where
   *  it changes lines at once). Tools that need a click on the scan start on the line named. */
  const [queued, setQueued] = useState<{ a: AssistantAction; id: string } | null>(null);
  function doAssistantAction(a: AssistantAction) {
    const ids = a.lines.map((n) => lines[n - 1]?.id).filter((x): x is string => !!x);
    switch (a.action) {
      case "realign": setRealignAsk(true); return;
      case "order_columns": orderByColumns(); return;
      case "split_across": splitAcrossGutter(); return;
      case "merge_windows": {
        const mine = windows.filter((g) => g.some((id) => ids.includes(id)));
        if (!windows.length) { toast.show("לא מצאתי בעמוד שורה שנחתכה בחלון."); return; }
        mergeWindows(mine.length ? mine : windows);
        return;
      }
      case "read_sideways": void readSidewaysNow(); return;
      case "paste_page": setPasteOpen(true); return;
      case "recognize_again": void recognizeAgain(); return;
      case "order_lines": {
        const at = ids.length ? lines.findIndex((l) => l.id === ids[0]) : 0;
        startOrder(at > 0 ? lines[at - 1].id : null);
        toast.show("לחץ על השורות לפי סדר הקריאה הנכון. Ctrl+Z מבטל.", 7000);
        return;
      }
      case "delete_line": {
        if (!ids.length) { toast.show("העוזר לא ציין איזו שורה למחוק."); return; }
        const next = lines.filter((l) => !ids.includes(l.id));
        change(next);
        setActiveId(next[Math.min(lines.findIndex((l) => l.id === ids[0]), next.length - 1)]?.id ?? null);
        toast.show(ids.length === 1 ? "השורה נמחקה. Ctrl+Z מחזיר אותה." : `${ids.length} שורות נמחקו. Ctrl+Z מחזיר אותן.`, 6000);
        return;
      }
    }
    if (!ids.length) { toast.show("העוזר לא ציין שורה לפעולה הזו."); return; }
    pickLine(ids[0]);
    setQueued({ a, id: ids[0] });
  }
  useEffect(() => {
    if (!queued || active?.id !== queued.id) return;
    const { a } = queued;
    setQueued(null);
    switch (a.action) {
      case "merge": mergeNext(); break;
      case "split": startTool("split"); toast.show("לחץ בסריקה, על השורה המסומנת, במקום שבו לפצל אותה.", 7000); break;
      case "edit_box": case "reread_line": startBox(); break;
      case "add_line": startDrawing(); break;
      default: focusField();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queued, active?.id]);
  async function recognizeAgain() {
    try {
      if (!(await flush())) { toast.show("לא הצלחתי לשמור קודם את השינויים בעמוד. נסה שוב."); return; }
      toast.show("המנוע מזהה את העמוד מחדש… זה לוקח עד דקה.", 60000);
      const { job_id } = await recognizePage(slug, pageNo);
      await waitForJob(job_id);
      await reload();
      toast.show("הזיהוי הסתיים. אם כבר עבדת על העמוד, הוא נשאר כמו שהיה.", 7000);
    } catch (e) {
      toast.show(`הזיהוי נכשל: ${(e as Error).message}`, 7000);
    }
  }
  const activeWindow = windows.find((g) => g.includes(activeId ?? "")) ?? null;
  const windowHint = activeWindow && {
    numbers: activeWindow.map((id) => lines.findIndex((l) => l.id === id) + 1),
    onMerge: () => mergeWindows([activeWindow]),
  };
  const windowsBanner = windows.length > 0 && (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border border-accent bg-accent-tint px-3 py-2 text-[15px]" role="status">
      <span className="min-w-0 flex-[1_1_260px]">
        {windows.length === 1 ? "שורה אחת בעמוד הזה נחתכה לחלקים" : <><span className="num">{windows.length}</span> שורות בעמוד הזה נחתכו לחלקים</>}
        {" "}בגלל חלון בכתב (רווח באמצע השורה): שורות{" "}
        <span className="num">{windows.map((g) => g.map((id) => lines.findIndex((l) => l.id === id) + 1).join("+")).join(", ")}</span>.
      </span>
      <button className="btn" onClick={() => mergeWindows(windows)}><Combine {...ICON} /> {windows.length === 1 ? "אחד לשורה אחת" : "אחד כל אחת לשורה אחת"}</button>
    </div>
  );

  // Where the person is, for the phone's "proofreading" tab and the "continue" card.
  useEffect(() => {
    if (!page) return;
    try { localStorage.setItem(LAST_KEY, JSON.stringify({ slug, page: pageNo, name: manuscript.name ?? slug, line: idx >= 0 ? idx + 1 : undefined })); } catch { /* no storage */ }
  }, [slug, pageNo, manuscript.name, page, idx]);
  const saveText = { saved: "נשמר", pending: "יישמר בעוד רגע", saving: "שומר…", error: "לא נשמר" }[save.kind];
  const modeSwitch = (
    <div className="flex" role="group" aria-label="תצוגה">
      {(["strip", "side"] as Mode[]).map((m) => (
        <button key={m} className={`btn min-h-10 flex-1 ${mode === m ? "border-accent bg-accent-tint font-semibold" : ""} ${m === "strip" ? "rounded-e-none" : "rounded-s-none border-s-0"}`}
                aria-pressed={mode === m} onClick={() => switchMode(m)}
                title={m === "strip" ? "שורה אחת בכל פעם, השדה בתוך הסריקה" : "כל הסריקה מול רשימת השורות. כאן מוסיפים, מפצלים ומתאימים גבולות"}>
          {m === "strip" ? "שורה" : "הדף והסריקה"}
        </button>
      ))}
    </div>
  );
  const trainButton = (
    <TrainButton slug={slug} onOpenChange={(o) => { setTrainOpen(o); if (!o) focusField(); }}
                 onFinished={(t) => toast.show(t.job?.status === "done"
                   ? (t.job.result?.metrics?.promoted ? `האימון הסתיים: ${calibratedName(t.job.result.metrics.version)} טועה פחות והוחלפה לפעילה.` : "האימון הסתיים. הגרסה החדשה לא שיפרה, והקודמת נשארה.")
                   : "האימון נכשל. פתח את \"שפר את המודל\" לפרטים.", 8000)} />
  );
  const crumbs = (
    <>
      <Link href={`/m/${slug}`} className="font-medium text-ink">{manuscript.name ?? slug}</Link>
      <SaveBadge state={save} onRetry={() => { setSave({ kind: "pending" }); void doSave(); }} />
    </>
  );
  const fieldProps = {
    line: active!, index: idx, fieldRef: field, onText: editText, reading: !!active && reading.includes(active.id),
  };
  const actionProps = {
    line: active!, index: idx, total: lines.length, onMoveTo: (n: number) => active && moveLineTo(active.id, n),
    attach: active && active.region === "interlinear" ? {
      value: active.of ? lines.findIndex((l) => l.id === active.of) + 1 || null : null,
      set: (n: number | null) => attachTo(active.id, n),
    } : undefined,
    column: active ? { value: active.column ?? null, auto: (autoColumns ? kinds.get(active.id) : "full") ?? "full", set: (c: "R" | "L" | "full" | null) => setLineColumn(active.id, c) } : undefined,
    onApprove: approve, onUnsure: leaveUnsure, onPrev: () => go(idx - 1), onMissing: startDrawing, onDelete: remove,
    onMarkText: markText,
    onRegion: setRegion, onUndo: undo, onMergeNext: mergeNext, onMergePick: () => startTool("merge"),
    span: active ? {
      start: spanMarks.start?.page === pageNo && spanMarks.start?.line === active.id,
      end: spanMarks.end?.page === pageNo && spanMarks.end?.line === active.id,
      mark: markSpan,
    } : undefined,
    onSplit: () => startTool("split"), onBox: startBox, onOrder: () => startOrder(active?.id ?? null), windowHint,
    // Select the word now (not a frame later), so the first key typed already replaces it.
    onPickWord: (span: [number, number]) => { field.current?.focus({ preventScroll: true }); field.current?.setSelectionRange(span[0], span[1]); },
    onAddWord: (word: string) => { void addWord(word); },
    onAi: (sug: AiSuggestion, take: boolean) => { void decideAi(sug, take); }, aiBusy,
    // A suggestion taken: the word is replaced (Ctrl+Z brings it back), and the field keeps the focus.
    onReplaceWord: (span: [number, number], text: string) => {
      if (!active) return;
      const t = active.text;
      editText(t.slice(0, span[0]) + text + t.slice(span[1]));
      requestAnimationFrame(() => { field.current?.focus({ preventScroll: true }); field.current?.setSelectionRange(span[0], span[0] + text.length); });
    },
  };
  const pageTools = page && (
    <PageTools pending={pending.length} doubt={pendingDoubt} confirm={confirmPage}
               onAsk={() => setConfirmPage(true)} onCancel={() => setConfirmPage(false)}
               onApprove={approvePage} onNextDoubt={nextDoubt} onOrder={() => startOrder(active?.id ?? null)}
               onRealign={manuscript.has_transcription ? () => setRealignAsk(true) : undefined}
               onPaste={() => setPasteOpen(true)}
               layoutChecked={!!page.layout_checked} onLayoutChecked={setLayoutChecked} />
  );
  // The toolbox (a computer): every tool in one column beside the work, and in "the page and
  // the scan" each line faces its own writing. The whole scan comes back for the tools that
  // work on it (drawing, splitting, a line's bounds, ordering) or when asked for.
  const wide = useToolbox();
  const bars = useBars();
  // On a computer and on a phone there is one way to proofread, "the page and the scan", in its
  // two views (page facing page, line facing line), switched in one place (the owner, 15.12.2026
  // on a computer: "all this doubling of the page and the scan and line facing line"; 19.12.2026:
  // the phone too, and so the Android app). The one-line view is left only between the two
  // (a narrow laptop, a tablet on its side), where neither switch is shown.
  // 23.12.2026: also between the two (a window narrower than 1280, a laptop with a scaled screen):
  // the owner saw the old "line" view come back there and asked for the design as it is now.
  const oneView = true;
  useEffect(() => { if (mode !== "side") setMode("side"); }, [mode]);

  const { scan: scanImg, src: shownSrc } = useScan(scanSrc, view === "original" ? lightImageUrl(slug, pageNo, manuscript.numbering) : null, page?.image ?? null);
  // What can wait asks the engine only once the scan is here (22.12.2026): the kept guess of the
  // writer; the manuscript's pages again, when this screen was brought ahead; and the pages beside
  // this one (screen, text, the light copy of the scan), so that moving to them does not wait.
  const scanHere = scanImg !== null;
  const ahead = useAhead();
  useEffect(() => {
    if (!scanHere) return;
    let alive = true;
    const t = setTimeout(async () => {
      if (!pageWriters[String(pageNo)] && !manuscript.writer && !guessW) void askGuess(false);
      const saving = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection?.saveData;
      for (const n of saving ? [] : [nextPage, prevPage]) {
        if (n === null || !alive) continue;
        ahead(`/m/${slug}/p/${n}`);
        if (view === "original") new Image().src = lightImageUrl(slug, n, manuscript.numbering);
        await bringPage({ slug, page: n, numbering: manuscript.numbering });
      }
      if (alive && !saving) ahead(`/m/${slug}`);
      if (alive && (openedBefore || broughtBefore(`/m/${slug}/p/${pageNo}`, 0))) {
        try {
          const [ms, list] = await Promise.all([getManuscript(slug), getPages(slug)]);
          if (alive) { setPages(list.filter((p) => p.recognized)); setPageWriters(ms.page_writers ?? {}); setSpanMarks(ms.transcription_marks ?? {}); }
        } catch { /* as sent */ }
      }
      openedBefore = true;
    }, 300);
    return () => { alive = false; clearTimeout(t); };
  }, [scanHere, pageNo]); // eslint-disable-line react-hooks/exhaustive-deps
  // "The page and the scan" opens as the whole page beside the whole scan (what its name says).
  // "Line facing line" is a choice beside it, remembered. A new key, so the old default (line
  // facing line, 13.12) does not stay with people who never chose it.
  // On a phone nothing changed: a card for each line stays the first view there (13.12).
  const [sideView, setSideView] = useState<"page" | "lines" | null>(null);
  useEffect(() => { try { const v = localStorage.getItem("maatik-side-view"); if (v === "page" || v === "lines") setSideView(v); } catch { /* no storage */ } }, []);
  const changeFullScan = (on: boolean) => { setSideView(on ? "page" : "lines"); try { localStorage.setItem("maatik-side-view", on ? "page" : "lines"); } catch { /* */ } };
  const changeOrder = (on: boolean) => { setShowOrder(on); try { localStorage.setItem("maatik-show-order", on ? "1" : "0"); } catch { /* no storage */ } };
  const changeOrdSize = (v: "s" | "m" | "l") => { setOrdSize(v); try { localStorage.setItem("maatik-ord-size", v); } catch { /* no storage */ } };
  const scanWork = drawing !== null || tool === "split" || tool === "order" || !!boxEdit;
  const fullScan = sideView ? sideView === "page" : !bars;
  const facing = mode === "side" && !fullScan && !scanWork;
  // Page facing page on a phone (the owner, 23.12.2026: "it means nothing in the app now": the
  // scan's box was filled by its own controls and the notice, and no scan was left). One screen that
  // does not scroll: the scan above, the transcription below, each scrolling in its own half and
  // taking the other with it. While something is done on the scan itself it has the whole screen.
  const split = bars && mode === "side" && !facing;
  const scanAlone = split && scanWork && tool !== "order";
  // The two ways to see "the page and the scan": in the top bar, which is always in sight; on a
  // phone in its ⋮ (the owner, 23.12.2026: "why must I go all the way up to switch between them").
  const viewButtons = (
    <div className="flex" role="group" aria-label="תצוגת הדף והסריקה">
      {([[true, "עמוד מול עמוד", "כל הסריקה מול כל התעתוק"], [false, "שורה מול שורה", "כל שורה: החיתוך שלה מהסריקה והטקסט שלה צמודים"]] as const).map(([on, label, hint]) => (
        <button key={label} type="button" title={hint} data-close aria-pressed={fullScan === on} onClick={() => changeFullScan(on)} disabled={scanWork && !on}
                className={`btn min-h-9 px-3 text-[15px] ${fullScan === on ? "border-accent bg-accent-tint font-semibold" : ""} ${on ? "rounded-e-none" : "rounded-s-none border-s-0"}`}>
          {label}
        </button>
      ))}
    </div>
  );
  const T = { size: 18, strokeWidth: 1.5, "aria-hidden": true } as const;
  const aiTools: Tool[] = signedIn ? [
    { id: "ai-review", label: "בדיקת AI לעמוד", short: "בדיקת AI", icon: <ScanSearch {...T} />, onClick: () => setReviewOpen(true),
      hint: "Claude בודק כל שורה מול הסריקה ומביא טבלת תיקונים. תיקון ברור (רווח, גרשיים) נכנס לבד, השאר הצעות לאישור. כ-15 סנט לעמוד." },
    { id: "ai-ask", label: "שאל את העוזר", short: "העוזר", icon: <Sparkles {...T} />, onClick: () => setAssistantOpen(true),
      hint: "Claude מסתכל על העמוד ועל קובץ התעתוק, מסביר מה הבעיה ומציע פעולות שמבצעים בלחיצה." },
  ] : [];
  const toolGroups: ToolGroup[] = [
    { title: "השורה", tools: active ? [
      { id: "draw", label: "צייר שורה", icon: <Plus {...T} />, onClick: startDrawing, on: drawing !== null,
        hint: "שורה שהמנוע לא מצא: לוחצים על הסריקה בתחילת השורה ובסופה, והיא נקראת מיד." },
      { id: "split", label: "פצל שורה", icon: <Scissors {...T} />, onClick: () => (tool === "split" ? setTool(null) : startTool("split")), on: tool === "split",
        hint: "שורה שהן בעצם שתיים: לוחצים על הסריקה במקום שבו השנייה מתחילה." },
      { id: "merge-next", label: "אחד עם הבאה", short: "אחד", icon: <Combine {...T} />, onClick: mergeNext, disabled: idx >= lines.length - 1,
        hint: "מחבר את השורה הזו עם השורה שאחריה לשורה אחת." },
      { id: "merge", label: "אחד עם שורה שאבחר", icon: <Combine {...T} />, onClick: () => (tool === "merge" ? setTool(null) : startTool("merge")), on: tool === "merge",
        hint: "מחבר את השורה הזו עם שורה אחרת: לוחצים על השורה השנייה." },
      { id: "box", label: "גבולות השורה", icon: <Crop {...T} />, onClick: startBox, on: !!boxEdit,
        hint: "המנוע חתך את השורה קצר או ארוך מדי: מזיזים את הקצוות, והמנוע קורא אותה מחדש." },
      { id: "unsure", label: "קריאה מסופקת", icon: <CircleHelp {...T} />, onClick: leaveUnsure,
        hint: "השורה קשה לקריאה: נשארת לא מאושרת, לא נכנסת לאימון, ועוברים הלאה (Alt+2)." },
      { id: "erased", label: "סמן מחיקה", icon: <Strikethrough {...T} />, onClick: () => markText("erased"),
        hint: "מילה שהכותב מחק או קשקש עליה: מסמנים אותה בשדה (או שמים את הסמן בתוכה), ולוחצים. בין מילים: מחיקה שאי אפשר לקרוא (Alt+5)." },
      { id: "hole", label: "סמן חור", icon: <CircleDashed {...T} />, onClick: () => markText("hole"),
        hint: "חור או קרע בנייר: מסמנים את מה שהושלם שם, או שמים את הסמן במקום שבו חסרות אותיות, ולוחצים (Alt+6)." },
      { id: "delete", label: "מחק שורה", icon: <Trash2 {...T} />, onClick: remove, danger: true,
        hint: "שורה שאינה שורה (כתם, קישוט). Ctrl+Z מחזיר אותה." },
    ] : [
      { id: "draw", label: "צייר שורה", icon: <Plus {...T} />, onClick: startDrawing, on: drawing !== null,
        hint: "שורה שהמנוע לא מצא: לוחצים על הסריקה בתחילת השורה ובסופה, והיא נקראת מיד." },
    ] },
    { title: "בדיקה", tools: [
      { id: "doubt", label: "למילה המסופקת הבאה", short: "מילה מסופקת", icon: <SkipBack {...T} />, onClick: nextDoubt, disabled: pendingDoubt === 0, badge: pendingDoubt,
        hint: "קופץ לשורה הבאה שיש בה מילה שהמנוע לא בטוח בה (Alt+3)." },
      { id: "model", label: "מה המודל קרא", icon: <Eye {...T} />, onClick: () => changeShowModel(!showModel), on: showModel, badge: modelDiffers,
        hint: "מציג מתחת לכל שורה מה המודל קרא בעצמו, לפני ההגהה והתעתוק." },
    ] },
    { title: "העמוד", tools: [
      { id: "all", label: "אשר את כל העמוד", short: "אשר את העמוד", icon: <CheckCheck {...T} />, onClick: () => setConfirmPage(true), disabled: pending.length === 0, badge: pending.length,
        hint: "מאשר בבת אחת את כל השורות שעוד לא אושרו בעמוד (אחרי אישור נוסף)." },
      { id: "sure", label: "השורות שהמודל בטוח בהן", icon: <ListChecks {...T} />, onClick: () => { startPicking(sureIds); }, disabled: sureIds.length === 0, badge: sureIds.length,
        hint: "בוחר את השורות שהמנוע קרא בלי אף מילה מסופקת (הבדיקה כוללת את המילון), לעיון ולאישור בבת אחת. Ctrl+Z מבטל." },
      { id: "pick", label: "בחר שורות ואשר", icon: <ListChecks {...T} />, onClick: () => { startPicking(likelyIds); }, disabled: pending.length === 0,
        hint: "מסמנים כמה שורות ומאשרים אותן יחד. השורות ש\"כנראה נכונות\" כבר מסומנות." },
      ...(manuscript.has_transcription ? [{ id: "realign", label: "שבץ את התעתוק מחדש", icon: <ListOrdered {...T} />, onClick: () => setRealignAsk(true),
        hint: "מחלק מחדש את קובץ התעתוק בין השורות של העמוד, לפי מה שהמנוע קרא." }] : []),
      { id: "order", label: "סדר את השורות", short: "סדר", icon: <ListOrdered {...T} />, onClick: () => startOrder(active?.id ?? null), on: tool === "order",
        hint: "השורות לא בסדר הקריאה: מהשורה הנוכחית, לוחצים על הבאות לפי הסדר הנכון (את נקודת ההתחלה אפשר לשנות בסרגל)." },
    { id: "writer", label: pageWriter ?? manuscript.writer ? `כותב העמוד: ${pageWriter ?? manuscript.writer}`
        : guessW?.writer ? `כותב משוער: ${guessW.writer}` : "כותב העמוד: לא ידוע", icon: <PenLine {...T} />,
      onClick: () => { setWriterDraft(pageWriter ?? manuscript.writer ?? guessW?.writer ?? ""); setWriterOpen(true); void askGuess(true); },
      hint: "מי כתב את העמוד הזה. כשבכתב היד יש כמה כותבים (אגרות, מסמכים), קובעים לכל עמוד. ממנו המודל לומד לזהות כותבים." },
      { id: "search", label: "חיפוש והחלפה", icon: <Search {...T} />, onClick: openSearch,
        hint: "מחפשים מילה בכל כתב היד ומחליפים אותה (Alt+F)." },
      ...(mode === "side" ? [{ id: "fullscan", label: fullScan ? "שורה מול שורה" : "עמוד מול עמוד", icon: <FileText {...T} />, onClick: () => changeFullScan(!fullScan),
        hint: fullScan ? "כל שורה: החיתוך שלה מהסריקה והטקסט שלה צמודים." : "כל הסריקה מול כל התעתוק. חוזרת לבד כשמציירים, מפצלים או מסדרים." }] : []),
    ] },
  ];
  const moreTools: Tool[] = [
    { id: "paste", label: "הדבק תעתוק לעמוד", icon: <ClipboardPaste {...T} />, onClick: () => setPasteOpen(true), hint: "מדביקים את התעתוק של העמוד הזה, והוא מתחלק בין השורות." },
    { id: "sideways", label: sidewaysBusy ? "קורא כתב לרוחב…" : "קרא כתב לרוחב", icon: <ScanLine {...T} />, onClick: readSidewaysNow, disabled: sidewaysBusy, hint: "כתב בשוליים שנכתב לאורך העמוד ונשאר ככתמים." },
    ...(twoColumns || gutter !== null ? [{ id: "cols", label: "סדר לפי הטורים", icon: <ListOrdered {...T} />, onClick: orderByColumns, hint: "מסדר את השורות: הטור הימני ואחריו השמאלי." }] : []),
    ...(across.length ? [{ id: "across", label: `פצל שורות שחוצות טורים (${across.length})`, icon: <Scissors {...T} />, onClick: splitAcrossGutter, hint: "שורות שנקראו כשורה אחת מעל שני טורים." }] : []),
    ...(active ? [
      { id: "span-start", label: actionProps.span?.start ? "בטל: התעתוק מתחיל כאן" : "התעתוק מתחיל בשורה הזו", icon: <FileText {...T} />, onClick: () => actionProps.span?.mark("start", !actionProps.span.start), hint: "השורות שלפניה לא יקבלו טקסט מהתעתוק." },
      { id: "span-end", label: actionProps.span?.end ? "בטל: התעתוק נגמר כאן" : "התעתוק נגמר בשורה הזו", icon: <FileText {...T} />, onClick: () => actionProps.span?.mark("end", !actionProps.span.end), hint: "השורות שאחריה לא יקבלו טקסט מהתעתוק." },
    ] : []),
    ...(canRunCostly(user?.role) ? [{ id: "doubt-run", label: doubtBusy ? "מסמן מילים מסופקות…" : "סמן מילים מסופקות בעמוד", icon: <CircleHelp {...T} />,
      onClick: () => void askPageDoubt(), disabled: doubtBusy,
      hint: "מנהל בלבד. המנוע מסמן מילים שכנראה נקראו לא נכון (באדום) ומילים שכדאי לבדוק (בצהוב). לא רץ לבד אחרי קריאה; קודם מוצגת העלות." }] : []),
    { id: "marks", label: "סימונים על הסריקה", icon: <Eye {...T} />, onClick: () => changeMarks(!showMarks), on: showMarks, hint: "מסגרות השורות וקווי הספק על הסריקה." },
    ...(split ? [
      { id: "ord", label: "מספרי שורות על הסריקה", icon: <ListOrdered {...T} />, onClick: () => changeOrder(!showOrder), on: showOrder, hint: "המספר של כל שורה, לידה על הסריקה." },
      ...(showOrder ? [{ id: "ord-size", label: `גודל המספרים: ${{ s: "קטן", m: "בינוני", l: "גדול" }[ordSize]}`, icon: <ZoomIn {...T} />, onClick: () => changeOrdSize(({ s: "m", m: "l", l: "s" } as const)[ordSize]), hint: "קטן, בינוני, גדול." }] : []),
    ] : []),
    { id: "layout", label: page?.layout_checked ? "השורות מזוהות נכון ✓" : "סמן: השורות מזוהות נכון", icon: <Check {...T} />, onClick: () => setLayoutChecked(!page?.layout_checked), hint: "עמודים כאלה מלמדים את מודל זיהוי השורות." },
    { id: "undo", label: "בטל את הפעולה האחרונה", icon: <Undo2 {...T} />, onClick: undo, hint: "Ctrl+Z" },
    { id: "export", label: "ייצוא…", icon: <Download {...T} />, onClick: () => setExportOpen(true), hint: "ייצוא עמוד זה בלבד, כל עמוד בקובץ נפרד (ZIP), כל כתב היד, או קריאת המודל." },
    { id: "keys", label: "קיצורי מקלדת", icon: <Keyboard {...T} />, onClick: () => setKeysOpen(true), hint: "כל הקיצורים במקום אחד (גם המקש ?)." },
  ];
  // The view switch is in sight beside the text, so the strip leaves it out.
  // One row: the AI tools, the line tools of almost every page, the next doubt and approving the
  // page; the rest under "more tools" (the owner, 15.12.2026). The view switch is in the top bar.
  const MAIN = [["draw", "split", "merge-next", "box", "order", "delete"], ["doubt", "all"]];
  const everyTool = toolGroups.flatMap((g) => g.tools).filter((t) => t.id !== "fullscan");
  const stripMain = MAIN.map((ids) => ids.map((id) => everyTool.find((t) => t.id === id)).filter((t): t is Tool => !!t));
  const stripMore = [...everyTool.filter((t) => !MAIN.flat().includes(t.id)), ...moreTools];
  const toolbox = wide && page && <ToolStrip ai={aiTools} main={stripMain} more={stripMore} />;
  // On a phone the same tools in one row above the proofreading bar (in the page view, where
  // there is no such bar, right above the bottom bar).
  // The view switch is in the ⋮ of the top bar and only there.
  const beltGroups = toolGroups.map((g) => ({ ...g, tools: g.tools.filter((t) => t.id !== "fullscan") }));
  const belt = bars && page && <ToolBelt ai={aiTools} groups={beltGroups} more={moreTools} low={mode === "side" || !active} />;

  const placementText = (
    <>
      ב-<span className="num">{suspectIds.length}</span> מתוך <span className="num">{mainCount}</span> שורות התעתוק לא מתאים למה שהמודל קרא
      (שורות <span className="num">{suspectIds.map((id) => lines.findIndex((l) => l.id === id) + 1).join(", ")}</span>).
      זו לא טעות בשורה אחת: כנראה החלוקה של התעתוק לשורות או לעמודים לא מתאימה לעמוד. אל תאשר שורות לפני שזה מסודר.
    </>
  );
  const placementActions = (
    <span className="flex flex-wrap gap-x-4 gap-y-1">
      {manuscript.has_transcription && <button className="link font-medium" onClick={() => setRealignAsk(true)}>שבץ מחדש את התעתוק</button>}
      <button className="link" onClick={() => pickLine(suspectIds[0])}>לשורה הראשונה</button>
      {signedIn && <button className="link" onClick={() => setAssistantOpen(true)}>שאל את העוזר למה</button>}
    </span>
  );
  const toolBanners = (
    <>
      {placementOff && !tool && !realignAsk && !scanAlone && (
        bars ? (
          // On a phone one row; what it means and what to do open on a tap: it took the whole screen
          // (the owner, 23.12.2026).
          <details className="border-2 border-danger bg-[rgba(155,44,31,0.07)] px-2.5 text-[15px]" role="alert">
            <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 font-semibold text-danger [&::-webkit-details-marker]:hidden">
              <span className="min-w-0 flex-1">התעתוק זז: <span className="num">{suspectIds.length}</span> שורות לא מתאימות</span>
              <span className="link font-medium">מה לעשות</span>
            </summary>
            <span className="grid gap-1.5 pb-2.5"><span>{placementText}</span>{placementActions}</span>
          </details>
        ) : (
        <div className="m-0 grid gap-1.5 border-2 border-danger bg-[rgba(155,44,31,0.07)] px-3 py-2.5 text-[15px]" role="alert">
          <strong className="text-[16.5px] text-danger">השיבוץ של התעתוק בעמוד הזה זז</strong>
          <span>{placementText}</span>
          {placementActions}
        </div>
        )
      )}
      {realignAsk && !tool && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border border-accent bg-accent-tint px-3 py-2 text-[15px]" role="status">
          <span className="min-w-0 flex-[1_1_260px]">
            {realignAsk === "added"
              ? <>נוספה שורה, והתעתוק שהועלה שובץ בעמוד לפני שהיא הייתה, ולכן הטקסט שלה כנראה נמצא בשורות שמסביב. לשבץ אותו מחדש עכשיו? הטקסט בשורות העמוד הזה יוחלף (Ctrl+Z מחזיר).</>
              : <>{placed.length > 0 ? "הסדר נשמר. " : ""}התעתוק שהועלה שובץ בשורות לפי הסדר הקודם שלהן, ולכן כשמשנים את הסדר הטקסטים עוברים יחד עם השורות.
            לשבץ אותו מחדש לפי הסדר של עכשיו? הטקסט בשורות העמוד הזה יוחלף (Ctrl+Z מחזיר).</>}
          </span>
          <button className="btn btn-primary" onClick={realign} disabled={realignBusy}><ListOrdered {...ICON} /> {realignBusy ? "משבץ…" : "שבץ את התעתוק מחדש"}</button>
          <button className="link" onClick={() => setRealignAsk(false)} disabled={realignBusy}>לא צריך</button>
        </div>
      )}
      {tool === "order" && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border border-accent bg-accent-tint px-3 py-2 text-[15px]" role="status">
          <span className="min-w-0 flex-[1_1_260px]">
            <b className="font-semibold">סידור השורות:</b>{" "}
            {placed.length === 0
              ? <>לחץ, בסריקה או ברשימה, על השורה שבאה אחרי שורה{" "}
                  <input type="number" min={0} max={lines.length} aria-label="מתחילים אחרי שורה (סרגל)"
                         title="מאיזו שורה מתחילים: הלחיצה הבאה תהיה השורה שאחריה (0: מתחילת העמוד)"
                         className="num w-14 border border-line bg-surface px-1 py-0.5 text-[14px]"
                         value={lines.findIndex((l) => l.id === orderFrom) + 1}
                         onChange={(e) => { const n = Number(e.target.value); if (Number.isInteger(n) && n >= 0 && n <= lines.length) setOrderFrom(n === 0 ? null : lines[n - 1].id); }}
                         onKeyDown={(e) => e.stopPropagation()} />
                  , ואחריה על הבאה. (0: מתחילת העמוד.)</>
              : <>לחץ, בסריקה או ברשימה, על השורה שבאה אחרי שורה <span className="num">{lines.findIndex((l) => l.id === placed[placed.length - 1]) + 1}</span>, ואחריה על הבאה.</>}
            {placed.length > 0 && <> סודרו <span className="num">{placed.length}</span>.</>}
            {" "}שורות שלא תלחץ עליהן יבואו אחרי, באותו סדר.
          </span>
          <button className="btn btn-primary" onClick={finishOrder}><Check {...ICON} /> סיום</button>
          <button className="link" onClick={undo} disabled={placed.length === 0}>בטל לחיצה</button>
        </div>
      )}
      {tool && tool !== "order" && (
        <div className="flex flex-wrap items-center gap-3 border border-accent bg-accent-tint px-3 py-2 text-[15px]" role="status">
          <span>{tool === "merge"
            ? "לחץ על השורה שצריך לאחד עם השורה המסומנת, בסריקה או ברשימה."
            : "לחץ בסריקה על המקום בשורה המסומנת שבו צריך לחתוך אותה."}</span>
          <button className="link" onClick={() => setTool(null)}>ביטול</button>
        </div>
      )}
      {boxEdit && (
        <div className="flex flex-wrap items-center gap-3 border border-accent bg-accent-tint px-3 py-2 text-[15px]" role="status">
          <span className="min-w-0 flex-[1_1_260px]">
            {boxBusy ? (boxEdit.kind === "line" ? "חותך את השורה מחדש וקורא אותה עם המודל של כתב היד…" : "עוטף את המסגרת לפי הכתב וקורא את השורה עם המודל של כתב היד…")
              : boxEdit.kind === "line"
                ? "גרור את קצה קו הכתיבה (העיגול בתחילת השורה או בסופה) עד אחרי המילה שחסרה. כשתשמור, המנוע יחתוך את השורה מחדש סביב הקו, כמו שהוא מוצא שורות, בלי לעלות על השורות שמעל ומתחת."
              : boxEdit.draw === "add"
                ? "צייר עם העכבר (או באצבע) לולאה סביב המילה שחסרה: התחל בתוך השורה, הקף את המילה וחזור. השטח שציירת מתווסף לשורה, וכשתשמור הכל ייעטף לפי הכתב. אפשר לצייר כמה תוספות."
                : boxEdit.draw === "remove"
                ? "צייר לולאה סביב החלק שלא שייך לשורה, למשל מה שנכנס מהשורה שמעל או מתחת. הוא יוצא מהשורה, והשאר נשאר כמו שהוא."
                : "המסגרת נטויה לפי השורה. גרור את הקצוות או הפינות כך שכל השורה בתוכה; כל פינה זזה לבד. כשתשמור, המסגרת תיעטף לפי הכתב שבתוכה. מילה שנשארה בחוץ? \"צייר תוספת\". נכנס חלק משורה אחרת? \"צייר הסרה\". החצים מזיזים קצה שנבחר."}
          </span>
          {boxEdit.kind === "line" ? (
            <button className="btn" onClick={() => setBoxEdit((x) => (x ? { ...x, kind: "frame" } : x))} disabled={boxBusy}><Crop {...ICON} /> עריכה ידנית של המסגרת</button>
          ) : (
            <>
              {boxEdit.blStart && <button className="btn" onClick={() => setBoxEdit((x) => (x ? { ...x, kind: "line", outline: undefined, draw: undefined } : x))} disabled={boxBusy}>הזזת קצה השורה</button>}
              <button className="btn" aria-pressed={boxEdit.draw === "add"} onClick={() => startDrawArea("add")} disabled={boxBusy}><PenLine {...ICON} /> צייר תוספת</button>
              <button className="btn" aria-pressed={boxEdit.draw === "remove"} onClick={() => startDrawArea("remove")} disabled={boxBusy}><Eraser {...ICON} /> צייר הסרה</button>
            </>
          )}
          {boxEdit.kind === "frame" && boxEdit.outline && (
            <button className="btn" onClick={() => setBoxEdit((x) => (x ? { ...x, outline: undefined, draw: undefined } : x))} disabled={boxBusy}>
              <Undo2 {...ICON} /> בטל את הציור
            </button>
          )}
          <button className="btn btn-primary" onClick={saveBox} disabled={boxBusy || (boxEdit.kind === "line" && !boxEdit.ends?.some(Boolean))}>
            <Check {...ICON} /> {boxBusy ? "קורא…" : boxEdit.kind === "line" ? "שמור, חתוך וקרא מחדש" : "שמור, עטוף לפי הכתב וקרא"}
          </button>
          <button className="link" onClick={() => setBoxEdit(null)} disabled={boxBusy}>ביטול</button>
        </div>
      )}
      {drawing && (
        <div className="flex flex-wrap items-center gap-3 border border-accent bg-accent-tint px-3 py-2 text-[15px]">
          <span>{drawing.length === 0 ? "לחץ על תחילת השורה החסרה, על קו הכתיבה." : "עכשיו לחץ על סוף השורה."}</span>
          <button className="link" onClick={() => setDrawing(null)}>ביטול</button>
        </div>
      )}
    </>
  );

  return (
    <DoubtContext.Provider value={doubtMap}>
    <div className={`flex flex-col max-lg:overflow-x-clip ${split ? "split-screen" : `min-h-dvh ${mode === "side" ? "lg:h-dvh" : ""}`}`}>
      <TopBar crumbs={crumbs} user={user} back={`/m/${slug}`}
              title={active ? `שורה ${idx + 1} מתוך ${lines.length}` : `עמוד ${pageNo}`}
              subtitle={`${manuscript.name ?? slug} · עמוד ${pageNo}${page ? ` · אושרו ${approved}` : ""} · ${saveText}`}
              icons={mode === "strip" && page ? <button type="button" className="mhead-btn" aria-label="הדף כולו" onClick={() => setPageSheet(true)}><FileText size={22} strokeWidth={1.5} aria-hidden="true" /></button> : null}
              menu={<>
                {bars ? viewButtons : !oneView && modeSwitch}
                <div className="grid grid-cols-2 gap-2">
                  {prevPage ? <Link href={`/m/${slug}/p/${prevPage}`} className="btn"><ChevronRight {...ICON} /> עמוד <span className="num">{prevPage}</span></Link> : <span className="btn opacity-40" aria-hidden>אין עמוד קודם</span>}
                  {nextPage ? <Link href={`/m/${slug}/p/${nextPage}`} className="btn">עמוד <span className="num">{nextPage}</span> <ChevronLeft {...ICON} /></Link> : <span className="btn opacity-40" aria-hidden>אין עמוד הבא</span>}
                </div>
                <button className="btn" onClick={openSearch}><Search {...ICON} /> חיפוש והחלפה</button>
                <button className="btn" data-close onClick={() => setExportOpen(true)}><Download {...ICON} /> ייצוא</button>
                {signedIn && page && <>
                  <button className="btn" data-close onClick={() => setReviewOpen(true)}><ScanSearch {...ICON} /> בדיקת AI לעמוד: טבלת תיקונים</button>
                  <button className="btn" data-close onClick={() => setAssistantOpen(true)}><Sparkles {...ICON} /> שאל את העוזר על העמוד</button>
                </>}
                {trainButton}
              </>}>
        {/* On a computer the two views of the page, from the first paint (no flash of the old
            "line" switch while the page loads); elsewhere the mode switch and the bar's icons. */}
        {bars ? viewButtons : <span className="wide-only">{viewButtons}</span>}
        {/* Between a phone and a wide computer the same two views (no old "line" mode). */}
        {!bars && <span className="wide-hide">{viewButtons}</span>}
        {/* With the toolbox beside the work these are in it; the bar keeps the view and training. */}
        <span className="wide-hide contents">
        <button className="btn btn-icon" onClick={openSearch} title="חיפוש והחלפה (Alt+F)" aria-label="חיפוש והחלפה"><Search {...ICON} /></button>
        <button className="btn btn-icon" onClick={() => setKeysOpen(true)} title="קיצורי מקלדת (?)" aria-label="קיצורי מקלדת"><Keyboard {...ICON} /></button>
        <button type="button" className="link inline-flex items-center gap-1" onClick={() => setExportOpen(true)} title="ייצוא עמוד זה, כל עמוד בקובץ נפרד או קריאת המודל"><Download {...ICON} /> ייצוא</button>
        {signedIn && page && <button className="btn btn-icon" onClick={() => setReviewOpen(true)} title="בדיקת AI לעמוד: טבלת תיקונים" aria-label="בדיקת AI לעמוד: טבלת תיקונים"><ScanSearch {...ICON} /></button>}
        </span>
        {trainButton}
      </TopBar>

      <div className="gutter flex flex-wrap items-center gap-x-5 gap-y-2 pb-1 pt-4 phone:hidden">
        <h1 className="m-0 flex items-baseline gap-2 font-text text-[26px] font-medium leading-8">
          עמוד <span className="num">{pageNo}</span>
          <span className="num font-ui text-[15px] font-normal text-muted">מתוך {pages.length}</span>
        </h1>
        {label && <bdi className="eyebrow">{label}</bdi>}
        {isTest && <span className="chip chip-test" title="עמוד בדיקה: לא נכנס לאימון, משמש למדידה">עמוד בדיקה</span>}
        <span className="inline-flex items-center">
          {prevPage ? <Link href={`/m/${slug}/p/${prevPage}`} className="btn btn-quiet btn-icon" aria-label="לעמוד הקודם" title="לעמוד הקודם"><ChevronRight {...ICON} /></Link>
                    : <span className="btn btn-quiet btn-icon opacity-30" aria-hidden><ChevronRight {...ICON} /></span>}
          {nextPage ? <Link href={`/m/${slug}/p/${nextPage}`} className="btn btn-quiet btn-icon" aria-label="לעמוד הבא" title="לעמוד הבא"><ChevronLeft {...ICON} /></Link>
                    : <span className="btn btn-quiet btn-icon opacity-30" aria-hidden><ChevronLeft {...ICON} /></span>}
        </span>
        <PageStrip slug={slug} pages={pages} current={pageNo} live={page ? { lines: lines.length, approved } : null} />
      </div>

      {toolbox}

      {save.kind === "error" && (
        <div className="gutter flex flex-wrap items-center gap-3 border-y border-danger bg-surface py-3" role="alert">
          <span className="text-danger">{save.message}</span>
          {save.conflict
            ? <button className="btn" onClick={() => { try { localStorage.removeItem(draftKey); } catch { /* */ } location.reload(); }}>טען את הגרסה השמורה (השינויים שלי יימחקו)</button>
            : <button className="btn" onClick={() => void doSave()}>נסה לשמור שוב</button>}
        </div>
      )}

      {loadError && <main className="gutter py-10"><p className="alert alert-danger">לא הצלחתי לטעון את העמוד: נסה לרענן את הדף בעוד דקה. <span className="eyebrow block" dir="auto">{loadError}</span></p></main>}
      {!page && !loadError && <main className="gutter py-10 text-muted">טוען את העמוד…</main>}

      {page && mode === "strip" && (
        <main className={`gutter grid flex-1 items-start gap-6 py-4 phone:gap-3 bars:pb-[160px] phone:pt-3 ${wide ? "grid-cols-[minmax(0,1fr)_380px]" : "lg:grid-cols-[minmax(0,1fr)_340px] xl:grid-cols-[minmax(0,1fr)_400px]"}`}>
          <section className="grid min-w-0 gap-4" aria-label="השורה">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              {active && (
                <span className="num text-[15px] text-muted phone:hidden">
                  שורה <b className="font-semibold text-ink">{idx + 1}</b> מתוך <b className="font-semibold text-ink">{lines.length}</b> · אושרו <b className="font-semibold text-ink">{approved}</b>
                </span>
              )}
              <LineBar lines={lines} activeId={activeId} onPick={pickLine} />
              <span className="flex-1 phone:hidden" />
              <span className="phone:hidden"><ViewSwitch view={view} onChange={changeView} /></span>
            </div>
            {toolBanners}
            {windowsBanner}
            {active ? (
              <>
                <StripScan img={scanImg} lines={lines} index={idx} onGo={go} marks={showMarks} onMarks={changeMarks}>
                  <LineField {...fieldProps} size={fsize} onSize={changeFsize} />
                </StripScan>
                <LineActions {...actionProps} fixedBar onNext={() => go(idx + 1)} slim={wide || bars}
                             mobileExtra={<ViewSwitch view={view} onChange={changeView} />} />
              </>
            ) : (
              <div className="grid justify-items-start gap-3 border border-line bg-surface p-5">
                <p className="m-0">המנוע לא מצא שורות בעמוד הזה.</p>
                <button className="btn" onClick={startDrawing}><Plus {...ICON} /> הוסף שורה בסריקה</button>
              </div>
            )}
          </section>
          {pageSheet && (
            <Sheet title={`הדף כולו · עמוד ${pageNo}`} onClose={() => setPageSheet(false)}>
              {pageTools}
              <div className="border border-line bg-paper" onClick={(e) => { if ((e.target as HTMLElement).closest("[data-pl]")) setPageSheet(false); }}>
                <PageText lines={lines} activeId={activeId} onPick={pickLine} />
              </div>
            </Sheet>
          )}
          <PagePanel tab={panelTab} onTab={setPanelTab} tools={wide ? (confirmPage ? pageTools : null) : pageTools} approved={approved} total={lines.length}
                     text={<PageText lines={lines} activeId={activeId} onPick={pickLine} />}
                     scan={<div className="flex h-[70dvh] min-h-[420px] flex-col">
                       <ScanView src={shownSrc} width={page.image.width} height={page.image.height} lines={lines}
                                 activeId={activeId} zoom={1} showOrder={showOrder} ordSize={ordSize} marks={showMarks} drawing={null}
                                 onPick={pickLine} onPoint={() => {}} />
                     </div>} />
          {belt}
        </main>
      )}

      {page && mode === "side" && (
        <main className={split ? "split-main" : `${facing ? "px-4 phone:px-2" : "gutter"} grid min-h-0 flex-1 ${facing ? "grid-cols-1" : "grid-cols-[minmax(0,1.85fr)_minmax(400px,1fr)]"} gap-7 py-4 max-lg:grid-cols-1 lg:grid-rows-[minmax(0,1fr)] bars:pb-[150px]`}>
          <section className={`flex min-h-0 min-w-0 flex-col ${split ? `split-scan gap-2 ${scanAlone ? "split-alone" : ""}` : "gap-3 max-lg:h-[48dvh]"} ${facing ? "hidden" : ""}`} aria-label="הסריקה">
            <div className="split-look flex flex-wrap items-center gap-x-3 gap-y-2">
              <ViewSwitch view={view} onChange={changeView} />
              <span className="flex-1" />
              {/* On a phone these are in the row of tools: here they left no room for the scan. */}
              {!split && <>
              <label className="inline-flex cursor-pointer items-center gap-2 text-[15px]">
                <input type="checkbox" className="h-[18px] w-[18px] accent-[var(--accent)]" checked={showOrder} onChange={(e) => changeOrder(e.target.checked)} />
                מספרי שורות
              </label>
              {showOrder && (
                <select className="border border-line bg-surface px-1.5 py-1 text-[14px]" value={ordSize} aria-label="גודל מספרי השורות"
                        onChange={(e) => changeOrdSize(e.target.value as "s" | "m" | "l")}>
                  <option value="s">קטנים</option>
                  <option value="m">בינוניים</option>
                  <option value="l">גדולים</option>
                </select>
              )}
              <label className="inline-flex cursor-pointer items-center gap-2 text-[15px]" title="המסגרות של השורות וסימוני הספק על הסריקה. כבוי: רואים את הכתב כמו שהוא, ורק השורה הנוכחית מסומנת בקו דק.">
                <input type="checkbox" className="h-[18px] w-[18px] accent-[var(--accent)]" checked={showMarks}
                       onChange={(e) => changeMarks(e.target.checked)} />
                סימונים על הסריקה
              </label>
              <label className="inline-flex cursor-pointer items-center gap-2 text-[15px] max-lg:hidden" title="גלילה בתעתוק מזיזה גם את הסריקה, ולהפך">
                <input type="checkbox" className="h-[18px] w-[18px] accent-[var(--accent)]" checked={together}
                       onChange={(e) => { setTogether(e.target.checked); try { localStorage.setItem("maatik-scroll-together", e.target.checked ? "1" : "0"); } catch { /* */ } }} />
                גלילה משותפת
              </label>
              </>}
              <span className="inline-flex items-center">
                <button className="btn btn-icon btn-quiet" onClick={() => changeZoom(Math.max(0.5, Math.round((zoom - 0.25) * 100) / 100))} aria-label="הקטן" disabled={zoom <= 0.5}><ZoomOut {...ICON} /></button>
                <button type="button" className="btn btn-quiet num eyebrow min-h-8 px-1.5 text-center" onClick={() => changeZoom(1)}
                        title="לחץ לאיפוס ל-100%. אפשר גם להגדיל ולהקטין בגלגלת העכבר ולגרור את הסריקה להזזה.">{Math.round(zoom * 100)}%</button>
                <button className="btn btn-icon btn-quiet" onClick={() => changeZoom(Math.min(4, Math.round((zoom + 0.25) * 100) / 100))} aria-label="הגדל" disabled={zoom >= 4}><ZoomIn {...ICON} /></button>
              </span>
            </div>
            {split ? scanWork && <div className="split-notes">{toolBanners}</div> : toolBanners}
            <ScanView src={shownSrc} width={page.image.width} height={page.image.height} lines={lines}
                      activeId={activeId} zoom={zoom} onZoom={changeZoom} showOrder={showOrder || tool === "order"} ordSize={ordSize} marks={showMarks} drawing={drawing ?? (tool === "split" ? [] : null)} frameRef={scanBox}
                      follow={false}
                      onPick={pickLine} onPoint={(pt) => (tool === "split" ? splitAt(pt) : addPoint(pt))}
                      box={boxEdit && boxEdit.id === activeId && boxEdit.kind === "frame" && !boxEdit.outline ? boxEdit.box : null}
                      baseline={boxEdit && boxEdit.id === activeId && boxEdit.kind === "line" ? boxEdit.bl ?? null : null}
                      onBaselineEnd={(which, to) => moveBaselineEnd(which, to)}
                      outline={boxEdit && boxEdit.id === activeId ? boxEdit.outline ?? null : null}
                      onLasso={boxEdit?.draw && !boxBusy ? addLoop : null}
                      onBox={(b) => setBoxEdit((x) => (x ? { ...x, box: b } : x))} />
          </section>

          <section className={`flex min-h-0 min-w-0 flex-col ${split ? `split-text gap-2 ${scanAlone ? "hidden" : ""}` : "gap-3"}`} aria-label="התעתוק">
            {/* One bar above the lines (the page's tools in one menu), so the text stays level with the scan. */}
            {!split && <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
              {/* The scan's look stays where it is in "page facing page" (on the scan's side, the
                  right), so nothing moves when the view changes (the owner, 15.12.2026). */}
              {facing && <ViewSwitch view={view} onChange={changeView} />}
              {!facing && <span className="subtitle">התעתוק</span>}
              {realColumns && <span className="eyebrow">שני טורים: ימין לפני שמאל</span>}
              <span className="flex-1" />
              {/* On a phone both are in the row of tools below, one tap away. */}
              {!wide && !bars && <>
              <label className="inline-flex cursor-pointer items-center gap-2 text-[15px]" title="מה המודל קרא בעצמו, לפני ההגהה והתעתוק">
                <input type="checkbox" className="h-[18px] w-[18px] accent-[var(--accent)]" checked={showModel} onChange={(e) => changeShowModel(e.target.checked)} />
                מה המודל קרא <span className="num eyebrow">({modelDiffers})</span>
              </label>
              <MoreMenu title="כלי העמוד" items={[
                { label: pendingDoubt > 0 ? `למילה המסופקת הבאה (${pendingDoubt} שורות)` : "למילה המסופקת הבאה", icon: <SkipBack {...ICON} />, onClick: nextDoubt, disabled: pendingDoubt === 0, hint: "Alt+3" },
                { label: `אשר את כל העמוד (${pending.length} שורות)`, icon: <CheckCheck {...ICON} />, onClick: () => setConfirmPage(true), disabled: pending.length === 0 },
                { label: "בחר שורות ואשר אותן יחד", icon: <ListChecks {...ICON} />, onClick: () => { startPicking([]); }, disabled: pending.length === 0 },
                ...(sureIds.length ? [{ label: `בחר את השורות שהמודל בטוח בהן (${sureIds.length})`, icon: <ListChecks {...ICON} />,
                  onClick: () => { startPicking(sureIds); }, hint: "בלי אף מילה מסופקת. נבחרות לעיון ולאישור יחד" }] : []),
                ...(likelyIds.length ? [{ label: `בחר את השורות ש"כנראה נכונות" (${likelyIds.length})`, icon: <ListChecks {...ICON} />,
                  onClick: () => { startPicking(likelyIds); }, hint: "שורות מהתעתוק שנמצאות בין שתי שורות ודאיות" }] : []),
                "sep",
                ...(signedIn ? [{ label: "בדיקת AI לעמוד: טבלת תיקונים", icon: <ScanSearch {...ICON} />, onClick: () => setReviewOpen(true),
                  hint: "Claude בודק כל שורה מול הסריקה; תיקונים ברורים נכנסים, השאר הצעות לאישור" }] : []),
                ...(signedIn ? [{ label: "שאל את העוזר על העמוד", icon: <Sparkles {...ICON} />, onClick: () => setAssistantOpen(true),
                  hint: "Claude מסתכל על העמוד ועל קובץ התעתוק, מסביר מה הבעיה ומציע פעולות שמבצעים בלחיצה." }, "sep" as const] : []),
                { label: "סדר את השורות", icon: <ListOrdered {...ICON} />, onClick: () => startOrder(active?.id ?? null), hint: "לוחצים על השורות לפי סדר הקריאה הנכון, מהשורה הנוכחית" },
                ...(twoColumns || gutter !== null ? [{ label: "סדר לפי הטורים: ימין ואחריו שמאל", icon: <ListOrdered {...ICON} />, onClick: orderByColumns }] : []),
                ...(across.length ? [{ label: `פצל את השורות שחוצות את הטורים (${across.length})`, icon: <Scissors {...ICON} />, onClick: splitAcrossGutter }] : []),
                ...(manuscript.has_transcription ? [{ label: "שבץ מחדש את התעתוק", icon: <ListOrdered {...ICON} />, onClick: () => setRealignAsk(true) }] : []),
                { label: "הדבק תעתוק לעמוד", icon: <ClipboardPaste {...ICON} />, onClick: () => setPasteOpen(true) },
                { label: sidewaysBusy ? "קורא כתב לרוחב…" : "קרא כתב שכתוב לרוחב (בשוליים)", icon: <ScanLine {...ICON} />, onClick: readSidewaysNow, disabled: sidewaysBusy,
                  hint: "כשהכתב בשוליים נכתב לאורך העמוד ונשאר ככתמים" },
                "sep",
                { label: page.layout_checked ? "✓ השורות בעמוד מזוהות נכון" : "סמן: השורות בעמוד מזוהות נכון", icon: <Check {...ICON} />,
                  onClick: () => setLayoutChecked(!page.layout_checked), hint: "עמודים כאלה ילמדו את מודל זיהוי השורות" },
              ]} />
              </>}
            </div>}
            {facing && toolBanners}
            <div className={split ? "split-notes" : "contents"}>
            {split && !scanWork && toolBanners}
            {windows.length > 0 && (
              <p className="m-0 text-[15px] text-muted">
                שורות <span className="num">{windows.map((g) => g.map((id) => lines.findIndex((l) => l.id === id) + 1).join("+")).join(", ")}</span> נחתכו בגלל חלון בכתב.{" "}
                <button className="link" onClick={() => mergeWindows(windows)}>{windows.length === 1 ? "אחד לשורה אחת" : "אחד כל אחת לשורה אחת"}</button>
              </p>
            )}
            {!placementOff && suspectIds.length > 0 && (
              <p className="m-0 border border-[rgba(155,44,31,0.45)] bg-[rgba(155,44,31,0.07)] px-3 py-2 text-[15px]" role="status">
                <strong>שיבוץ חשוד:</strong>{" "}
                {suspectIds.length === 1 ? "בשורה" : "בשורות"}{" "}
                <span className="num">{suspectIds.map((id) => lines.findIndex((l) => l.id === id) + 1).join(", ")}</span>{" "}
                הטקסט רחוק מאוד ממה שהמודל קרא באותה שורה. כנראה נכנס אליה טקסט של שורה אחרת. כדאי לבדוק לפני אישור.{" "}
                <button className="link" onClick={() => pickLine(suspectIds[0])}>לשורה הראשונה</button>
              </p>
            )}
            {across.length > 0 && (
              <p className="m-0 text-[15px] text-muted">
                {across.length === 1 ? "שורה" : "שורות"} <span className="num">{across.map((id) => lines.findIndex((l) => l.id === id) + 1).join(", ")}</span>{" "}
                {across.length === 1 ? "חוצה" : "חוצות"} את הרווח בין שני הטורים (נקראו כשורה אחת).{" "}
                <button className="link" onClick={splitAcrossGutter}>{across.length === 1 ? "פצל אותה" : "פצל את כולן"}</button>
              </p>
            )}
            {confirmPage && pageTools}
            {picking && (
              <div className="sticky top-0 z-[2] flex flex-wrap items-center gap-2 border border-accent bg-accent-tint px-3 py-2" role="region" aria-label="בחירת שורות לאישור">
                <span className="font-medium">נבחרו <span className="num">{picked.size}</span> שורות</span>
                <span className="eyebrow">לחיצה מסמנת שורה. Shift ולחיצה מסמנים את כל השורות שביניהן.</span>
                <span className="flex-1" />
                {sureIds.length > 0 && <button className="btn" onClick={() => setPicked(new Set(sureIds))}>בחר את הבטוחות · <span className="num">{sureIds.length}</span></button>}
                {likelyIds.length > 0 && <button className="btn" onClick={() => setPicked(new Set(likelyIds))}>בחר את "כנראה נכון" · <span className="num">{likelyIds.length}</span></button>}
                <button className="btn" onClick={() => setPicked(new Set(lines.filter((l) => l.status !== "approved" && l.text.trim()).map((l) => l.id)))}>בחר את כל הממתינות</button>
                <button className="btn btn-primary" onClick={approvePicked} disabled={picked.size === 0}><CheckCheck {...ICON} /> אשר <span className="num">{picked.size}</span> שורות</button>
                <button className="btn" onClick={stopPicking}>ביטול</button>
              </div>
            )}
            </div>
            <LineList inner={split} lines={lines} kinds={shownKinds} activeId={picking ? null : activeId} showModel={showModel} listRef={listBox}
                      picked={picking ? picked : null} onTogglePick={togglePick}
                      onPick={pickLine} facing={facing ? scanImg : undefined} marks={showMarks}
                      side={facing && wide && active ? (
                        <Suggestions line={active} onPickWord={actionProps.onPickWord} onReplaceWord={actionProps.onReplaceWord}
                                     onAddWord={actionProps.onAddWord} onAi={actionProps.onAi} aiBusy={aiBusy} />
                      ) : undefined}
                      editor={active && (
                        <>
                          <LineField {...fieldProps} size={22} legend={false} />
                          <LineActions {...actionProps} dense slim={wide || bars} words={!(facing && wide)} />
                        </>
                      )} />
          </section>
          {belt}
        </main>
      )}

      {tool === "order" && (
        <div className="order-bar" role="group" aria-label="סידור השורות">
          <span className="min-w-0 flex-1">
            לחץ על השורה שבאה אחרי שורה{" "}
            {placed.length === 0 ? (
              <input type="number" min={0} max={lines.length} aria-label="מתחילים אחרי שורה"
                     title="מאיזו שורה מתחילים: הלחיצה הבאה תהיה השורה שאחריה (0: מתחילת העמוד)"
                     className="num w-14 border border-line bg-surface px-1 py-0.5 text-[14px]"
                     value={lines.findIndex((l) => l.id === orderFrom) + 1}
                     onChange={(e) => { const n = Number(e.target.value); if (Number.isInteger(n) && n >= 0 && n <= lines.length) setOrderFrom(n === 0 ? null : lines[n - 1].id); }}
                     onKeyDown={(e) => e.stopPropagation()} />
            ) : <span className="num">{lines.findIndex((l) => l.id === placed[placed.length - 1]) + 1}</span>}
            {placed.length > 0 && <> · סודרו <span className="num">{placed.length}</span></>}
          </span>
          <button className="btn" onClick={undo} disabled={placed.length === 0}>בטל לחיצה</button>
          <button className="btn btn-primary" onClick={finishOrder}><Check {...ICON} /> סיום</button>
        </div>
      )}
      {realignAsk && !tool && (
        <div className="order-bar" role="group" aria-label="שיבוץ התעתוק">
          <span className="min-w-0 flex-[1_1_200px]">{realignAsk === "added" ? "נוספה שורה. לשבץ את התעתוק מחדש כדי שהטקסט שלה ייכנס במקומה?" : "לשבץ את התעתוק מחדש לפי הסדר החדש?"}</span>
          <button className="btn" onClick={() => setRealignAsk(false)} disabled={realignBusy}>לא צריך</button>
          <button className="btn btn-primary" onClick={realign} disabled={realignBusy}>{realignBusy ? "משבץ…" : "שבץ מחדש"}</button>
        </div>
      )}
      {searchOpen !== null && (
        <SearchDialog slug={slug} pageNo={pageNo} initial={searchOpen} onClose={() => { setSearchOpen(null); focusField(); }}
                      beforeReplace={flush}
                      afterReplace={async (revs) => { if (String(pageNo) in revs) await reload(); }}
                      onPickHere={(id) => { setSearchOpen(null); setActiveId(id); lastEdited.current = null; focusField(); }} />
      )}
{reviewOpen && (
        <ReviewDialog slug={slug} pageNo={pageNo} lines={lines} img={scanImg} onReview={setAiReview} onClose={() => setReviewOpen(false)}
                      beforeRun={flush} afterChange={reload}
                      onPickLine={(n) => { const l = lines[n - 1]; if (l) pickLine(l.id); }} />
      )}
{exportOpen && (
        <ExportDialog slug={slug} name={manuscript.name ?? slug} pageNo={pageNo} totalPages={pages.length}
                      onClose={() => { setExportOpen(false); focusField(); }} />
      )}
{assistantOpen && (
        <AssistantDialog slug={slug} pageNo={pageNo} onClose={() => setAssistantOpen(false)}
                         onPickLine={(n) => { const l = lines[n - 1]; if (l) pickLine(l.id); }}
                         onDo={doAssistantAction} beforeFix={flush}
                         afterFix={async (revs) => { if (String(pageNo) in revs) await reload(); }} />
      )}
            {pasteOpen && (
        <Modal title={`תעתוק לעמוד ${pageNo}`} wide onClose={() => { if (!pasteBusy) { setPasteOpen(false); focusField(); } }}>
          <p className="m-0">
            הדבק כאן את התעתוק של העמוד הזה בלבד. אין צורך בשבירת שורות: הטקסט מתחלק לבד בין השורות של העמוד, לפי הסדר שלהן עכשיו.
            שורה שהחלוקה בה ודאית מאושרת, ושורה לא ודאית מחכה לבדיקה.
          </p>
          <p className="eyebrow m-0">
            הטקסט בשורות העמוד יוחלף (Ctrl+Z מחזיר). יורדים ממנו פיסוק, מספרי עמודים, מספור בתחילת פסקה ומה שבסוגריים מרובעים. גרש וגרשיים נשארים.
          </p>
          <textarea className="field min-h-[220px] w-full font-text text-[19px] leading-8" dir="rtl" autoFocus
                    value={pasteText} onChange={(e) => setPasteText(e.target.value)} disabled={pasteBusy}
                    aria-label={`התעתוק של עמוד ${pageNo}`} placeholder="הדבק כאן (Ctrl+V)" />
          <div className="flex flex-wrap items-center gap-3">
            <button className="btn btn-primary" onClick={pastePage} disabled={pasteBusy || !pasteText.trim()}>
              <ClipboardPaste {...ICON} /> {pasteBusy ? "משבץ…" : "שבץ בשורות העמוד"}
            </button>
            <button className="btn btn-quiet" onClick={() => setPasteOpen(false)} disabled={pasteBusy}>ביטול</button>
          </div>
        </Modal>
      )}
      {keysOpen && <KeysDialog onClose={() => { setKeysOpen(false); focusField(); }} />}
      {doubtAsk && (
        <Modal title={`סימון מילים מסופקות בעמוד ${pageNo}`} onClose={() => setDoubtAsk(null)}>
          <div className="grid gap-3">
            <p className="m-0">המנוע יעבור על כל המילים בעמוד ויסמן מילים שכנראה נקראו לא נכון. הטקסט עצמו לא משתנה.</p>
            <p className="m-0 text-muted">{doubtAsk.usd == null ? "אין עדיין הרצות קודמות שאפשר להעריך מהן את העלות." : `העלות המשוערת לעמוד: עד ${doubtAsk.usd < 0.01 ? "סנט" : `${Math.round(doubtAsk.usd * 100)} סנט`} לפי החיוב של Modal.`}</p>
            <div className="flex flex-wrap gap-2">
              <button className="btn btn-primary" autoFocus onClick={() => void runPageDoubt()}>סמן</button>
              <button className="btn" onClick={() => setDoubtAsk(null)}>ביטול</button>
            </div>
          </div>
        </Modal>
      )}
      {writerOpen && (
        <Modal title={`מי כתב את עמוד ${pageNo}?`} onClose={() => setWriterOpen(false)}>
          <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); void saveWriter(writerDraft); }}>
            <input className="field text-[18px]" autoFocus value={writerDraft} maxLength={200} onChange={(e) => setWriterDraft(e.target.value)}
                   placeholder="למשל: ר' יוסף בירדוגו" aria-label="שם הכותב" />
            {guessing && !guessW && <p className="m-0 text-muted" role="status">בודק למי הכתב דומה…</p>}
            {guessW && (
              <div className={`alert ${guessW.writer ? "alert-info" : ""} grid gap-1.5`}>
                {guessW.writer ? (
                  <>
                    <span>המודל משער: <b>{guessW.writer}</b> · {guessW.closeness === "very" ? "דומה מאוד" : "דומה"}</span>
                    <span className="flex flex-wrap gap-2">
                      <button type="button" className="btn" onClick={() => void saveWriter(guessW.writer!)}>זה הכותב</button>
                      {guessW.candidates.slice(1, 3).map((c) => (
                        <button key={c.writer} type="button" className="btn btn-quiet" onClick={() => setWriterDraft(c.writer)}>אולי {c.writer}</button>
                      ))}
                    </span>
                  </>
                ) : (
                  <span>{guessW.note ?? (guessW.closeness === "unknown"
                    ? `הכתב לא דומה מספיק לאף אחד מ-${guessW.known_writers ?? "ה"} הכותבים המוכרים: כנראה כותב חדש.` : "אין ניחוש.")}
                    {guessW.candidates[0] && guessW.closeness === "unknown" ? ` הכי קרוב: ${guessW.candidates[0].writer}.` : ""}</span>
                )}
                <span className="eyebrow">הניחוש מהמודל שלנו, לפי צורת הכתב. כל אישור מלמד אותו עוד.</span>
              </div>
            )}
            <p className="eyebrow m-0">
              {manuscript.writer ? `הכותב של כתב היד כולו: ${manuscript.writer}. ` : ""}כותב שונה לעמוד הזה נשמר רק לו. ריק: חל הכותב של כתב היד.
            </p>
            <div className="flex flex-wrap gap-2">
              <button className="btn btn-primary" type="submit">שמור</button>
              {pageWriter && <button className="btn" type="button" onClick={() => void saveWriter("")}>הסר את הכותב של העמוד</button>}
              <button className="btn btn-quiet" type="button" onClick={() => setWriterOpen(false)}>ביטול</button>
            </div>
          </form>
        </Modal>
      )}
      <Toast state={toast} />
    </div>
    </DoubtContext.Provider>
  );
}
