import Link from "next/link";

export function SiteHeader() {
  return (
    <header className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-4 sm:px-6">
        <Link href="/" className="flex items-center gap-2.5">
          <span
            className="flex h-8 w-8 items-center justify-center rounded-md bg-blue-700 text-sm font-bold text-white"
            aria-hidden
          >
            FI
          </span>
          <span className="text-sm font-semibold tracking-tight text-slate-900">
            File Ingestion
          </span>
        </Link>
        <nav className="flex items-center gap-5 text-sm">
          <Link
            href="/"
            className="font-medium text-slate-600 hover:text-blue-700"
          >
            Upload
          </Link>
          <Link
            href="/documents"
            className="font-medium text-slate-600 hover:text-blue-700"
          >
            Documents
          </Link>
        </nav>
      </div>
    </header>
  );
}
