"use client";

import * as pdfjs from "pdfjs-dist";

// Worker is served statically from /public (copied from pdfjs-dist/build).
// Turbopack can't emit `.mjs?url` assets, so we reference it by path instead.
// If you bump pdfjs-dist, re-copy: cp node_modules/pdfjs-dist/build/pdf.worker.min.mjs public/
pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";

export { pdfjs };
export type PdfDocument = Awaited<ReturnType<typeof pdfjs.getDocument>["promise"]>;
export type PdfPage = Awaited<ReturnType<PdfDocument["getPage"]>>;

export async function loadPdf(url: string): Promise<PdfDocument> {
  return pdfjs.getDocument({ url, withCredentials: false }).promise;
}
