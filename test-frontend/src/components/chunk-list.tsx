import Link from "next/link";
import type { ChunkRecord } from "@/lib/types";
import { formatLocationSummary } from "@/lib/format";

type Props = {
  documentId: string;
  chunks: ChunkRecord[];
};

export function ChunkList({ documentId, chunks }: Props) {
  if (chunks.length === 0) {
    return (
      <p className="text-sm text-slate-500">No chunks stored for this document.</p>
    );
  }

  return (
    <ul className="divide-y divide-slate-100">
      {chunks.map((chunk) => (
        <li key={chunk.chunk_id} className="py-4 first:pt-0 last:pb-0">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded bg-blue-100 px-2 py-0.5 text-xs font-semibold text-blue-800">
                  #{chunk.chunk_index}
                </span>
                <span className="font-mono text-xs text-slate-400">
                  {chunk.chunk_id.slice(0, 8)}…
                </span>
              </div>
              <p className="mt-2 line-clamp-3 text-sm text-slate-700">
                {chunk.text}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {formatLocationSummary(chunk.location)}
              </p>
            </div>
            <Link
              href={`/documents/${documentId}/chunks/${chunk.chunk_id}`}
              className="shrink-0 text-sm font-medium text-blue-700 hover:text-blue-800"
            >
              View details →
            </Link>
          </div>
        </li>
      ))}
    </ul>
  );
}
