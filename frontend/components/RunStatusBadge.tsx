import React from "react";
import { StatusPill, type Tone } from "@/components/ui";
import { formatRunStatus, runTone, type RunTone } from "@/lib/pulse";

const TONE: Record<RunTone, Tone> = { ok: "ok", bad: "bad", pending: "warn" };

export function RunStatusBadge({ status }: { status: string }) {
  return (
    <span role="status">
      <StatusPill tone={TONE[runTone(status)]}>{formatRunStatus(status)}</StatusPill>
    </span>
  );
}
