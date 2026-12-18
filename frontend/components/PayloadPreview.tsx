"use client";

import React, { useState } from "react";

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
  const [copied, setCopied] = useState(false);

  const shortHash =
    payloadHash.length > 16
      ? `${payloadHash.slice(0, 8)}...${payloadHash.slice(-4)}`
      : payloadHash;

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(payload);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  if (variant === "email") {
    return (
      <div className="rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low p-4 flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
            {label}
          </span>
          <div className="flex items-center gap-2">
            <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
              sha256:{shortHash}
            </span>
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-sm border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface font-label text-label-sm"
            >
              <span className="material-symbols-outlined text-[13px]" aria-hidden="true">
                {copied ? "check" : "content_copy"}
              </span>
              <span>{copied ? "Copied" : "Copy"}</span>
            </button>
          </div>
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
        <div className="flex items-center gap-2.5">
          <span className="font-mono text-mono-xs text-dark-primary tabular-nums">
            sha256:{shortHash}
          </span>
          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-sm border border-dark-outline bg-dark-surface-container text-dark-on-surface-variant hover:text-dark-on-surface font-label text-label-sm"
          >
            <span className="material-symbols-outlined text-[13px]" aria-hidden="true">
              {copied ? "check" : "content_copy"}
            </span>
            <span>{copied ? "Copied" : "Copy"}</span>
          </button>
        </div>
      </div>
      <pre className="font-mono text-mono-sm text-dark-on-surface whitespace-pre-wrap overflow-x-auto">
        {payload}
      </pre>
    </div>
  );
}
