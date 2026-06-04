"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { fetchIngestionStatus } from "@/lib/api";
import type { IngestionStatusResponse } from "@/lib/types";

const STAGES = [
  ["extracting_content", "Extract content"],
  ["describing_images", "Describe images"],
  ["building_markdown", "Build Markdown"],
  ["analyzing_content", "Analyze and chunk content"],
  ["embedding_chunks", "Embed finalized chunks"],
  ["persisting_results", "Save results"],
] as const;

type Props = {
  documentId: string;
  initialStatus: IngestionStatusResponse["status"];
  initialStage: string | null;
  initialCompletedStages: string[];
  initialMessage: string | null;
  initialFailureCode: string | null;
  initialFailureStage: string | null;
  initialFailureMessage: string | null;
};

export function IngestionStatus({
  documentId,
  initialStatus,
  initialStage,
  initialCompletedStages,
  initialMessage,
  initialFailureCode,
  initialFailureStage,
  initialFailureMessage,
}: Props) {
  const router = useRouter();
  const [snapshot, setSnapshot] = useState<IngestionStatusResponse>({
    document_id: documentId,
    status: initialStatus,
    stage: initialStage,
    completed_stages: initialCompletedStages,
    message: initialMessage,
    progress: { current: null, total: null, unit: null, percent: null },
    failure_code: initialFailureCode,
    failure_stage: initialFailureStage,
    failure_message: initialFailureMessage,
    started_at: null,
    updated_at: null,
    completed_at: null,
  });
  const [pollError, setPollError] = useState<string | null>(null);

  useEffect(() => {
    if (snapshot.status === "completed" || snapshot.status === "failed") return;
    let cancelled = false;
    let timer: number | undefined;

    async function poll() {
      try {
        const next = await fetchIngestionStatus(documentId);
        if (cancelled) return;
        setSnapshot(next);
        setPollError(null);
        if (next.status === "completed" || next.status === "failed") {
          router.refresh();
          return;
        }
      } catch (err) {
        if (!cancelled) {
          setPollError(err instanceof Error ? err.message : "Could not refresh status");
        }
      }
      if (!cancelled) timer = window.setTimeout(() => void poll(), 1500);
    }

    timer = window.setTimeout(() => void poll(), 500);
    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [documentId, router, snapshot.status]);

  if (snapshot.status === "completed") return null;

  const failed = snapshot.status === "failed";
  const hasProgress =
    snapshot.progress.current !== null && snapshot.progress.total !== null;

  return (
    <div
      className={`rounded-xl border p-5 ${
        failed
          ? "border-red-200 bg-red-50"
          : "border-blue-200 bg-blue-50"
      }`}
      role="status"
    >
      <div className={failed ? "text-red-900" : "text-blue-950"}>
        <p className="font-semibold">
          {failed
            ? "Ingestion failed"
            : snapshot.status === "queued"
              ? "Queued for ingestion"
              : "Processing document"}
        </p>
        <p className="mt-1 text-sm">
          {failed
            ? snapshot.failure_message || "Generated artifacts were cleaned up."
            : snapshot.message || "Preparing document ingestion"}
        </p>
        {failed && snapshot.failure_code && (
          <p className="mt-2 font-mono text-xs text-red-700">
            {snapshot.failure_code}
          </p>
        )}
      </div>

      {!failed && hasProgress && (
        <div className="mt-4">
          <div className="mb-1 flex justify-between text-xs text-blue-800">
            <span>
              {snapshot.progress.current} / {snapshot.progress.total}{" "}
              {snapshot.progress.unit}
            </span>
            <span>{snapshot.progress.percent}%</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-blue-200">
            <div
              className="h-full rounded-full bg-blue-700 transition-all"
              style={{ width: `${snapshot.progress.percent ?? 0}%` }}
            />
          </div>
        </div>
      )}

      <ol className="mt-5 grid gap-2 text-sm sm:grid-cols-2">
        {STAGES.map(([stage, label]) => {
          const isFailure = failed && snapshot.failure_stage === stage;
          const isActive = !failed && snapshot.stage === stage;
          const isDone = snapshot.completed_stages.includes(stage);
          return (
            <li
              key={stage}
              className={`flex items-center gap-2 ${
                isFailure
                  ? "font-medium text-red-800"
                  : isActive
                    ? "font-medium text-blue-900"
                    : isDone
                      ? "text-emerald-700"
                      : "text-slate-500"
              }`}
            >
              <span aria-hidden="true">
                {isFailure ? "×" : isDone ? "✓" : isActive ? "●" : "○"}
              </span>
              {label}
            </li>
          );
        })}
        {snapshot.stage === "cleaning_up" && (
          <li className="flex items-center gap-2 font-medium text-amber-800">
            <span aria-hidden="true">●</span>
            Clean up generated artifacts
          </li>
        )}
      </ol>

      {pollError && <p className="mt-4 text-xs text-amber-800">{pollError}</p>}
    </div>
  );
}
