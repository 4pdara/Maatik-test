"use client";

import { useMemo, useState } from "react";
import { addToDictionary, removeFromDictionary, type DictionaryWord } from "@/lib/api";

/** The words of approved lines (engine approved_words.py): each with the number of pages it is
 *  approved on; the ones the person took out stay out until added by hand. */
export interface ApprovedWords {
  words: { w: string; pages: number }[];
  removed: { w: string; at: string; by: string }[];
  built_at?: string | null;
  /** Only words the lexicons have at most max_count times; for their own manuscript or for all. */
  rule?: { max_count: number; scope: "manuscript" | "all" };
  counts_ready?: boolean;
}

export interface DictionaryData {
  words: DictionaryWord[];
  approved?: ApprovedWords;
  sources: Record<string, { forms?: number; tokens?: number; licence?: string; built_at?: string } | null>;
}

const SOURCE: Record<string, { name: string; licence: string }> = {
  sefaria: { name: "ספריא, גרסה עברית אחת לכל ספר", licence: "" },
  "sefaria-more": { name: "ספריא, שאר הגרסאות העבריות", licence: "רק גרסאות ברישיון פתוח (נחלת הכלל, CC0, CC BY, CC BY-SA)" },
  benyehuda: { name: "פרויקט בן־יהודה", licence: "נחלת הכלל" },
  wikisource: { name: "ויקיטקסט העברי", licence: "CC BY-SA 4.0, נשמרות רק ספירות של מילים" },
};

const fmt = new Intl.NumberFormat("he-IL");
const day = (iso: string) => { try { return new Date(iso).toLocaleDateString("he-IL"); } catch { return ""; } };

/** The words someone added as correct, with a way to take each one out, and the sources of the lexicon. */
export function DictionaryList({ initial }: { initial: DictionaryData }) {
  const [words, setWords] = useState(initial.words);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [approved, setApproved] = useState(initial.approved?.words ?? []);
  const [removed, setRemoved] = useState(initial.approved?.removed ?? []);
  const [q, setQ] = useState("");
  const shown = useMemo(() => {
    const t = q.trim();
    return (t ? approved.filter((a) => a.w.includes(t)) : approved).slice(0, 100);
  }, [approved, q]);

  async function add(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const word = String(new FormData(form).get("word") ?? "").trim();
    if (!word) return;
    setBusy(true);
    try {
      const r = await addToDictionary(word);
      if (!words.some((w) => w.w === r.word)) setWords((ws) => [{ w: r.word, at: new Date().toISOString(), by: "" }, ...ws]);
      setRemoved((rs) => rs.filter((x) => x.w !== r.word));
      form.reset();
      setMsg({ ok: true, text: `"${r.word}" נוסף למילון ולא יסומן יותר.` });
    } catch (err) { setMsg({ ok: false, text: (err as Error).message }); }
    setBusy(false);
  }

  async function remove(w: DictionaryWord) {
    setWords((ws) => ws.filter((x) => x.w !== w.w));
    try {
      await removeFromDictionary(w.w);
      setMsg({ ok: true, text: `"${w.w}" הוצא מהמילון. אם המנוע מסופק בה, היא תסומן שוב.` });
    } catch (err) {
      setWords((ws) => [w, ...ws]);
      setMsg({ ok: false, text: (err as Error).message });
    }
  }

  async function removeApproved(a: { w: string; pages: number }) {
    setApproved((xs) => xs.filter((x) => x.w !== a.w));
    try {
      await removeFromDictionary(a.w);
      setRemoved((rs) => [{ w: a.w, at: new Date().toISOString(), by: "" }, ...rs]);
      setMsg({ ok: true, text: `"${a.w}" הוצא מהמילון ולא ייכנס שוב משורות מאושרות. אפשר להחזיר אותו בהוספה ידנית.` });
    } catch (err) {
      setApproved((xs) => [a, ...xs]);
      setMsg({ ok: false, text: (err as Error).message });
    }
  }

  async function bringBack(w: string) {
    try {
      await addToDictionary(w);
      setRemoved((rs) => rs.filter((x) => x.w !== w));
      if (!words.some((x) => x.w === w)) setWords((ws) => [{ w, at: new Date().toISOString(), by: "" }, ...ws]);
      setMsg({ ok: true, text: `"${w}" חזר למילון.` });
    } catch (err) { setMsg({ ok: false, text: (err as Error).message }); }
  }

  const rule = initial.approved?.rule;
  const where = rule?.scope === "all" ? "באף כתב יד" : "בעמודים של אותו כתב יד";
  const rare = rule ? `מילה נדירה (שהמילון הכללי מכיר עד ${fmt.format(rule.max_count)} פעמים)` : "מילה";

  const sources = Object.entries(initial.sources).filter(([, m]) => m);

  return (
    <div className="grid min-w-0 gap-8">
      <section className="grid gap-3">
        <p className="m-0 text-muted">מילה שנמצאת כאן לא מסומנת כמילה מסופקת באף כתב יד. מילים נדירות משורות מאושרות נכנסות לבד. מוסיפים מילה מתוך העורך בכפתור "הוסף למילון" שליד מילה מסומנת (Alt+4), או כאן.</p>
        <form onSubmit={add} className="flex flex-wrap items-end gap-2">
          <label className="grid flex-1 gap-1">
            <span className="text-[15px] text-muted">מילה להוספה</span>
            <input name="word" dir="rtl" autoComplete="off" required maxLength={40} className="field text-[20px]" />
          </label>
          <button type="submit" className="btn" disabled={busy}>הוסף למילון</button>
        </form>
        {msg && <p className={`alert ${msg.ok ? "alert-ok" : "alert-danger"}`} role="status">{msg.text}</p>}
      </section>

      <section className="grid gap-2">
        <h2 className="m-0 text-[19px] font-medium">מילים שנוספו ({fmt.format(words.length)})</h2>
        {words.length === 0
          ? <p className="m-0 border border-line bg-surface p-4 text-muted">עוד לא נוספו מילים. כשמילה נכונה מסומנת כמסופקת, אפשר להוסיף אותה מהעורך.</p>
          : <ul className="m-0 grid list-none border border-line bg-surface p-0">
              {words.map((w) => (
                <li key={w.w} className="flex items-center gap-3 border-b border-line px-4 py-2.5 last:border-b-0">
                  <span className="min-w-0 flex-1"><b className="font-text text-[20px] font-medium">{w.w}</b>
                    <small className="ms-3 text-[13.5px] text-muted">{[w.by, day(w.at)].filter(Boolean).join(", ")}</small></span>
                  <button type="button" className="link text-[15px]" onClick={() => remove(w)} aria-label={`הוצא את ${w.w} מהמילון`}>הוצא</button>
                </li>
              ))}
            </ul>}
      </section>

      {initial.approved && (
        <section className="grid gap-2">
          <h2 className="m-0 text-[19px] font-medium">מילים משורות מאושרות ({fmt.format(approved.length)})</h2>
          <p className="m-0 text-muted">{rare} בשורה שאושרה נכנסת לכאן לבד, ולא מסומנת יותר {where}. מילים נפוצות לא נכנסות, כי שגיאת קריאה שיוצאת מילה נפוצה הייתה מפסיקה להיות מסומנת. כשמבטלים את האישור של השורה, המילה יוצאת, אלא אם היא מאושרת גם בעמוד אחר. מילה שגויה שנכנסה בטעות אפשר להוציא, והיא לא תיכנס שוב עד שיוסיפו אותה ביד.</p>
          {approved.length > 0 && (
            <label className="grid gap-1">
              <span className="text-[15px] text-muted">חיפוש מילה</span>
              <input value={q} onChange={(e) => setQ(e.target.value)} dir="rtl" autoComplete="off" maxLength={40} className="field text-[18px]" />
            </label>
          )}
          {approved.length === 0
            ? <p className="m-0 border border-line bg-surface p-4 text-muted">{initial.approved.counts_ready === false
                ? "המילים משורות מאושרות ייכנסו אחרי שספירת המילון תיבנה."
                : "עוד אין מילים נדירות משורות מאושרות."}</p>
            : <>
                <ul className="m-0 grid list-none border border-line bg-surface p-0">
                  {shown.map((a) => (
                    <li key={a.w} className="flex items-center gap-3 border-b border-line px-4 py-2 last:border-b-0">
                      <span className="min-w-0 flex-1"><b className="font-text text-[19px] font-medium">{a.w}</b>
                        <small className="ms-3 text-[13.5px] text-muted">{a.pages === 1 ? "בעמוד אחד" : `ב-${fmt.format(a.pages)} עמודים`}</small></span>
                      <button type="button" className="link text-[15px]" onClick={() => removeApproved(a)} aria-label={`הוצא את ${a.w} מהמילון`}>הוצא</button>
                    </li>
                  ))}
                </ul>
                {shown.length === 0 && <p className="m-0 text-muted">אין מילה כזו ברשימה.</p>}
                {shown.length === 100 && <p className="m-0 text-[14px] text-muted">מוצגות 100 המילים הראשונות{q.trim() ? " שמתאימות לחיפוש" : ", מהנפוצות ביותר"}. אפשר לחפש מילה.</p>}
              </>}
          {removed.length > 0 && (
            <details className="border border-line bg-surface px-4 py-2.5">
              <summary className="cursor-pointer text-[15px]">מילים שהוצאו ({fmt.format(removed.length)})</summary>
              <ul className="m-0 mt-2 grid list-none p-0">
                {removed.map((r) => (
                  <li key={r.w} className="flex items-center gap-3 py-1.5">
                    <span className="min-w-0 flex-1"><b className="font-text text-[18px] font-medium">{r.w}</b>
                      <small className="ms-3 text-[13.5px] text-muted">{[r.by, day(r.at)].filter(Boolean).join(", ")}</small></span>
                    <button type="button" className="link text-[15px]" onClick={() => bringBack(r.w)} aria-label={`החזר את ${r.w} למילון`}>החזר</button>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      )}

      <section className="grid gap-2">
        <h2 className="m-0 text-[19px] font-medium">מקורות המילון</h2>
        <ul className="m-0 grid list-none border border-line bg-surface p-0">
          {sources.map(([k, m]) => (
            <li key={k} className="border-b border-line px-4 py-2.5 last:border-b-0">
              <b className="block font-medium">{SOURCE[k]?.name ?? k}</b>
              <small className="block text-[13.5px] text-muted">
                {[m?.forms ? `${fmt.format(m.forms)} צורות` : "", SOURCE[k]?.licence ?? ""].filter(Boolean).join(". ")}
              </small>
            </li>
          ))}
          <li className="px-4 py-2.5"><b className="block font-medium">השורות שאושרו</b>
            <small className="block text-[13.5px] text-muted">מילה נדירה שאושרה בשורה לא מסומנת יותר {where}</small></li>
        </ul>
      </section>
    </div>
  );
}
