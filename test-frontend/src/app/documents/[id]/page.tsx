import Link from "next/link";
import { notFound } from "next/navigation";
import { ChunkList } from "@/components/chunk-list";
import { DeleteDocumentButton } from "@/components/delete-document-button";
import { MarkdownPreview } from "@/components/markdown-preview";
import { IngestionStatus } from "@/components/ingestion-status";
import { SignedLinksPanel } from "@/components/signed-links-panel";
import { Card } from "@/components/ui/card";
import {
  fetchDocument,
  fetchDocumentChunks,
} from "@/lib/api";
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

  return (
    <div className="mx-auto max-w-4xl px-4 py-10 sm:px-6">
      <nav className="mb-6 text-sm text-slate-500">
        <Link href="/documents" className="text-blue-700 hover:text-blue-800">
          Documents
        </Link>
        <span className="mx-2">/</span>
        <span className="text-slate-700">{doc.file_name}</span>
      </nav>

      <div className="mb-8 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">{doc.file_name}</h1>
          <p className="mt-1 font-mono text-xs text-slate-500">{doc.document_id}</p>
        </div>
        <DeleteDocumentButton
          documentId={doc.document_id}
          fileName={doc.file_name}
        />
      </div>

      <div className="space-y-6">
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
        <Card title="Metadata">
          <dl className="grid gap-3 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-slate-500">Source type</dt>
              <dd className="font-medium text-slate-900">
                {doc.source_type ?? "—"}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Media type</dt>
              <dd className="font-medium text-slate-900">{doc.media_type}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Pages</dt>
              <dd className="font-medium text-slate-900">{doc.page_count || "—"}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Status</dt>
              <dd className="font-medium capitalize text-slate-900">{doc.status}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Chunks</dt>
              <dd className="font-medium text-slate-900">{chunks.length}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Created</dt>
              <dd className="font-medium text-slate-900">
                {formatDate(doc.created_at)}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Updated</dt>
              <dd className="font-medium text-slate-900">
                {formatDate(doc.updated_at)}
              </dd>
            </div>
            {doc.unreadable_pages.length > 0 && (
              <div className="sm:col-span-2">
                <dt className="text-slate-500">Unreadable pages</dt>
                <dd className="font-medium text-amber-800">
                  {doc.unreadable_pages.join(", ")}
                </dd>
              </div>
            )}
          </dl>
        </Card>

        {doc.status === "completed" && (
          <>
            <Card title="Converted markdown">
              <MarkdownPreview documentId={doc.document_id} />
            </Card>

            <Card
              title="Signed file links"
              description="Short-lived URLs to download the original source and extracted images."
            >
              <SignedLinksPanel documentId={doc.document_id} />
            </Card>

            <Card
              title="Semantic chunks"
              description="Ordered chunk text and location metadata."
            >
              <ChunkList documentId={doc.document_id} chunks={chunks} />
            </Card>
          </>
        )}
      </div>
    </div>
  );
}
