import Link from "next/link";
import { notFound } from "next/navigation";
import { Card } from "@/components/ui/card";
import { ChunkLocator } from "@/components/viewer/chunk-locator";
import { fetchChunk, fetchChunkEmbedding, fetchDocument } from "@/lib/api";
import { embeddingPreview, formatLocationSummary } from "@/lib/format";

type Props = {
  params: Promise<{ id: string; chunkId: string }>;
};

export default async function ChunkPage({ params }: Props) {
  const { id, chunkId } = await params;

  let chunkRes;
  let embeddingRes;
  let fileName = "Document";
  let mediaType = "";
  try {
    [chunkRes, embeddingRes] = await Promise.all([
      fetchChunk(chunkId),
      fetchChunkEmbedding(chunkId),
    ]);
    if (chunkRes.chunk.document_id !== id) {
      notFound();
    }
    const docRes = await fetchDocument(id);
    fileName = docRes.document.file_name;
    mediaType = docRes.document.media_type;
  } catch {
    notFound();
  }

  const chunk = chunkRes.chunk;

  return (
    <div className="mx-auto max-w-4xl px-4 py-10 sm:px-6">
      <nav className="mb-6 text-sm text-slate-500">
        <Link href="/documents" className="text-blue-700 hover:text-blue-800">
          Documents
        </Link>
        <span className="mx-2">/</span>
        <Link
          href={`/documents/${id}`}
          className="text-blue-700 hover:text-blue-800"
        >
          {fileName}
        </Link>
        <span className="mx-2">/</span>
        <span className="text-slate-700">Chunk #{chunk.chunk_index}</span>
      </nav>

      <h1 className="text-2xl font-semibold text-slate-900">
        Chunk #{chunk.chunk_index}
      </h1>
      <p className="mt-1 font-mono text-xs text-slate-500">{chunk.chunk_id}</p>

      <div className="mt-8 space-y-6">
        <Card title="Location" description={formatLocationSummary(chunk.location)}>
          <ChunkLocator
            documentId={id}
            mediaType={mediaType}
            bboxes={chunk.location.bboxes ?? []}
          />
          <details className="mt-4">
            <summary className="cursor-pointer text-xs font-medium text-slate-500 hover:text-slate-700">
              Raw location JSON
            </summary>
            <pre className="mt-2 overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-4 font-mono text-xs text-slate-700">
              {JSON.stringify(chunk.location, null, 2)}
            </pre>
          </details>
        </Card>

        <Card title="Embedding">
          <p className="font-mono text-sm text-indigo-700">
            {embeddingPreview(embeddingRes.embedding)}
          </p>
        </Card>

        <Card title="Full text">
          <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-800">
            {chunk.text}
          </p>
        </Card>
      </div>
    </div>
  );
}
