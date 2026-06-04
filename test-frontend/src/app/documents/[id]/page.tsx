import Link from "next/link";
import { notFound } from "next/navigation";
import { DeleteDocumentButton } from "@/components/delete-document-button";
import { MarkdownPreview } from "@/components/markdown-preview";
import { IngestionStatus } from "@/components/ingestion-status";
import { SignedLinksPanel } from "@/components/signed-links-panel";
import { DocumentTabs } from "@/components/viewer/document-tabs";
import { DocumentViewer } from "@/components/viewer/document-viewer";
import { Badge } from "@/components/ui/status-badge";
import { Card } from "@/components/ui/card";
import { statusTone } from "@/lib/colors";
import { fetchDocument, fetchDocumentChunks } from "@/lib/api";
import { formatDate } from "@/lib/format";

type Props = {
  params: Promise<{ id: string }>;
};

export default async function DocumentPage({ params }: Props) {
  const { id } = await params;

  let documentRes;
  let chunks: Awaited<ReturnType<typeof fetchDocumentChunks>>["chunks"] = [];
  try {
    documentRes = await fetchDocument(id);
    if (documentRes.document.status === "completed") {
      const chunksRes = await fetchDocumentChunks(id);
      chunks = chunksRes.chunks;
    }
  } catch {
    notFound();
  }

  const doc = documentRes.document;
  const completed = doc.status === "completed";

  const meta: { label: string; value: string; tone?: boolean }[] = [
    { label: "Source", value: doc.source_type ?? "—" },
    { label: "Media type", value: doc.media_type },
    { label: "Pages", value: doc.page_count ? String(doc.page_count) : "—" },
    { label: "Chunks", value: String(chunks.length) },
    { label: "Created", value: formatDate(doc.created_at) },
    { label: "Updated", value: formatDate(doc.updated_at) },
  ];

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <nav className="mb-5 text-sm text-slate-500">
        <Link href="/documents" className="text-blue-700 hover:text-blue-800">
          Documents
        </Link>
        <span className="mx-2">/</span>
        <span className="text-slate-700">{doc.file_name}</span>
      </nav>

      <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="truncate text-2xl font-semibold text-slate-900">
              {doc.file_name}
            </h1>
            <Badge tone={statusTone(doc.status)} dot>
              {doc.status}
            </Badge>
          </div>
          <p className="mt-1 font-mono text-xs text-slate-500">{doc.document_id}</p>
        </div>
        <DeleteDocumentButton
          documentId={doc.document_id}
          fileName={doc.file_name}
        />
      </div>

      {/* Compact metadata bar */}
      <dl className="mb-6 grid grid-cols-2 gap-x-6 gap-y-3 rounded-xl border border-slate-200 bg-white px-5 py-4 text-sm sm:grid-cols-3 lg:grid-cols-6">
        {meta.map((m) => (
          <div key={m.label} className="min-w-0">
            <dt className="text-xs text-slate-500">{m.label}</dt>
            <dd className="mt-0.5 truncate font-medium capitalize text-slate-900">
              {m.value}
            </dd>
          </div>
        ))}
      </dl>

      {doc.unreadable_pages.length > 0 && (
        <p className="mb-6 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-800">
          Unreadable pages: {doc.unreadable_pages.join(", ")}
        </p>
      )}

      {!completed && (
        <IngestionStatus
          documentId={doc.document_id}
          initialStatus={doc.status}
          initialStage={doc.ingestion_stage}
          initialCompletedStages={doc.completed_stages}
          initialMessage={doc.status_message}
          initialFailureCode={doc.failure_code}
          initialFailureStage={doc.failure_stage}
          initialFailureMessage={doc.failure_message}
        />
      )}

      {completed && (
        <DocumentTabs
          tabs={[
            {
              key: "preview",
              label: "Preview",
              content: (
                <DocumentViewer
                  documentId={doc.document_id}
                  mediaType={doc.media_type}
                  chunks={chunks}
                />
              ),
            },
            {
              key: "markdown",
              label: "Markdown",
              content: (
                <Card title="Converted markdown">
                  <MarkdownPreview documentId={doc.document_id} />
                </Card>
              ),
            },
            {
              key: "files",
              label: "Files",
              content: (
                <Card
                  title="Signed file links"
                  description="Short-lived URLs to download the original source and extracted images."
                >
                  <SignedLinksPanel documentId={doc.document_id} />
                </Card>
              ),
            },
          ]}
        />
      )}
    </div>
  );
}
