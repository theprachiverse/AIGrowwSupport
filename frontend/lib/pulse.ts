import type { WeeklyRunDetail, WeeklyRunSummary, RepeatedQuestionSignal } from "@/lib/types";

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

// ---------- Approval summary (derived from the run's own actions; nothing is invented) ----------

export type ApprovalTone = "ok" | "warn" | "bad" | "neutral";

export interface ApprovalSummary {
  total: number;
  awaiting: number;
  executed: number;
  rejected: number;
  /** Anything else: approved/executing, needs verification, failed, expired. */
  other: number;
  tone: ApprovalTone;
  label: string;
}

export function approvalSummary(actions: Pick<WeeklyRunDetail, "actions">["actions"]): ApprovalSummary {
  const count = (...statuses: string[]) => actions.filter((a) => statuses.includes(a.status)).length;
  const total = actions.length;
  const awaiting = count("awaiting_approval");
  const executed = count("executed");
  const rejected = count("rejected");
  const other = total - awaiting - executed - rejected;

  if (total === 0) return { total, awaiting, executed, rejected, other, tone: "neutral", label: "No actions yet" };
  if (awaiting > 0) {
    return {
      total, awaiting, executed, rejected, other, tone: "warn",
      label: `${awaiting} of ${total} awaiting approval`,
    };
  }
  if (other > 0) {
    return { total, awaiting, executed, rejected, other, tone: "warn", label: `${other} of ${total} need follow-up` };
  }
  if (rejected > 0) {
    return {
      total, awaiting, executed, rejected, other, tone: rejected === total ? "bad" : "neutral",
      label: rejected === total ? "All actions rejected" : `${executed} executed · ${rejected} rejected`,
    };
  }
  return { total, awaiting, executed, rejected, other, tone: "ok", label: `All ${total} actions executed` };
}

export function actionStatusTone(status: string): ApprovalTone {
  if (status === "executed") return "ok";
  if (status === "rejected" || status === "failed" || status === "expired") return "bad";
  return "warn";
}

export function actionStatusLabel(status: string): string {
  if (status === "awaiting_approval") return "Awaiting approval";
  if (status === "executed") return "Approved & executed";
  return formatRunStatus(status);
}

const ACTION_LABELS: Record<string, string> = {
  GDOC_APPEND_PULSE: "Append pulse to Google Doc",
  GMAIL_DRAFT_PULSE: "Create Gmail draft for Growth",
  GMAIL_SEND_PULSE: "Send pulse email",
  GDOC_APPEND_EXPLAINER: "Append explainer to Google Doc",
  PUBLISH_CANONICAL_EXPLAINER: "Publish canonical explainer",
};

export function actionTypeLabel(type: string): string {
  return ACTION_LABELS[type] ?? formatRunStatus(type.toLowerCase());
}

/** Whether the run's linked explainer is live, waiting on a person, or neither. Read from the run, not guessed. */
export function explainerResolution(
  run: Pick<WeeklyRunDetail, "explainer" | "actions">
): { tone: ApprovalTone; label: string } {
  if (!run.explainer) return { tone: "neutral", label: "No explainer drafted" };
  const publish = run.actions.find((a) => a.type === "PUBLISH_CANONICAL_EXPLAINER");
  if (run.explainer.status === "published" || publish?.status === "executed") {
    return { tone: "ok", label: "Explainer published" };
  }
  if (publish?.status === "rejected") return { tone: "bad", label: "Explainer rejected" };
  if (publish?.status === "awaiting_approval" || run.explainer.status === "pending_approval") {
    return { tone: "warn", label: "Explainer awaiting approval" };
  }
  return { tone: "neutral", label: "Explainer drafted" };
}

// ---------- Period ----------

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Monday–Sunday of an ISO week, e.g. "30 Nov – 6 Dec 2026". Used only when the run carries no date_range of its own. */
export function isoWeekRange(isoYear: number, isoWeek: number): string {
  // Jan 4th is always in ISO week 1.
  const jan4 = new Date(Date.UTC(isoYear, 0, 4));
  const jan4Dow = jan4.getUTCDay() || 7;
  const monday = new Date(jan4.getTime() + ((isoWeek - 1) * 7 - (jan4Dow - 1)) * 86_400_000);
  const sunday = new Date(monday.getTime() + 6 * 86_400_000);
  const fmt = (d: Date) => `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
  return `${fmt(monday)} – ${fmt(sunday)} ${sunday.getUTCFullYear()}`;
}

export function runPeriod(run: Pick<WeeklyRunSummary, "iso_year" | "iso_week" | "stats">): string {
  const given = run.stats?.date_range;
  return typeof given === "string" && given.trim() ? given : isoWeekRange(run.iso_year, run.iso_week);
}

/** ISO 8601 week of a date (UTC): the week containing its Thursday. */
export function isoWeekOf(d: Date): { iso_year: number; iso_week: number } {
  const t = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()));
  const day = t.getUTCDay() || 7; // Mon=1 .. Sun=7
  t.setUTCDate(t.getUTCDate() + 4 - day); // the Thursday of this week
  const yearStart = new Date(Date.UTC(t.getUTCFullYear(), 0, 1));
  return { iso_year: t.getUTCFullYear(), iso_week: Math.ceil(((t.getTime() - yearStart.getTime()) / 86400000 + 1) / 7) };
}

/** The week the weekly loop reports on by default: the ISO week before the one containing `now`. */
export function previousIsoWeek(now: Date = new Date()): { iso_year: number; iso_week: number } {
  return isoWeekOf(new Date(now.getTime() - 7 * 86400000));
}

/** Where /pulse should land: the newest run's week, else last week (never a hard-coded week). */
export function defaultPulseWeek(runs: Pick<WeeklyRunSummary, "id" | "iso_year" | "iso_week">[], now: Date = new Date()): string {
  const latest = [...runs].sort((a, b) => b.id - a.id)[0];
  const w = latest ?? previousIsoWeek(now);
  return weekCode(w.iso_year, w.iso_week);
}
