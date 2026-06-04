"use client";

import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import { fetchDocumentMarkdown } from "@/lib/api";

type Props = {
  documentId: string;
};

export function MarkdownPreview({ documentId }: Props) {
  const [markdown, setMarkdown] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchDocumentMarkdown(documentId)
      .then((result) => {
        if (!cancelled) setMarkdown(result.markdown);
      })
      .catch((err) => {
        if (!cancelled)
          setError(err instanceof Error ? err.message : "Failed to load Markdown");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [documentId]);

  return (
    <div className="prose prose-slate max-h-[40rem] max-w-none overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm prose-headings:text-slate-900 prose-p:text-slate-700">
      {loading && <p>Loading Markdown…</p>}
      {error && <p className="text-red-700">{error}</p>}
      {markdown !== null && <ReactMarkdown>{markdown}</ReactMarkdown>}
    </div>
  );
}
