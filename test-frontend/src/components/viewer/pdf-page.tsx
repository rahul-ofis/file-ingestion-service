"use client";

import { useEffect, useRef, useState } from "react";
import type { PdfDocument } from "@/lib/pdf";
import { BboxOverlay, type Highlight } from "./bbox-overlay";

type Props = {
  pdf: PdfDocument;
  pageNumber: number;
  /** Target CSS width of the rendered page. */
  width: number;
  highlights: Highlight[];
  onHover: (chunkId: string | null) => void;
  onSelect: (chunkId: string) => void;
  registerRef: (page: number, el: HTMLDivElement | null) => void;
};

export function PdfPage({
  pdf,
  pageNumber,
  width,
  highlights,
  onHover,
  onSelect,
  registerRef,
}: Props) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [dims, setDims] = useState<{
    renderWidth: number;
    renderHeight: number;
    pageWidth: number;
    pageHeight: number;
  } | null>(null);

  useEffect(() => {
    let cancelled = false;
    const dpr = typeof window !== "undefined" ? window.devicePixelRatio || 1 : 1;

    void (async () => {
      const page = await pdf.getPage(pageNumber);
      if (cancelled) return;
      const base = page.getViewport({ scale: 1 });
      const scale = width / base.width;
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
      setDims({
        renderWidth: viewport.width,
        renderHeight: viewport.height,
        pageWidth: base.width,
        pageHeight: base.height,
      });
    })();

    return () => {
      cancelled = true;
    };
  }, [pdf, pageNumber, width]);

  return (
    <div
      ref={(el) => registerRef(pageNumber, el)}
      data-page={pageNumber}
      className="relative mx-auto w-fit scroll-mt-24 rounded-md border border-slate-200 bg-white shadow-sm"
    >
      <canvas ref={canvasRef} className="block rounded-md" />
      {dims && (
        <BboxOverlay
          renderWidth={dims.renderWidth}
          renderHeight={dims.renderHeight}
          pageWidth={dims.pageWidth}
          pageHeight={dims.pageHeight}
          highlights={highlights}
          onHover={onHover}
          onSelect={onSelect}
        />
      )}
      <span className="absolute right-2 top-2 rounded bg-slate-900/70 px-1.5 py-0.5 text-[10px] font-medium text-white">
        {pageNumber}
      </span>
    </div>
  );
}
