import type { IngestionLifecycleStatus } from "./types";

/**
 * Flat, light-mode functional palette. No gradients.
 *  - blue   → primary actions, links, selected chunk
 *  - green  → completed / success
 *  - amber  → processing / queued / warnings
 *  - red    → failed / destructive
 *  - indigo → embeddings / AI-derived data
 *  - slate  → neutral text, borders, metadata
 */

export type BadgeTone = "blue" | "green" | "amber" | "red" | "indigo" | "slate";

export const badgeToneClasses: Record<BadgeTone, string> = {
  blue: "bg-blue-100 text-blue-800 ring-blue-200",
  green: "bg-green-100 text-green-800 ring-green-200",
  amber: "bg-amber-100 text-amber-800 ring-amber-200",
  red: "bg-red-100 text-red-800 ring-red-200",
  indigo: "bg-indigo-100 text-indigo-800 ring-indigo-200",
  slate: "bg-slate-100 text-slate-700 ring-slate-200",
};

export function statusTone(status: IngestionLifecycleStatus): BadgeTone {
  switch (status) {
    case "completed":
      return "green";
    case "failed":
      return "red";
    case "processing":
      return "blue";
    case "queued":
      return "amber";
    default:
      return "slate";
  }
}

/** Dot color used next to a status label. */
export const toneDotClasses: Record<BadgeTone, string> = {
  blue: "bg-blue-600",
  green: "bg-green-600",
  amber: "bg-amber-500",
  red: "bg-red-600",
  indigo: "bg-indigo-600",
  slate: "bg-slate-400",
};
