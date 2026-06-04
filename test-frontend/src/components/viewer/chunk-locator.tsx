"use client";

import { useEffect, useRef, useState } from "react";
import { absoluteApiUrl, fetchFileLinks } from "@/lib/api";
import { loadPdf, type PdfDocument } from "@/lib/pdf";
import type { ChunkBbox } from "@/lib/types";

type Props = {
  documentId: string;
  mediaType: string;
  bboxes: ChunkBbox[];
};

const THUMB_WIDTH = 320;

/** Renders a small thumbnail of each page the chunk touches, with its bbox drawn. */
export function ChunkLocator({ documentId, mediaType, bboxes }: Props) {
  const [pdf, setPdf] = useState<PdfDocument | null>(null);
  const [error, setError] = useState<string | null>(null);
  const isPdf = mediaType === "application/pdf";

  useEffect(() => {
    if (!isPdf || bboxes.length === 0) return;
    let cancelled = false;
    let doc: PdfDocument | null = null;
    void (async () => {
      try {
        const links = await fetchFileLinks(documentId, 900);
        const d = await loadPdf(absoluteApiUrl(links.source_url));
        if (cancelled) {
          void d.destroy();
          return;
        }
        doc = d;
        setPdf(d);
      } catch (e) {
        if (!cancelled)
          setError(e instanceof Error ? e.message : "Failed to load preview");
      }
    })();
    return () => {
      cancelled = true;
      void doc?.destroy();
    };
  }, [documentId, isPdf, bboxes.length]);

  if (bboxes.length === 0)
    return <p className="text-sm text-slate-500">No spatial location for this chunk.</p>;
  if (!isPdf)
    return (
      <p className="text-sm text-slate-500">
        Location thumbnails are available for PDF sources only.
      </p>
    );
  if (error) return <p className="text-sm text-red-700">{error}</p>;
  if (!pdf)
    return <p className="text-sm text-slate-500">Loading location…</p>;

  return (
    <div className="flex flex-wrap gap-4">
      {bboxes.map((b) => (
        <ThumbPage key={b.page} pdf={pdf} box={b} />
      ))}
    </div>
  );
}

function ThumbPage({ pdf, box }: { pdf: PdfDocument; box: ChunkBbox }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [overlay, setOverlay] = useState<{
    left: number;
    top: number;
    width: number;
    height: number;
    renderHeight: number;
  } | null>(null);

  useEffect(() => {
    let cancelled = false;
    const dpr = typeof window !== "undefined" ? window.devicePixelRatio || 1 : 1;
    void (async () => {
      const page = await pdf.getPage(box.page);
      if (cancelled) return;
      const base = page.getViewport({ scale: 1 });
      const scale = THUMB_WIDTH / base.width;
      const viewport = page.getViewport({ scale });
      const canvas = canvasRef.current;
      if (!canvas) return;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      canvas.width = Math.floor(viewport.width * dpr);
      canvas.height = Math.floor(viewport.height * dpr);
      canvas.style.width = `${viewport.width}px`;
      canvas.style.height = `${viewport.height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      await page.render({ canvasContext: ctx, viewport }).promise;
      if (cancelled) return;
      const [x0, y0, x1, y1] = box.bbox;
      setOverlay({
        left: x0 * scale,
        top: y0 * scale,
        width: (x1 - x0) * scale,
        height: (y1 - y0) * scale,
        renderHeight: viewport.height,
      });
    })();
    return () => {
      cancelled = true;
    };
  }, [pdf, box]);

  return (
    <div className="relative w-fit rounded-md border border-slate-200 bg-white shadow-sm">
      <canvas ref={canvasRef} className="block rounded-md" />
      {overlay && (
        <div
          className="pointer-events-none absolute rounded-sm border-2 border-blue-600 bg-blue-500/20"
          style={{
            left: overlay.left,
            top: overlay.top,
            width: overlay.width,
            height: overlay.height,
          }}
        />
      )}
      <span className="absolute right-1.5 top-1.5 rounded bg-slate-900/70 px-1.5 py-0.5 text-[10px] font-medium text-white">
        Page {box.page}
      </span>
    </div>
  );
}
