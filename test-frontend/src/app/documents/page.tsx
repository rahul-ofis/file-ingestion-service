import Link from "next/link";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/status-badge";
import { statusTone } from "@/lib/colors";
import { fetchDocuments } from "@/lib/api";
import { formatDate } from "@/lib/format";

export default async function DocumentsPage() {
  let documents: Awaited<ReturnType<typeof fetchDocuments>>["documents"] = [];
  let error: string | null = null;

  try {
    const res = await fetchDocuments();
    documents = res.documents;
  } catch (e) {
    error = e instanceof Error ? e.message : "Failed to load documents";
  }

  return (
    <div className="mx-auto max-w-4xl px-4 py-10 sm:px-6">
      <div className="mb-8 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Documents
          </h1>
          <p className="mt-2 text-slate-600">
            Browse ingested files stored in the database.
          </p>
        </div>
        <Link
          href="/"
          className="inline-flex items-center justify-center rounded-md bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800"
        >
          Upload new file
        </Link>
      </div>

      {error && (
        <p className="mb-6 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </p>
      )}

      <Card
        title={
          documents.length > 0
            ? `${documents.length} document${documents.length === 1 ? "" : "s"}`
            : "No documents yet"
        }
        description={
          documents.length === 0 && !error
            ? "Upload a file to see it listed here."
            : undefined
        }
      >
        {documents.length === 0 ? (
          !error && (
            <Link
              href="/"
              className="text-sm font-medium text-blue-700 hover:text-blue-800"
            >
              Go to upload →
            </Link>
          )
        ) : (
          <div className="overflow-x-auto -mx-5 px-5">
            <table className="w-full min-w-[32rem] text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="pb-3 pr-4 font-medium">File</th>
                  <th className="pb-3 pr-4 font-medium">Type</th>
                  <th className="pb-3 pr-4 font-medium">Pages</th>
                  <th className="pb-3 pr-4 font-medium">Chunks</th>
                  <th className="pb-3 pr-4 font-medium">Status</th>
                  <th className="pb-3 pr-4 font-medium">Uploaded</th>
                  <th className="pb-3 font-medium" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {documents.map((doc) => (
                  <tr
                    key={doc.document_id}
                    className="text-slate-800 transition-colors hover:bg-slate-50"
                  >
                    <td className="py-3 pr-4">
                      <Link
                        href={`/documents/${doc.document_id}`}
                        className="font-medium text-slate-900 hover:text-blue-700"
                      >
                        {doc.file_name}
                      </Link>
                      <p className="mt-0.5 font-mono text-xs text-slate-400">
                        {doc.document_id.slice(0, 8)}…
                      </p>
                    </td>
                    <td className="py-3 pr-4">
                      <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium uppercase text-slate-600 ring-1 ring-inset ring-slate-200">
                        {doc.source_type ?? "—"}
                      </span>
                    </td>
                    <td className="py-3 pr-4 text-slate-600">
                      {doc.page_count || "—"}
                    </td>
                    <td className="py-3 pr-4 text-slate-600">{doc.chunk_count}</td>
                    <td className="py-3 pr-4">
                      <Badge tone={statusTone(doc.status)} dot>
                        {doc.status}
                      </Badge>
                    </td>
                    <td className="py-3 pr-4 text-slate-600">
                      {formatDate(doc.created_at)}
                    </td>
                    <td className="py-3 text-right">
                      <Link
                        href={`/documents/${doc.document_id}`}
                        className="font-medium text-blue-700 hover:text-blue-800"
                      >
                        Open →
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
