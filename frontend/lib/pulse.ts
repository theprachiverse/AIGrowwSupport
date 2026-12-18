import type { WeeklyRunDetail, RepeatedQuestionSignal } from "@/lib/types";

export function weekCode(isoYear: number, isoWeek: number): string {
  return `${isoYear}-W${String(isoWeek).padStart(2, "0")}`;
}

export function parseWeekParam(param: string): { iso_year: number; iso_week: number } | null {
  const m = /^(\d{4})-W(\d{1,2})$/i.exec(param);
  if (!m) return null;
  return { iso_year: Number(m[1]), iso_week: Number(m[2]) };
}

export function formatRunStatus(status: string): string {
  return status
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

export type RunTone = "ok" | "bad" | "pending";

export function runTone(status: string): RunTone {
  if (status === "completed") return "ok";
  if (status === "needs_attention" || status === "failed") return "bad";
  return "pending";
}

/** The API sends the repeated-question signals structured; there is no need to parse them out of the pulse text. */
export function repeatedQuestions(run: Pick<WeeklyRunDetail, "repeated_questions">): RepeatedQuestionSignal[] {
  return run.repeated_questions ?? [];
}
