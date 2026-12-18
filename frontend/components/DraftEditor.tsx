"use client";

import React, { useState } from "react";
import { ApiError } from "@/lib/api";
import { countSentences, countUrls, detectClientPii } from "@/lib/pii";

interface DraftEditorProps {
  initialBody: string;
  citationUrl: string;
  onSave: (newBody: string) => Promise<void>;
  onCancel: () => void;
}

export function DraftEditor({ initialBody, citationUrl, onSave, onCancel }: DraftEditorProps) {
  const [body, setBody] = useState(initialBody);
  const [saving, setSaving] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);

  const sentenceCount = countSentences(body);
  const inlineUrls = countUrls(body);
  const totalUrls = inlineUrls + (citationUrl ? 1 : 0);
  const piiMatches = detectClientPii(body);

  const handleSave = async () => {
    setServerError(null);
    setSaving(true);
    try {
      await onSave(body);
    } catch (err) {
      if (err instanceof ApiError) {
        setServerError(err.message);
      } else {
        setServerError(err instanceof Error ? err.message : "Failed to save draft");
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex flex-col gap-3">
      <textarea
        value={body}
        onChange={(e) => setBody(e.target.value)}
        rows={4}
        aria-label="Edit reply draft"
        className="w-full rounded border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container p-3 font-body text-body-md text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-1 focus:ring-light-primary dark:focus:ring-dark-primary"
      />

      {/* Live Validator Hints */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`font-mono text-mono-xs px-2 py-0.5 rounded-sm tabular-nums ${
              sentenceCount <= 3
                ? "bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container"
                : "bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container"
            }`}
          >
            {sentenceCount}/3 sentences
          </span>
          <span
            className={`font-mono text-mono-xs px-2 py-0.5 rounded-sm tabular-nums ${
              totalUrls === 1
                ? "bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container"
                : "bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container"
            }`}
          >
            {totalUrls}/1 citation
          </span>
          <span
            className={`font-mono text-mono-xs px-2 py-0.5 rounded-sm ${
              piiMatches.length === 0
                ? "bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container"
                : "bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container"
            }`}
          >
            {piiMatches.length === 0
              ? "PII clean"
              : `PII detected (${piiMatches.map((m) => m.kind).join(", ")}) — will be rejected (422)`}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onCancel}
            disabled={saving}
            className="px-3 py-1.5 rounded border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant font-label text-label-sm hover:text-light-on-surface dark:hover:text-dark-on-surface"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleSave}
            disabled={saving || !body.trim()}
            className="px-3.5 py-1.5 rounded bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-sm hover:opacity-90 disabled:opacity-50"
          >
            {saving ? "Saving..." : "Save Draft"}
          </button>
        </div>
      </div>

      {/* Server 422 PII or Validation Error Banner */}
      {serverError && (
        <div
          role="alert"
          className="rounded border border-light-error dark:border-dark-error bg-light-error-container dark:bg-dark-error-container px-3.5 py-2.5 flex items-center gap-2 text-light-on-error-container dark:text-dark-on-error-container font-body text-body-sm"
        >
          <span className="material-symbols-outlined text-title-md shrink-0" aria-hidden="true">
            error
          </span>
          <span>
            <strong>Rejected by server:</strong> {serverError}
          </span>
        </div>
      )}
    </div>
  );
}
