"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import { fetchDocumentMarkdown } from "@/lib/api";

type Props = {
  documentId: string;
};

export function MarkdownPreview({ documentId }: Props) {
  const [open, setOpen] = useState(false);
  const [markdown, setMarkdown] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function toggle() {
    if (open) {
      setOpen(false);
      return;
    }
    setOpen(true);
    if (markdown !== null) return;
    setLoading(true);
    setError(null);
    try {
      const result = await fetchDocumentMarkdown(documentId);
      setMarkdown(result.markdown);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Markdown");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div>
      <button
        type="button"
        onClick={() => void toggle()}
        className="text-sm font-medium text-blue-700 hover:text-blue-800"
      >
        {open ? "Hide markdown" : "Show markdown preview"}
      </button>
      {open && (
        <div className="prose prose-slate mt-4 max-h-[28rem] max-w-none overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm prose-headings:text-slate-900 prose-p:text-slate-700">
          {loading && <p>Loading Markdown…</p>}
          {error && <p className="text-red-700">{error}</p>}
          {markdown !== null && <ReactMarkdown>{markdown}</ReactMarkdown>}
        </div>
      )}
    </div>
  );
}
