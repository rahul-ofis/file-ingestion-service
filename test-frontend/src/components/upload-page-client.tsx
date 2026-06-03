"use client";

import { useEffect, useState } from "react";
import { fetchHealth } from "@/lib/api";
import { UploadZone } from "@/components/upload-zone";

export function UploadPageClient() {
  const [extensions, setExtensions] = useState<string[]>([]);

  useEffect(() => {
    fetchHealth()
      .then((d) => setExtensions(d.supported_extensions ?? []))
      .catch(() => setExtensions([]));
  }, []);

  return <UploadZone supportedExtensions={extensions} />;
}
