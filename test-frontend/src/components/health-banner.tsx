"use client";

import { useEffect, useState } from "react";
import { fetchHealth } from "@/lib/api";

export function HealthBanner() {
  const [status, setStatus] = useState<"loading" | "ok" | "error">("loading");
  const [extensions, setExtensions] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchHealth()
      .then((data) => {
        if (cancelled) return;
        setStatus(data.status === "ok" ? "ok" : "error");
        setExtensions(data.supported_extensions ?? []);
      })
      .catch((err: Error) => {
        if (cancelled) return;
        setStatus("error");
        setError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div
      className={`rounded-lg border px-4 py-3 text-sm ${
        status === "ok"
          ? "border-blue-200 bg-blue-50 text-blue-900"
          : status === "loading"
            ? "border-slate-200 bg-slate-50 text-slate-600"
            : "border-red-200 bg-red-50 text-red-800"
      }`}
      role="status"
    >
      {status === "loading" && <p>Checking API health…</p>}
      {status === "ok" && (
        <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
          <p className="font-medium">API connected</p>
          <p className="text-blue-800/80">
            Supported:{" "}
            <span className="font-mono text-xs">
              {extensions.join(", ") || "—"}
            </span>
          </p>
        </div>
      )}
      {status === "error" && (
        <p>
          <span className="font-medium">API unreachable.</span>{" "}
          {error ?? "Start the FastAPI service on port 8000."}
        </p>
      )}
    </div>
  );
}
