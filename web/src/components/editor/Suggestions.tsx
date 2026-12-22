"use client";

import { useContext } from "react";
import { BookPlus, Sparkles, X } from "lucide-react";
import type { Line } from "@/lib/types";
import { DoubtContext, ToText, markClass, markLabel, wordMarks, type AiSuggestion } from "../doubt";
import { ICON } from "./shared";

/** The reading suggestions of the active line in one list, beside its writing ("line facing line"
 *  on a computer). Moti Ovadia, 15.12.2026: the suggestions were under the line and needed a
 *  scroll that took the scan out of sight, and the AI's were in a list of their own further
 *  down. Here every marked word is one row, in the order of the line: the dictionary's readings
 *  as plain buttons, the AI review's reading in the accent colour with a dashed edge (the same
 *  look as its mark on the word). Nothing goes in by itself: a press puts a reading in place. */
export function Suggestions({ line, onPickWord, onReplaceWord, onAddWord, onAi, aiBusy = false }: {
  line: Line;
  onPickWord: (span: [number, number]) => void;
  onReplaceWord?: (span: [number, number], text: string) => void;
  onAddWord?: (word: string) => void;
  onAi?: (s: AiSuggestion, take: boolean) => void;
  aiBusy?: boolean;
}) {
  const marks = wordMarks(line, useContext(DoubtContext));
  const hasAi = marks.some((m) => m.ai);
  const hasDict = marks.some((m) => !m.ai && m.alt.length);
  return (
    <section className="face-side" aria-label="הצעות קריאה לשורה">
      <div className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-1">
        <h3 className="m-0 text-[14px] font-semibold">הצעות קריאה</h3>
        {(hasAi || hasDict) && (
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-muted" aria-hidden="true">
            {hasDict && <span className="inline-flex items-center gap-1"><span className="sug-chip sug-key">אב</span>מילון</span>}
            {hasAi && <span className="inline-flex items-center gap-1"><span className="sug-chip sug-ai sug-key">אב</span>בדיקת AI</span>}
          </span>
        )}
      </div>
      {marks.length === 0 ? (
        <p className="m-0 text-[14px] text-muted">{line.status === "approved" ? "השורה מאושרת." : "אין בשורה הזו מילים מסומנות."}</p>
      ) : (
        <>
          <p className="m-0 text-[12.5px] leading-4 text-muted">
            לחיצה על המילה בוחרת אותה בשדה. לחיצה על הצעה שמה אותה במקום (Ctrl+Z מחזיר).
          </p>
          <ul className="m-0 grid list-none gap-1.5 p-0">
            {marks.map((m) => (
              <li key={`${m.start}-${m.end}-${m.ai?.id ?? ""}`} className="sug-row">
                <div className="flex flex-wrap items-center gap-1.5">
                  <button type="button" className="btn min-h-9 gap-1.5 bg-paper px-2 hover:!border-accent" onClick={() => onPickWord([m.start, m.end])}
                          title="בחר את המילה בשדה: ההקלדה מחליפה אותה">
                    <span className={`font-text text-[19px] ${markClass(m.level)}`}>{m.text}</span>
                  </button>
                  <span className="text-[12.5px] text-muted">{markLabel(m)}</span>
                </div>
                {(m.ai || m.alt.length > 0) && (
                  <div className="flex flex-wrap items-center gap-1" role="group" aria-label={`הצעות במקום ${m.text}`}>
                    {m.ai && onAi && (
                      <button type="button" className="sug-chip sug-ai" disabled={aiBusy}
                              title={`בדיקת AI: החלף את "${m.text}" ב"${m.ai.to}"`} onClick={() => onAi(m.ai!, true)}>
                        <Sparkles size={14} strokeWidth={1.5} aria-label="בדיקת AI" />
                        <span className="font-text text-[19px]"><ToText to={m.ai.to} /></span>
                      </button>
                    )}
                    {onReplaceWord && m.alt.map((a) => (
                      <button key={a} type="button" className="sug-chip"
                              title={`מהמילון: החלף את "${m.text}" ב"${a}"`} onClick={() => onReplaceWord([m.start, m.end], a)}>
                        <span className="font-text text-[19px]">{a}</span>
                      </button>
                    ))}
                  </div>
                )}
                <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                  {m.ai && (m.ai.kind_label || m.ai.why) && (
                    <span className="min-w-0 flex-1 text-[12.5px] leading-4 text-muted">{m.ai.kind_label}{m.ai.why ? ` · ${m.ai.why}` : ""}</span>
                  )}
                  {m.ai && onAi && (
                    <button type="button" className="btn btn-quiet min-h-7 px-1.5 text-[12.5px] text-muted hover:text-ink" disabled={aiBusy}
                            title="המודל קרא נכון: לדחות את ההצעה של בדיקת ה-AI" onClick={() => onAi(m.ai!, false)}>
                      <X {...ICON} /> דחה את הצעת ה-AI
                    </button>
                  )}
                  {!m.ai && onAddWord && (
                    <button type="button" className="btn btn-quiet min-h-7 gap-1 px-1.5 text-[12.5px] text-muted hover:text-ink"
                            title={`"${m.text}" נכונה: להוסיף אותה למילון, כדי שלא תסומן יותר (Alt+4 על המילה)`}
                            onClick={() => onAddWord(m.text)}>
                      <BookPlus {...ICON} /> הוסף למילון
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
