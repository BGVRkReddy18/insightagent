import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

import type { Cell } from "./types";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
const full = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });

/** Auto-compact for tiles and axes: 1,284 / 12.9K / 4.2M */
export function fmtCompact(v: number): string {
  return Math.abs(v) >= 10000 ? compact.format(v) : full.format(v);
}

export function fmtCell(v: Cell): string {
  if (v === null || v === undefined) return "NULL";
  if (typeof v === "boolean") return v ? "true" : "false";
  if (typeof v === "number") {
    if (Number.isInteger(v) && v >= 1900 && v <= 2100) return String(v); // years
    return full.format(v);
  }
  return String(v);
}

export function fmtSeconds(s: number): string {
  return s < 60 ? `${s.toFixed(1)}s` : `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
}

export function fmtTokens(n: number): string {
  return compact.format(n);
}
