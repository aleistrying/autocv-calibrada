/** Small display helpers shared by pages. */
import type { Posting } from "./api/types";

export function formatSalary(
  p: Pick<Posting, "salary_min" | "salary_max" | "salary_unit" | "salary_currency">,
): string | null {
  if (p.salary_min == null && p.salary_max == null) return null;
  const cur = p.salary_currency ?? "CAD";
  const fmt = (n: number) => (p.salary_unit === "hour" ? `$${n.toFixed(2)}` : `$${Math.round(n / 1000)}k`);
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

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "never";
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function placeLine(p: Pick<Posting, "city" | "province" | "location_text" | "work_mode">): string {
  const place = p.city ? `${p.city}${p.province ? `, ${p.province}` : ""}` : (p.location_text ?? "Location not stated");
  const mode = p.work_mode !== "unknown" ? ` · ${p.work_mode}` : "";
  return place + mode;
}

export const pct = (x: number) => `${Math.round(x * 100)}%`;
