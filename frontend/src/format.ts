/** Small display helpers shared by pages. */
import type { Gate, Posting, Reason, ReasonKind } from "./api/types";

/** A yearly amount in thousands: 85000 -> "$85k". */
export const money = (n: number) => `$${Math.round(n / 1000)}k`;

/** "$85k–$110k/yr CAD" or "$40.00/h CAD" (hourly keeps cents); null when the posting states no salary. */
export function formatSalary(
  p: Pick<Posting, "salary_min" | "salary_max" | "salary_unit" | "salary_currency">,
): string | null {
  if (p.salary_min == null && p.salary_max == null) return null;
  const cur = p.salary_currency ?? "CAD";
  const fmt = (n: number) => (p.salary_unit === "hour" ? `$${n.toFixed(2)}` : money(n));
  const unit = p.salary_unit === "hour" ? "/h" : p.salary_unit === "year" ? "/yr" : "";
  const range =
    p.salary_min != null && p.salary_max != null && p.salary_min !== p.salary_max
      ? `${fmt(p.salary_min)}–${fmt(p.salary_max)}`
      : fmt((p.salary_min ?? p.salary_max) as number);
  return `${range}${unit} ${cur}`;
}

/**
 * True for a "reason" that is really an open question: the matcher can list an UNKNOWN requirement
 * ("Needs your answer: do you hold P.Eng.?") among the reasons. Cards and the drawer then show it with
 * the unknown's question mark instead of a green check, which read as "you meet it".
 */
export const isOpenQuestion = (text: string) => text.startsWith("Needs your answer");

/**
 * What a reason really says: "blocked" (a failed requirement, red ✕), "open" (a question, ?), "lower" (it passes
 * but ranks the job lower, amber down mark) or "ok" (green check). The matcher sends it as `Reason.kind`; the
 * text rules below are only the fallback for matches stored before that field existed.
 */
export type { ReasonKind };

/**
 * Fallback only (rows without `kind`). True for a reason that explains why a job is ranked lower than its
 * skills alone would put it: a degree above the user's that they chose to see ("... Shown lower, as you chose."), the direction cap (ml/direction.py:
 * "Senior role; your targets are ..." / "Not like your target titles."), or a soft preference it misses
 * (ml/gates.py: "In Windsor, outside your preferred cities.", "Outside your cities; you're open to moving.",
 * "Onsite; you prefer remote."). It passes, but it is not a reason the job fits, so it gets an amber down mark
 * instead of the green check. tests/unit/test_reason_sources.py checks it matches every ml.gates soft miss.
 */
const LOWER = /shown lower|^senior role; your targets are|^not like your target titles|outside your preferred cities|you're open to moving|; you prefer /i;
export const isLowerReason = (text: string) => LOWER.test(text);

/** A requirement as the Requirements list shows it: a PASS that is a soft miss (a city or work mode the user
 * doesn't prefer, a degree stretch) is "LOWER", so the row says "Ranked lower" in amber, not a green Pass.
 * The gate itself has no such status; ml/gates.py is_soft_miss reads the same reason words. */
export type GateLook = Gate["status"] | "LOWER";
export const gateLook = (gate: Gate): GateLook =>
  gate.status === "PASS" && isLowerReason(gate.reason) ? "LOWER" : gate.status;

/** Fallback for a reason without `kind`: "blocked" when its text is a FAIL gate's reason (the matcher may cut long
 * reasons to 90 characters with "…"), "open" for an open question, else the "lower" words, else "ok". */
export function reasonKind(text: string, gates: Gate[]): ReasonKind {
  const cut = text.endsWith("…") ? text.slice(0, -1) : null;
  const failed = gates.some((g) => g.status === "FAIL" && (g.reason === text || (cut !== null && g.reason.startsWith(cut))));
  if (failed) return "blocked";
  if (isOpenQuestion(text)) return "open";
  return isLowerReason(text) ? "lower" : "ok";
}

/** The first three reasons with their kind, blockers first (why a job is blocked is read before why it fits). */
export function rankedReasons(reasons: Reason[], gates: Gate[]): { reason: Reason; kind: ReasonKind }[] {
  const order: Record<ReasonKind, number> = { blocked: 0, open: 1, lower: 2, ok: 3 };
  return reasons
    .slice(0, 3)
    .map((reason) => ({ reason, kind: reason.kind ?? reasonKind(reason.text, gates) }))
    .sort((a, b) => order[a.kind] - order[b.kind]);
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "never";
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** "Dec 8, 2:05 PM": no year, for a recent moment such as the Radar's last check. */
export function formatShortDateTime(iso: string | null | undefined): string {
  if (!iso) return "never";
  return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

/** Work modes as people write them (the API sends "onsite"); same labels as the Radar filters and onboarding. */
const MODE_LABEL: Record<string, string> = { onsite: "On-site", hybrid: "Hybrid", remote: "Remote" };

export function placeLine(p: Pick<Posting, "city" | "province" | "location_text" | "work_mode">): string {
  const place = p.city ? `${p.city}${p.province ? `, ${p.province}` : ""}` : (p.location_text ?? "Location not stated");
  const label = MODE_LABEL[p.work_mode] ?? p.work_mode;
  // "Remote (Canada) · Remote" says it twice: the mode is left out when the place already names it.
  const said = place.toLowerCase().includes(label.toLowerCase());
  const mode = p.work_mode !== "unknown" && !said ? ` · ${label}` : "";
  return place + mode;
}

/** 0.734 -> "73%"; with `digits`, 0.0734 -> "7.3%" (the Lab's rates). */
export const pct = (x: number, digits = 0) => (digits ? `${(x * 100).toFixed(digits)}%` : `${Math.round(x * 100)}%`);
