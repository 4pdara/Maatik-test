// The names the site gives the recognition models (the owner, 21.12.2026: "Maatik", with versions).
// Our models are named Maatik; the base we train from keeps its own name (PP-OCRv6, Apache-2.0).
import { SCRIPT_TYPES } from "./labels";

export const MODEL_NAME = "Maatik";
export const BASE_NAME = "מודל הבסיס (PP-OCRv6)";

/** A shared model layer: "general" -> "Maatik", "script-moroccan" -> "Maatik מרוקאי". */
export function layerName(layer: string): string {
  if (layer.startsWith("script-")) return `${MODEL_NAME} ${SCRIPT_TYPES[layer.slice(7)] ?? "סוג כתב"}`;
  return MODEL_NAME;
}

/** A manuscript's own calibrated version: "v2" -> "Maatik · כיול v2". */
export function calibratedName(version: string): string {
  return `${MODEL_NAME} · כיול ${version}`;
}

/** What read a line or a page, as the engine records it (model_version). */
export function modelName(v?: string | null): string {
  if (!v) return "";
  if (v.startsWith("base:")) return BASE_NAME;
  const shared = /^(general|script-[a-z_]+):(v\d+)$/.exec(v);
  if (shared) return `${layerName(shared[1])} ${shared[2]}`;
  if (/^v\d+$/.test(v)) return calibratedName(v);
  const borrowed = /^ms-[a-z0-9-]+:(v\d+)$/.exec(v);
  if (borrowed) return `${MODEL_NAME} · כיול ${borrowed[1]} של כתב יד אחר`;
  return v;
}
