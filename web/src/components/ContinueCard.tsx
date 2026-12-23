"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { PenLine } from "lucide-react";
import { useAhead } from "./AheadLink";
import { readLastPlace, type LastPlace } from "./MobileNav";

/** On a phone, at the top of the manuscripts: where the person stopped proofreading. */
export function ContinueCard() {
  const [last, setLast] = useState<LastPlace | null>(null);
  const ahead = useAhead();
  useEffect(() => {
    const at = readLastPlace();
    setLast(at);
    if (!at) return;
    const t = setTimeout(() => { ahead(`/m/${at.slug}/p/${at.page}`); ahead(`/m/${at.slug}`); }, 800);
    return () => clearTimeout(t);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!last) return null;
  return (
    <div className="mb-6 grid max-w-[640px] gap-2.5 border border-line bg-surface px-4 py-3.5 desk:grid-cols-[minmax(0,1fr)_auto] desk:items-center desk:gap-x-6">
      <span className="text-[13px] text-muted desk:col-start-1">המשך מאיפה שעצרת</span>
      <b className="font-text desk:col-start-1 text-[21px] font-medium leading-7">{last.name} · עמוד <span className="num">{last.page}</span>{last.line ? <>, שורה <span className="num">{last.line}</span></> : null}</b>
      <Link href={`/m/${last.slug}/p/${last.page}`} className="btn btn-primary w-full desk:col-start-2 desk:row-span-2 desk:row-start-1 desk:w-auto"><PenLine size={18} strokeWidth={1.5} aria-hidden="true" /> המשך הגהה</Link>
    </div>
  );
}
