/**
 * Fact dates: parse what the user types, and show stored dates in short words.
 *
 * Same conventions as the server's quote parser (backend/app/services/fact_dates.py):
 * - a year alone is stored as 1 January ("2021" -> 2021-01-01), and a date on 1 January is shown as
 *   the year only. (A real "Jan 2021" therefore also shows as "2021": a small loss we accept.)
 * - a month is stored as the 1st of that month ("Mar 2021" -> 2021-03-01);
 * - a validity date (valid_until) is the LAST day of the month or year, since a licence that
 *   "expires June 2027" is still good in June.
 */

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export type DateRole = "start" | "end" | "valid";

const pad = (n: number) => String(n).padStart(2, "0");
const iso = (y: number, m: number, d: number) => `${y}-${pad(m)}-${pad(d)}`;
const lastDay = (y: number, m: number) => new Date(y, m, 0).getDate();

/** "2021", "Mar 2021", "March 2021", "2021-03", "03/2021" -> an ISO date; "" -> null; anything else -> undefined. */
export function parseDateInput(text: string, role: DateRole): string | null | undefined {
  const t = text.trim().toLowerCase();
  if (!t) return null;
  let year: number | undefined;
  let month: number | undefined;
  let m: RegExpMatchArray | null;
  if ((m = t.match(/^((?:19|20)\d\d)$/))) year = Number(m[1]);
  else if ((m = t.match(/^([a-z]{3})[a-z]*\.?\s+((?:19|20)\d\d)$/))) {
    const idx = MONTHS.findIndex((x) => x.toLowerCase() === m![1]);
    if (idx < 0) return undefined;
    [year, month] = [Number(m[2]), idx + 1];
  } else if ((m = t.match(/^((?:19|20)\d\d)-(\d{1,2})$/))) [year, month] = [Number(m[1]), Number(m[2])];
  else if ((m = t.match(/^(\d{1,2})\/((?:19|20)\d\d)$/))) [year, month] = [Number(m[2]), Number(m[1])];
  else return undefined;
  if (month !== undefined && (month < 1 || month > 12)) return undefined;
  if (role === "valid") return month ? iso(year, month, lastDay(year, month)) : iso(year, 12, 31);
  return iso(year, month ?? 1, 1);
}

/** A stored date in the words the user would type: "2021", "Mar 2021". */
export function formatFactDate(value: string | null | undefined, role: DateRole): string {
  if (!value) return "";
  const [y, m, d] = value.split("-").map(Number);
  if (role === "valid") {
    if (m === 12 && d === 31) return String(y);
    return `${MONTHS[m - 1]} ${y}`;
  }
  if (m === 1 && d === 1) return String(y);
  return `${MONTHS[m - 1]} ${y}`;
}

/** "3 yrs 2 mos", "8 mos", "1 yr" between two dates; an open end counts up to today. */
export function durationLabel(start: string, end: string | null | undefined, today = new Date()): string | null {
  const [sy, sm] = start.split("-").map(Number);
  const [ey, em] = end ? end.split("-").map(Number) : [today.getFullYear(), today.getMonth() + 1];
  const months = (ey - sy) * 12 + (em - sm);
  if (months <= 0) return null;
  const y = Math.floor(months / 12);
  const mo = months % 12;
  const parts = [];
  if (y) parts.push(`${y} ${y === 1 ? "yr" : "yrs"}`);
  if (mo) parts.push(`${mo} ${mo === 1 ? "mo" : "mos"}`);
  return parts.join(" ");
}

/** "2019 – 2023", "Mar 2021 – now", or "2021" for a single end (a graduation year). */
export function rangeLabel(start: string | null | undefined, end: string | null | undefined): string | null {
  if (start) return `${formatFactDate(start, "start")} – ${end ? formatFactDate(end, "end") : "now"}`;
  if (end) return formatFactDate(end, "end");
  return null;
}

export const isPast = (value: string | null | undefined) => !!value && new Date(`${value}T23:59:59`) < new Date();

export const yearsLabel = (years: number) => `${years} ${years === 1 ? "yr" : "yrs"}`;
