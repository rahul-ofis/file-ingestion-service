"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { absoluteApiUrl, fetchFileLinks } from "@/lib/api";
import { loadPdf, type PdfDocument } from "@/lib/pdf";
import type { ChunkRecord } from "@/lib/types";
import { PdfPage } from "./pdf-page";
import type { Highlight } from "./bbox-overlay";

type Props = {
  documentId: string;
  mediaType: string;
  chunks: ChunkRecord[];
};

const PAGE_WIDTH = 720;

export function DocumentViewer({ documentId, mediaType, chunks }: Props) {
  const isPdf = mediaType === "application/pdf";

  const [pdf, setPdf] = useState<PdfDocument | null>(null);
  const [numPages, setNumPages] = useState(0);
  const [loading, setLoading] = useState(isPdf);
  const [error, setError] = useState<string | null>(null);

  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const pageRefs = useRef(new Map<number, HTMLDivElement>());
  const chunkRefs = useRef(new Map<string, HTMLLIElement>());

  // Map page → highlights for the rendered overlay.
  const highlightsByPage = useMemo(() => {
    const map = new Map<number, Highlight[]>();
    for (const chunk of chunks) {
      for (const b of chunk.location.bboxes ?? []) {
        const list = map.get(b.page) ?? [];
        list.push({
          chunkId: chunk.chunk_id,
          chunkIndex: chunk.chunk_index,
          bbox: b.bbox,
          selected: chunk.chunk_id === selectedId,
          hovered: chunk.chunk_id === hoveredId,
        });
        map.set(b.page, list);
      }
    }
    return map;
  }, [chunks, selectedId, hoveredId]);

  useEffect(() => {
    if (!isPdf) return;
    let cancelled = false;
    let doc: PdfDocument | null = null;

    void (async () => {
      try {
        const links = await fetchFileLinks(documentId, 900);
        const doc_ = await loadPdf(absoluteApiUrl(links.source_url));
        if (cancelled) {
          void doc_.destroy();
          return;
        }
        doc = doc_;
        setPdf(doc_);
        setNumPages(doc_.numPages);
      } catch (e) {
        if (!cancelled)
          setError(e instanceof Error ? e.message : "Failed to load preview");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();

    return () => {
      cancelled = true;
      void doc?.destroy();
    };
  }, [documentId, isPdf]);

  const registerPageRef = useCallback(
    (page: number, el: HTMLDivElement | null) => {
      if (el) pageRefs.current.set(page, el);
      else pageRefs.current.delete(page);
    },
    [],
  );

  const selectChunk = useCallback((chunkId: string) => {
    setSelectedId(chunkId);
    chunkRefs.current
      .get(chunkId)
      ?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, []);

  const focusChunkOnPage = useCallback(
    (chunkId: string) => {
      setSelectedId(chunkId);
      const chunk = chunks.find((c) => c.chunk_id === chunkId);
      const page = chunk?.location.bboxes?.[0]?.page;
      if (page != null)
        pageRefs.current
          .get(page)
          ?.scrollIntoView({ behavior: "smooth", block: "center" });
    },
    [chunks],
  );

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_22rem]">
      {/* Preview pane */}
      <div className="min-w-0 rounded-xl border border-slate-200 bg-slate-100/60 p-4">
        {!isPdf && (
          <p className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
            Inline page preview is available for PDF sources. This document is{" "}
            <span className="font-mono">{mediaType}</span> — see the Markdown and
            Files tabs.
          </p>
        )}
        {isPdf && loading && (
          <div className="flex h-64 items-center justify-center text-sm text-slate-500">
            Loading preview…
          </div>
        )}
        {isPdf && error && (
          <p className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
            {error}
          </p>
        )}
        {isPdf && pdf && (
          <div className="flex flex-col gap-4">
            {Array.from({ length: numPages }, (_, i) => i + 1).map((page) => (
              <PdfPage
                key={page}
                pdf={pdf}
                pageNumber={page}
                width={PAGE_WIDTH}
                highlights={highlightsByPage.get(page) ?? []}
                onHover={setHoveredId}
                onSelect={focusChunkOnPage}
                registerRef={registerPageRef}
              />
            ))}
          </div>
        )}
      </div>

      {/* Chunk pane */}
      <aside className="lg:sticky lg:top-6 lg:max-h-[calc(100vh-3rem)] lg:self-start">
        <div className="flex h-full flex-col rounded-xl border border-slate-200 bg-white">
          <div className="border-b border-slate-100 px-4 py-3">
            <h3 className="text-sm font-semibold text-slate-900">
              Chunks{" "}
              <span className="font-normal text-slate-400">({chunks.length})</span>
            </h3>
            <p className="mt-0.5 text-xs text-slate-500">
              Hover to highlight · click to locate on page
            </p>
          </div>
          <ul className="flex-1 divide-y divide-slate-100 overflow-y-auto">
            {chunks.map((chunk) => {
              const active = chunk.chunk_id === selectedId;
              const hovered = chunk.chunk_id === hoveredId;
              const located = (chunk.location.bboxes?.length ?? 0) > 0;
              return (
                <li
                  key={chunk.chunk_id}
                  ref={(el) => {
                    if (el) chunkRefs.current.set(chunk.chunk_id, el);
                    else chunkRefs.current.delete(chunk.chunk_id);
                  }}
                  onMouseEnter={() => setHoveredId(chunk.chunk_id)}
                  onMouseLeave={() => setHoveredId(null)}
                  onClick={() =>
                    isPdf && located
                      ? focusChunkOnPage(chunk.chunk_id)
                      : selectChunk(chunk.chunk_id)
                  }
                  className={`cursor-pointer px-4 py-3 transition-colors ${
                    active
                      ? "bg-blue-50"
                      : hovered
                        ? "bg-slate-50"
                        : "bg-white"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="rounded bg-blue-100 px-2 py-0.5 text-xs font-semibold text-blue-800">
                      #{chunk.chunk_index}
                    </span>
                    {!located && (
                      <span className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                        no bbox
                      </span>
                    )}
                  </div>
                  <p className="mt-1.5 line-clamp-3 text-xs leading-relaxed text-slate-600">
                    {chunk.text}
                  </p>
                  <div className="mt-2 text-xs">
                    <Link
                      href={`/documents/${documentId}/chunks/${chunk.chunk_id}`}
                      onClick={(e) => e.stopPropagation()}
                      className="font-medium text-blue-700 hover:text-blue-800"
                    >
                      Details →
                    </Link>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      </aside>
    </div>
  );
}
