// Shared by the editor and its parts (split out of Editor.tsx, 16.12.2026).
export const ICON = { size: 18, strokeWidth: 1.5 } as const;
export type SaveState = { kind: "saved" | "pending" | "saving" } | { kind: "error"; message: string; conflict: boolean };
export type ScanFilter = "original" | "no_shadow" | "paper" | "magic" | "invert";
// DocScan's filters, for reading a hard passage. Measured on Toledano: none of them helps
// recognition (STATUS.md), so they only change what the person sees.
export const VIEW_LABEL: Record<ScanFilter, string> = {
  original: "מקור", no_shadow: "ללא צללים", paper: "ניקוי נייר", magic: "צבע קסם", invert: "נגטיב",
};
