"use client";

import { useRouter } from "next/navigation";
import { useCallback, useRef, useState } from "react";
import { uploadFile } from "@/lib/api";
import { formatBytes } from "@/lib/format";

type Props = {
  supportedExtensions?: string[];
};

export function UploadZone({ supportedExtensions = [] }: Props) {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);

  const accept =
    supportedExtensions.length > 0
      ? supportedExtensions.join(",")
      : ".pdf,.png,.jpg,.jpeg,.md,.markdown";

  const selectFile = useCallback((file: File | undefined) => {
    if (!file) return;
    setError(null);
    setSelectedFile(file);
  }, []);

  const clearFile = useCallback(() => {
    setSelectedFile(null);
    setError(null);
  }, []);

  const process = useCallback(async () => {
    if (!selectedFile) return;
    setError(null);
    setUploading(true);
    try {
      const result = await uploadFile(selectedFile);
      router.push(`/documents/${result.document_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
      setUploading(false);
    }
  }, [selectedFile, router]);

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragging(false);
      if (uploading) return;
      selectFile(e.dataTransfer.files[0]);
    },
    [selectFile, uploading],
  );

  return (
    <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-4">
      {!selectedFile ? (
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          onClick={() => inputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              inputRef.current?.click();
            }
          }}
          role="button"
          tabIndex={0}
          className={`cursor-pointer rounded-lg border-2 border-dashed px-6 py-14 text-center transition-colors ${
            dragging
              ? "border-blue-500 bg-blue-50"
              : "border-slate-300 bg-slate-50/50 hover:border-blue-400 hover:bg-slate-50"
          }`}
        >
          <p className="text-lg font-medium text-slate-900">Drop a file here</p>
          <p className="mt-2 text-sm text-slate-500">
            or click to browse — PDF, images, or Markdown
          </p>
        </div>
      ) : (
        <div className="flex items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-blue-100 text-xs font-bold uppercase text-blue-700">
            {selectedFile.name.split(".").pop()?.slice(0, 4) ?? "file"}
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium text-slate-900">
              {selectedFile.name}
            </p>
            <p className="text-xs text-slate-500">{formatBytes(selectedFile.size)}</p>
          </div>
          <button
            type="button"
            onClick={clearFile}
            disabled={uploading}
            aria-label="Remove selected file"
            className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-slate-400 transition-colors hover:bg-slate-200 hover:text-slate-700 disabled:opacity-40"
          >
            ✕
          </button>
        </div>
      )}

      <input
        ref={inputRef}
        type="file"
        className="hidden"
        accept={accept}
        onChange={(e) => {
          selectFile(e.target.files?.[0]);
          e.target.value = "";
        }}
      />

      {error && (
        <p className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </p>
      )}

      <div className="flex items-center justify-end gap-3">
        {selectedFile && !uploading && (
          <button
            type="button"
            onClick={clearFile}
            className="text-sm font-medium text-slate-500 hover:text-slate-800"
          >
            Choose different file
          </button>
        )}
        <button
          type="button"
          onClick={() => void process()}
          disabled={!selectedFile || uploading}
          className="inline-flex items-center justify-center rounded-md bg-blue-700 px-5 py-2 text-sm font-medium text-white transition-colors hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {uploading ? "Processing…" : "Process file"}
        </button>
      </div>
    </div>
  );
}
