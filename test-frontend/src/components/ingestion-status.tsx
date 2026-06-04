"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

type Props = {
  status: string;
  failureMessage: string | null;
};

export function IngestionStatus({ status, failureMessage }: Props) {
  const router = useRouter();

  useEffect(() => {
    if (status !== "pending" && status !== "processing") return;
    const timer = window.setInterval(() => router.refresh(), 2000);
    return () => window.clearInterval(timer);
  }, [router, status]);

  if (status === "completed") return null;

  const failed = status === "failed";
  return (
    <div
      className={`rounded-lg border px-4 py-3 text-sm ${
        failed
          ? "border-red-200 bg-red-50 text-red-800"
          : "border-blue-200 bg-blue-50 text-blue-900"
      }`}
      role="status"
    >
      <p className="font-medium">
        {failed ? "Ingestion failed" : `Ingestion ${status}…`}
      </p>
      <p className="mt-1">
        {failed
          ? failureMessage || "The source and generated artifacts were cleaned up."
          : "This page refreshes automatically while processing continues."}
      </p>
    </div>
  );
}
