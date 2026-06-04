import type { ChunkLocation } from "./types";

export function formatBytes(bytes: number): string {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const i = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const value = bytes / 1024 ** i;
  return `${value.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

export function formatLocationSummary(location: ChunkLocation): string {
  const [p0, p1] = location.page_range;
  const pages =
    p0 === 0 && p1 === 0 ? "no pages" : p0 === p1 ? `page ${p0}` : `pages ${p0}–${p1}`;
  const [c0, c1] = location.char_range;
  const chars = c1 > c0 ? `chars ${c0}–${c1}` : "";
  const bboxCount = location.bboxes?.length ?? 0;
  const bboxes = bboxCount > 0 ? `${bboxCount} bbox${bboxCount === 1 ? "" : "es"}` : "";
  return [pages, chars, bboxes].filter(Boolean).join(" · ");
}

export function embeddingPreview(
  embedding: number[] | null | undefined,
  max = 8,
): string {
  if (!embedding?.length) return "No embedding stored";
  const head = embedding
    .slice(0, max)
    .map((v) => v.toFixed(4))
    .join(", ");
  const suffix =
    embedding.length > max ? ` … (+${embedding.length - max} dims)` : "";
  return `[${head}${suffix}] · ${embedding.length} dimensions`;
}
