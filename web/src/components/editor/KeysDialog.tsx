"use client";

import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import { ICON } from "./shared";

export const KEYS: [string[][], string][] = [
  [[["Enter"]], "אשר את השורה ועבור לבאה"],
  [[["Alt", "↓"], ["Alt", "↑"]], "לשורה הבאה / הקודמת"],
  [[["Alt", "1"]], "אשר את השורה"],
  [[["Alt", "2"]], "קריאה מסופקת (השורה נשארת לא מאושרת)"],
  [[["Alt", "3"]], "למילה המסופקת הבאה"],
  [[["Alt", "4"]], "המילה המסומנת שתחת הסמן נכונה: הוסף למילון"],
  [[["Alt", "5"]], "סמן מחיקה של הכותב (על המילים המסומנות, או במקום הסמן)"],
  [[["Alt", "6"]], "סמן חור בנייר (על מה שהושלם, או במקום הסמן)"],
  [[["Alt", "F"]], "חיפוש והחלפה בכל כתב היד"],
  [[["Ctrl", "Z"]], "בטל את הפעולה האחרונה (מחוץ לשדה העריכה)"],
  [[["Esc"]], "בטל כלי פתוח (איחוד, פיצול, גבולות שורה, הוספת שורה, סידור השורות)"],
  [[["←"], ["→"], ["↑"], ["↓"]], "בגבולות שורה: הזז את הידית שנבחרה (עם Shift: צעד גדול)"],
  [[["?"]], "החלון הזה"],
];

/** Every keyboard shortcut of the editor, in one place (opened from the top bar or with ?). */
export function KeysDialog({ onClose }: { onClose: () => void }) {
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => { close.current?.focus(); }, []);
  return (
    <div className="scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="dialog max-w-[620px]" role="dialog" aria-modal="true" aria-labelledby="keys-title">
        <header className="flex items-center gap-3 border-b border-line px-7 pb-3 pt-5 phone:px-4">
          <h2 id="keys-title" className="title m-0 flex-1">קיצורי מקלדת</h2>
          <button ref={close} className="btn btn-icon" onClick={onClose} aria-label="סגור"><X {...ICON} /></button>
        </header>
        <table className="kbd m-0 w-full border-collapse px-7 text-[16px]">
          <tbody>
            {KEYS.map(([combos, what]) => (
              <tr key={what} className="border-b border-line last:border-0">
                <td className="whitespace-nowrap py-2.5 pe-4 ps-7 align-top phone:ps-4">
                  {combos.map((keys, i) => (
                    <span key={i}>{i > 0 && " / "}<span dir="ltr">{keys.map((k, j) => <span key={j}>{j > 0 && "+"}<kbd>{k}</kbd></span>)}</span></span>
                  ))}
                </td>
                <td className="py-2.5 pe-7 phone:pe-4">{what}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
