/**
 * Design tokens (owner: David). The colour values live as CSS variables in src/index.css (light and
 * dark); this file documents them and maps every status to its word, icon and tone.
 *
 * Theme "Field notes" (2026-12-07): warm paper, flat cards (a border, no shadow), the fit's colour as a thin
 * top edge, square-cornered tags instead of pills, and Fraunces (serif, self-hosted) for page and card titles
 * with Inter for everything else.
 *
 * Rules: one primary (marigold) button per screen; status is never shown by colour alone, always
 * icon + word; 16 px base font; 8 px spacing grid; labels of 1-3 words.
 *
 * Palette (text contrast, WCAG 2.2; 4.5:1 needed for body text, 3:1 for UI parts):
 *
 * | Token        | Light              | Dark               |
 * |--------------|--------------------|--------------------|
 * | bg           | #F5EFE3            | #15120E            |
 * | card         | #FFFCF6            | #1D1914            |
 * | ink          | #1F1B16  16.7:1    | #F2EBDF  14.8:1    |
 * | mute         | #5C5346   7.4:1    | #B6AB98   7.7:1    |
 * | line-strong  | #8A7B62   4.0:1 UI | #7F735F   3.8:1 UI |
 * | acc (marigold, ink text on it) | #E39B2D  7.3:1 | #EAA640  8.2:1 |
 * | focus (keyboard focus ring) | #9A5A00  4.8:1 on bg UI | #EAA640  8.9:1 on bg UI |
 * | ok on ok-bg  | #1D6A43 / #E1EEDF 5.5:1 | #72CF9A / #182B1F 7.9:1 |
 * | warn on warn-bg | #875300 / #F7E7C9 5.3:1 | #F2BD5F / #33270F 8.5:1 |
 * | bad on bad-bg | #A7311D / #F6E0D6 5.3:1 | #F39182 / #3A1D18 6.7:1 |
 */
import type { IconName } from "../components/Icon";

export const colors = {
  background: "#F5EFE3",
  surface: "#FFFCF6",
  ink: "#1F1B16",
  inkMuted: "#5C5346",
  border: "#E2D6C1",
  accent: "#E39B2D", // marigold, always with dark (ink) text on it
  accentInk: "#1F1B16",
  focus: "#9A5A00",
  ok: "#1D6A43",
  warn: "#875300",
  bad: "#A7311D",
} as const;

export const font = {
  family: "'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif",
  display: "'Fraunces Variable', Georgia, 'Times New Roman', serif", // h1, h2 and job titles
  baseSizePx: 16,
} as const;

/**
 * Chart line colours (Lab). CSS variables, so they follow the theme; each is at least 3:1 against
 * the card in both themes (WCAG 1.4.11), and lines also differ by dash pattern.
 */
export const chartColors = {
  lines: Array.from({ length: 9 }, (_, i) => `var(--chart-${i + 1})`),
  grid: "var(--line)",
  text: "var(--mute)",
} as const;

/** 8px grid: space(1) = 8px, space(2) = 16px ... */
export const space = (n: number) => `${n * 8}px`;

/** A tone is a tint + ink pair from the palette above. */
export type Tone = "ok" | "warn" | "bad" | "neutral";

export const toneClass: Record<Tone, string> = {
  ok: "bg-ok-bg text-ok",
  warn: "bg-warn-bg text-warn",
  bad: "bg-bad-bg text-bad",
  neutral: "bg-sunken text-ink-muted",
};

/** Fit labels and eligibility states, with the word + icon that must accompany the colour. */
export const fitStyles: Record<"strong" | "possible" | "weak", { label: string; icon: IconName; tone: Tone }> = {
  strong: { label: "Strong", icon: "circleCheck", tone: "ok" },
  possible: { label: "Possible", icon: "circleHalf", tone: "warn" },
  weak: { label: "Weak", icon: "circle", tone: "neutral" },
};

export const eligibilityStyles: Record<"PASS" | "UNKNOWN" | "FAIL", { label: string; icon: IconName; tone: Tone }> = {
  PASS: { label: "Eligible", icon: "check", tone: "ok" },
  UNKNOWN: { label: "Needs your answer", icon: "help", tone: "warn" },
  FAIL: { label: "Blocked", icon: "ban", tone: "bad" },
};

/** LOWER is not an API status: a PASS whose reason is a soft miss (format.ts gateLook), so it ranks the job lower. */
export const gateStyles: Record<"PASS" | "LOWER" | "UNKNOWN" | "FAIL", { label: string; icon: IconName; tone: Tone }> = {
  PASS: { label: "Pass", icon: "check", tone: "ok" },
  LOWER: { label: "Ranked lower", icon: "chevronDown", tone: "warn" },
  UNKNOWN: { label: "Unknown", icon: "help", tone: "warn" },
  FAIL: { label: "Fail", icon: "x", tone: "bad" },
};

/** Short names for hard gates, for chips and rows ("work_mode" -> "Work mode"). */
export const gateNames: Record<string, string> = {
  status: "Open",
  posted_window: "Post date",
  experience: "Experience",
  location: "Location",
  work_mode: "Work mode",
  education: "Education",
  licence: "Licence",
  language: "Language",
  authorization: "Work permit",
};

export const gateName = (name: string) => gateNames[name] ?? name.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
