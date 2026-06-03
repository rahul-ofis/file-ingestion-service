import { HealthBanner } from "@/components/health-banner";
import { Card } from "@/components/ui/card";
import { UploadPageClient } from "@/components/upload-page-client";

export default function UploadPage() {
  return (
    <div className="mx-auto max-w-3xl px-4 py-10 sm:px-6">
      <div className="mb-8">
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
          Upload
        </h1>
        <p className="mt-2 text-slate-600">
          Upload PDFs, images, or Markdown. The API converts, chunks, and stores
          embeddings in PostgreSQL.
        </p>
      </div>
      <div className="space-y-8">
        <HealthBanner />
        <Card
          title="Upload a document"
          description="Files are converted to markdown, split into semantic chunks, and embedded."
        >
          <UploadPageClient />
        </Card>
      </div>
    </div>
  );
}
