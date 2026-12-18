import React from "react";

interface PayloadPreviewProps {
  payload: string;
  payloadHash: string;
  variant?: "terminal" | "email";
  label?: string;
}

export function PayloadPreview({
  payload,
  payloadHash,
  variant = "terminal",
  label = "EXACT MCP PAYLOAD PREVIEW · UTF-8",
}: PayloadPreviewProps) {
  const shortHash =
    payloadHash.length > 16
      ? `${payloadHash.slice(0, 8)}...${payloadHash.slice(-4)}`
      : payloadHash;

  if (variant === "email") {
    return (
      <div className="rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low p-4 flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
            {label}
          </span>
          <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
            sha256:{shortHash}
          </span>
        </div>
        <pre className="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface whitespace-pre-wrap text-pretty max-w-prose">
          {payload}
        </pre>
      </div>
    );
  }

  return (
    <div className="rounded border border-light-outline dark:border-dark-outline bg-dark-surface text-dark-on-surface p-4 flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2 pb-2 border-b border-dark-outline">
        <span className="font-mono text-mono-xs text-dark-on-surface-variant">{label}</span>
        <span className="font-mono text-mono-xs text-dark-primary tabular-nums">
          sha256:{shortHash}
        </span>
      </div>
      <pre className="font-mono text-mono-sm text-dark-on-surface whitespace-pre-wrap overflow-x-auto">
        {payload}
      </pre>
    </div>
  );
}
