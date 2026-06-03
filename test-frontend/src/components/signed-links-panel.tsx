"use client";

import { useState } from "react";
import { absoluteApiUrl, fetchFileLinks } from "@/lib/api";
import type { FileLinksResponse } from "@/lib/types";
import { formatDate } from "@/lib/format";

type Props = {
  documentId: string;
};

export function SignedLinksPanel({ documentId }: Props) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [links, setLinks] = useState<FileLinksResponse | null>(null);
  const [ttl, setTtl] = useState(300);

  async function loadLinks() {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchFileLinks(documentId, ttl);
      setLinks(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load links");
      setLinks(null);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-sm text-slate-600">
          Link TTL (seconds)
          <input
            type="number"
            min={30}
            max={900}
            value={ttl}
            onChange={(e) => setTtl(Number(e.target.value))}
            className="w-28 rounded-md border border-slate-300 px-3 py-1.5 text-slate-900"
          />
        </label>
        <button
          type="button"
          onClick={() => void loadLinks()}
          disabled={loading}
          className="rounded-md bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800 disabled:opacity-50"
        >
          {loading ? "Generating…" : "Get signed links"}
        </button>
      </div>
      {error && (
        <p className="text-sm text-red-700">{error}</p>
      )}
      {links && (
        <div className="space-y-3 text-sm">
          <p className="text-slate-600">
            Expires {formatDate(links.expires_at)} ({links.expires_in}s)
          </p>
          <div>
            <p className="font-medium text-slate-800">Source file</p>
            <a
              href={absoluteApiUrl(links.source_url)}
              target="_blank"
              rel="noopener noreferrer"
              className="break-all text-blue-700 hover:underline"
            >
              Open source ({links.media_type})
            </a>
          </div>
          {links.image_urls.length > 0 && (
            <div>
              <p className="font-medium text-slate-800">Extracted images</p>
              <ul className="mt-2 space-y-2">
                {links.image_urls.map((img) => (
                  <li key={img.filename}>
                    <a
                      href={absoluteApiUrl(img.url)}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-blue-700 hover:underline"
                    >
                      {img.filename}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
