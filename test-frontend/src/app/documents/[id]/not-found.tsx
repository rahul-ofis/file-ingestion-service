import Link from "next/link";

export default function DocumentNotFound() {
  return (
    <div className="mx-auto max-w-lg px-4 py-20 text-center">
      <h1 className="text-xl font-semibold text-slate-900">Document not found</h1>
      <p className="mt-2 text-slate-600">
        The document may have been deleted or the API is unavailable.
      </p>
      <Link
        href="/documents"
        className="mt-6 inline-block text-sm font-medium text-blue-700 hover:text-blue-800"
      >
        ← Back to documents
      </Link>
    </div>
  );
}
