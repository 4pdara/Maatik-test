export interface Day { day: string; minutes: number; approved: number }

const hm = (min: number) => `${Math.floor(min / 60)}:${String(min % 60).padStart(2, "0")}`;
const short = (day: string) => new Date(day).toLocaleDateString("he-IL", { day: "numeric", month: "numeric", timeZone: "UTC" });
const long = (day: string) => new Date(day).toLocaleDateString("he-IL", { weekday: "long", day: "numeric", month: "numeric", timeZone: "UTC" });

/** Every day of the period, also those without work: a gap is information too. The engine's days are UTC,
 *  and its period starts in the middle of a day: that first part of a day is shown when there was work in it,
 *  so the columns add up to the total above them. */
export function everyDay(per: Day[], days: number, now: number): Day[] {
  const by = new Map(per.map((d) => [d.day, d]));
  const first = by.has(new Date(now - days * 86_400_000).toISOString().slice(0, 10)) ? days + 1 : days;
  return Array.from({ length: first }, (_, i) => {
    const day = new Date(now - (first - 1 - i) * 86_400_000).toISOString().slice(0, 10);
    return by.get(day) ?? { day, minutes: 0, approved: 0 };
  });
}

/** Lines approved, a column a day, from the right (the first day) to the left (today). One measure only;
 *  the time worked is said beside it when a day is pointed at. */
export function DayChart({ days, low = false, label }: { days: Day[]; low?: boolean; label: string }) {
  const max = Math.max(1, ...days.map((d) => d.approved));
  const top = days.findIndex((d) => d.approved === max);
  return (
    <figure className="m-0">
      <div className={`days num ${low ? "days-low" : ""} ${days.length > 45 ? "days-many" : ""}`} aria-hidden="true">
        {days.map((d, i) => (
          <div key={d.day} className="day">
            {i === top && <span className="day-top">{d.approved}</span>}
            {d.approved > 0 && <span className="day-bar" style={{ height: `${(100 * d.approved) / max}%` }} />}
            <span className={`day-tip ${i < days.length / 2 ? "day-tip-first" : "day-tip-last"}`}>
              <b>{long(d.day)}</b>
              {d.approved || d.minutes ? <><span>{d.approved} שורות אושרו</span><span>{hm(d.minutes)} שעות עבודה</span></> : <span>בלי עבודה</span>}
            </span>
          </div>
        ))}
      </div>
      <div className="num mt-1.5 flex justify-between text-[14px] leading-5 text-muted" aria-hidden="true">
        <span>{short(days[0].day)}</span>
        {days.length > 7 && <span>{short(days[Math.floor(days.length / 2)].day)}</span>}
        <span>היום</span>
      </div>
      <table className="sr-only">
        <caption>{label}</caption>
        <thead><tr><th>יום</th><th>שורות שאושרו</th><th>זמן עבודה</th></tr></thead>
        <tbody>{days.filter((d) => d.approved || d.minutes).map((d) => <tr key={d.day}><td>{long(d.day)}</td><td>{d.approved}</td><td>{hm(d.minutes)}</td></tr>)}</tbody>
      </table>
    </figure>
  );
}
