/**
 * Design tokens (owner: David). The colour values live as CSS variables in src/index.css (light and
 * dark); this file documents them and maps every status to its word, icon and tone.
 *
 * Rules: one primary (marigold) button per screen; status is never shown by colour alone, always
 * icon + word; 16 px base font; 8 px spacing grid; labels of 1-3 words.
 *
 * Palette (text contrast, WCAG 2.2; 4.5:1 needed for body text, 3:1 for UI parts):
 *
 * | Token        | Light              | Dark               |
 * |--------------|--------------------|--------------------|
 * | bg           | #FAF7F2            | #10151F            |
 * | card         | #FFFFFF            | #18202D            |
 * | ink          | #1B2A41  14.4:1    | #E9EDF4  13.9:1    |
 * | mute         | #4F5B6E   6.9:1    | #A5AFC0   7.4:1    |
 * | line-strong  | #8C7E6A   4.0:1 UI | #6B7891   3.7:1 UI |
 * | acc (marigold, ink text on it) | #E8A33D  6.7:1 | same |
 * | focus (keyboard focus ring) | #9A5A00  5.1:1 UI | #E8A33D  8.5:1 UI |
 * | ok on ok-bg  | #17683F / #E3F3E9 5.9:1 | #5CCB92 / #13301F 7.1:1 |
 * | warn on warn-bg | #8A5A00 / #FCEFD6 5.2:1 | #F0B95A / #33280F 8.1:1 |
 * | bad on bad-bg | #B42318 / #FDE7E4 5.6:1 | #F28B82 / #3A1C1C 6.5:1 |
 */
import type { IconName } from "../components/Icon";

export const colors = {
  background: "#FAF7F2",
  surface: "#FFFFFF",
  ink: "#1B2A41",
  inkMuted: "#4F5B6E",
  border: "#E5DED3",
  accent: "#E8A33D", // marigold, always with dark (ink) text on it
  accentInk: "#1B2A41",
  ok: "#17683F",
  warn: "#8A5A00",
  bad: "#B42318",
} as const;

export const font = {
  family: "'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif",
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

export const gateStyles: Record<"PASS" | "UNKNOWN" | "FAIL", { label: string; icon: IconName; tone: Tone }> = {
  PASS: { label: "Pass", icon: "check", tone: "ok" },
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
