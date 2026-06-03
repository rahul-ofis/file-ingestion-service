"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";

type Props = {
  markdown: string;
};

export function MarkdownPreview({ markdown }: Props) {
  const [open, setOpen] = useState(false);

  return (
    <div>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="text-sm font-medium text-blue-700 hover:text-blue-800"
      >
        {open ? "Hide markdown" : "Show markdown preview"}
      </button>
      {open && (
        <div className="prose prose-slate mt-4 max-h-[28rem] max-w-none overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm prose-headings:text-slate-900 prose-p:text-slate-700">
          <ReactMarkdown>{markdown}</ReactMarkdown>
        </div>
      )}
    </div>
  );
}
