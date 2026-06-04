"use client";

import type { ChunkBbox } from "@/lib/types";

export type Highlight = {
  chunkId: string;
  chunkIndex: number;
  bbox: [number, number, number, number];
  selected: boolean;
  hovered: boolean;
};

type Props = {
  /** Rendered page size in CSS pixels. */
  renderWidth: number;
  renderHeight: number;
  /** Intrinsic PDF page size in points (pdf.js viewport at scale 1). */
  pageWidth: number;
  pageHeight: number;
  highlights: Highlight[];
  onHover: (chunkId: string | null) => void;
  onSelect: (chunkId: string) => void;
};

export function BboxOverlay({
  renderWidth,
  renderHeight,
  pageWidth,
  pageHeight,
  highlights,
  onHover,
  onSelect,
}: Props) {
  const sx = renderWidth / pageWidth;
  const sy = renderHeight / pageHeight;

  return (
    <div
      className="pointer-events-none absolute inset-0"
      style={{ width: renderWidth, height: renderHeight }}
    >
      {highlights.map((h) => {
        const [x0, y0, x1, y1] = h.bbox;
        const left = x0 * sx;
        const top = y0 * sy;
        const width = (x1 - x0) * sx;
        const height = (y1 - y0) * sy;

        const tone = h.selected
          ? "border-blue-600 bg-blue-500/20"
          : h.hovered
            ? "border-blue-400 bg-blue-400/15"
            : "border-blue-300/60 bg-blue-300/5";

        return (
          <button
            key={h.chunkId}
            type="button"
            title={`Chunk #${h.chunkIndex}`}
            onMouseEnter={() => onHover(h.chunkId)}
            onMouseLeave={() => onHover(null)}
            onClick={() => onSelect(h.chunkId)}
            className={`pointer-events-auto absolute rounded-sm border-2 transition-colors ${tone}`}
            style={{ left, top, width, height }}
          >
            {(h.selected || h.hovered) && (
              <span className="absolute -top-5 left-0 rounded bg-blue-600 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                #{h.chunkIndex}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}

/** Group chunk bboxes by page for overlay rendering. */
export type PageHighlight = { chunkId: string; chunkIndex: number; box: ChunkBbox };
