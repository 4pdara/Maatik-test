"use client";

import { useEffect, useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";

/** One tool in the toolbox: a name and an icon always in view, and a sentence on what it does
 *  (shown at the bottom of the box while the pointer or the keyboard is on it). */
export interface Tool {
  id: string;
  label: string;
  /** A shorter name for the computer's tool row (the full name is in its tooltip). */
  short?: string;
  icon: React.ReactNode;
  hint: string;
  onClick: () => void;
  /** A tool that stays on (drawing, splitting) or a switch (the full scan): drawn pressed. */
  on?: boolean;
  disabled?: boolean;
  danger?: boolean;
  /** A small number at the end (doubtful lines left). */
  badge?: number | string;
  /** A link (export) instead of a button. */
  href?: string;
}

export interface ToolGroup { title: string; tools: Tool[] }

/** The editor's tools on a computer: one quiet row above the page (the owner, 15.12.2026: the
 *  three rows "look awful … it must be easy and comfortable, without a lot of load on the
 *  screen"). The two AI tools, then the few tools used on almost every page, each with its name;
 *  everything else waits under "more tools", which opens one more row in place (pushing the page
 *  down, covering nothing) and is remembered. What a tool does is in its tooltip. */
export function ToolStrip({ ai, main, more }: { ai: Tool[]; main: Tool[][]; more: Tool[] }) {
  const [moreOpen, setMoreOpen] = useState(false);
  useEffect(() => { try { setMoreOpen(localStorage.getItem("maatik-tools-more") === "1"); } catch { /* no storage */ } }, []);
  const toggleMore = () => setMoreOpen((v) => { try { localStorage.setItem("maatik-tools-more", v ? "0" : "1"); } catch { /* */ } return !v; });
  const btn = (t: Tool, cls: string) => {
    const inner = <>{t.icon}<span>{t.short ?? t.label}</span>{t.badge !== undefined && t.badge !== 0 && <span className="num tstrip-badge">{t.badge}</span>}</>;
    const c = `${cls} ${t.danger ? "tbx-danger" : ""}`;
    const tip = t.short ? `${t.label}: ${t.hint}` : t.hint;
    return t.href
      ? <a key={t.id} href={t.href} className={c} title={tip}>{inner}</a>
      : <button key={t.id} type="button" className={c} onClick={t.onClick} disabled={t.disabled} aria-pressed={t.on === undefined ? undefined : t.on} title={tip} aria-label={t.short ? t.label : undefined}>{inner}</button>;
  };
  const sets = main.filter((ts) => ts.length);
  return (
    <div className="tstrip gutter" role="toolbar" aria-label="כלים">
      <div className="tstrip-row">
        {ai.length > 0 && <div className="tstrip-set">{ai.map((t) => btn(t, "tstrip-ai"))}</div>}
        {sets.map((ts, i) => <div key={i} className="tstrip-set">{ts.map((t) => btn(t, "tstrip-tool"))}</div>)}
        {more.length > 0 && (
          <button type="button" className="tstrip-tool tstrip-more" onClick={toggleMore} aria-expanded={moreOpen}>
            {moreOpen ? <ChevronUp size={18} strokeWidth={1.5} aria-hidden="true" /> : <ChevronDown size={18} strokeWidth={1.5} aria-hidden="true" />}
            <span>{moreOpen ? "פחות" : "עוד"}</span>
          </button>
        )}
      </div>
      {moreOpen && more.length > 0 && (
        <div className="tstrip-row tstrip-extra" role="group" aria-label="עוד כלים">{more.map((t) => btn(t, "tstrip-tool"))}</div>
      )}
    </div>
  );
}

/** The screens with the phone's bars (see useBars); every other screen is a computer. */
const BARS = "(max-width: 639px), (pointer: coarse) and (max-height: 500px), (pointer: coarse) and (orientation: portrait) and (max-width: 1100px)";
/** A computer: the toolbox and the computer's layout, on every screen that is not a phone (the
 *  owner, 23.12.2026: a window narrower than 1280, as the Windows app's on a scaled screen, got an
 *  in-between layout with the old page tools; it is gone). */
export function useToolbox(): boolean {
  const [wide, setWide] = useState(false);
  useEffect(() => {
    const q = matchMedia(BARS);
    const set = () => setWide(!q.matches);
    set();
    q.addEventListener("change", set);
    return () => q.removeEventListener("change", set);
  }, []);
  return wide;
}

/** The same tools on a phone (or a tablet held upright): one row of buttons with their names,
 *  above the proofreading bar, scrolled sideways. The AI tools first, then the groups, then the
 *  rare ones, all in the same row: nothing opens a menu (the owner, 13.12.2026). */
export function ToolBelt({ ai, groups, more, low = false }: { ai: Tool[]; groups: ToolGroup[]; more: Tool[]; low?: boolean }) {
  const btn = (t: Tool, extra = "") => {
    const inner = <>{t.icon}<span>{t.label}{t.badge !== undefined && t.badge !== 0 ? <span className="num tbelt-badge"> {t.badge}</span> : null}</span></>;
    const cls = `tbelt-tool ${t.danger ? "tbx-danger" : ""} ${extra}`;
    return t.href
      ? <a key={t.id} href={t.href} className={cls}>{inner}</a>
      : <button key={t.id} type="button" className={cls} onClick={t.onClick} disabled={t.disabled} aria-pressed={t.on === undefined ? undefined : t.on}>{inner}</button>;
  };
  const parts: React.ReactNode[] = [];
  ai.forEach((t) => parts.push(btn(t, "tbelt-ai")));
  [...groups.map((g) => g.tools), more].filter((ts) => ts.length).forEach((ts, i) => {
    if (parts.length || i) parts.push(<span key={`sep${i}`} className="tbelt-sep" aria-hidden="true" />);
    ts.forEach((t) => parts.push(btn(t)));
  });
  return <div className={`tbelt ${low ? "tbelt-low" : ""}`} role="toolbar" aria-label="כלים">{parts}</div>;
}

/** The phone's bars are shown (a phone, or a tablet held upright): the same rule as the "bars"
 *  variant in globals.css. */
export function useBars(): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => {
    const q = matchMedia(BARS);
    const set = () => setOn(q.matches);
    set();
    q.addEventListener("change", set);
    return () => q.removeEventListener("change", set);
  }, []);
  return on;
}
