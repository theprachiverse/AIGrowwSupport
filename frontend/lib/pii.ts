/**
 * Lightweight client-side hints mirroring backend privacy & draft validators.
 * The backend privacy firewall remains the authoritative enforcement layer.
 */

const PAN_RE = /\b[A-Za-z]{5}\s?-?\d{4}\s?-?[A-Za-z]\b/g;
const AADHAAR_RE = /\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b/g;
const PHONE_RE = /(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}\b/g;
const EMAIL_RE = /\b[\w.+-]+@[\w-]+\.[\w.-]+\b/g;
const UPI_RE = /\b[\w.-]{2,}@(?:ok\w+|ybl|paytm|upi|ibl|axl|apl)\b/gi;
const URL_RE = /https?:\/\/[^\s)]+/gi;

export interface ClientPiiMatch {
  kind: "PAN" | "AADHAAR" | "PHONE" | "EMAIL" | "UPI";
  count: number;
}

export function detectClientPii(text: string): ClientPiiMatch[] {
  const checks: [ClientPiiMatch["kind"], RegExp][] = [
    ["PAN", PAN_RE],
    ["AADHAAR", AADHAAR_RE],
    ["PHONE", PHONE_RE],
    ["UPI", UPI_RE],
    ["EMAIL", EMAIL_RE],
  ];
  const found: ClientPiiMatch[] = [];
  for (const [kind, re] of checks) {
    const matches = text.match(re);
    if (matches && matches.length > 0) {
      found.push({ kind, count: matches.length });
    }
  }
  return found;
}

export function redactClientPreview(text: string): { text: string; redactedKinds: string[] } {
  let out = text;
  const kinds = new Set<string>();
  const rules: [string, RegExp][] = [
    ["PAN", PAN_RE],
    ["AADHAAR", AADHAAR_RE],
    ["PHONE", PHONE_RE],
    ["UPI", UPI_RE],
    ["EMAIL", EMAIL_RE],
  ];
  for (const [kind, re] of rules) {
    if (re.test(out)) {
      kinds.add(kind);
      out = out.replace(re, `[REDACTED_${kind}]`);
    }
    re.lastIndex = 0;
  }
  return { text: out, redactedKinds: Array.from(kinds) };
}

export function countSentences(text: string): number {
  const trimmed = text.trim();
  if (!trimmed) return 0;
  // Split on sentence-ending punctuation followed by whitespace or end, ignoring decimals like 1.00%
  const parts = trimmed
    .replace(/(\d)\.(\d)/g, "$1·$2")
    .split(/[.!?]+(?:\s+|$)/)
    .map((s) => s.trim())
    .filter(Boolean);
  return parts.length;
}

export function countUrls(text: string): number {
  const matches = text.match(URL_RE);
  return matches ? matches.length : 0;
}

export function formatShortDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
}

export function formatRelativeTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const diffMin = Math.max(0, Math.round((Date.now() - d.getTime()) / 60000));
  if (diffMin < 1) return "Just now";
  if (diffMin < 60) return `${diffMin} mins ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  return formatShortDate(iso);
}

export function formatUrlHost(url: string): string {
  try {
    const u = new URL(url);
    return u.hostname.replace(/^www\./, "") + (u.pathname === "/" ? "" : u.pathname);
  } catch {
    return url;
  }
}

export function daysSince(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return Math.floor((Date.now() - d.getTime()) / (1000 * 60 * 60 * 24));
}
