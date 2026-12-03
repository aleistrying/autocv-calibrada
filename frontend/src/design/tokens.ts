/**
 * Design tokens (owner: David). The single source of colors, type and spacing.
 * Rules: one primary (marigold) button per screen; status is never shown by color alone,
 * always icon + word; 16px base font; 8px spacing grid.
 */
export const colors = {
  background: "#FAF7F2",
  surface: "#FFFFFF",
  ink: "#1B2A41",
  inkMuted: "#4A5568",
  border: "#E5DED3",
  accent: "#E8A33D", // marigold, always with dark (ink) text on it
  accentInk: "#1B2A41",
  strong: "#2E7D5B",
  possible: "#B7791F",
  blocked: "#6B7280",
  danger: "#B42318",
} as const;

export const font = {
  family: "'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif",
  baseSizePx: 16,
} as const;

/** 8px grid: space(1) = 8px, space(2) = 16px ... */
export const space = (n: number) => `${n * 8}px`;

/** Fit labels and eligibility states, with the word + icon that must accompany the color. */
export const fitStyles = {
  strong: { label: "Strong", icon: "●", color: colors.strong },
  possible: { label: "Possible", icon: "◐", color: colors.possible },
  weak: { label: "Weak", icon: "○", color: colors.blocked },
} as const;

export const eligibilityStyles = {
  PASS: { label: "Eligible", icon: "✓", color: colors.strong, outlined: false },
  UNKNOWN: { label: "Needs your answer", icon: "?", color: colors.ink, outlined: true },
  FAIL: { label: "Blocked", icon: "⊘", color: colors.blocked, outlined: false },
} as const;

export const gateStyles = {
  PASS: { label: "Pass", icon: "✓", color: colors.strong },
  UNKNOWN: { label: "Unknown", icon: "?", color: colors.inkMuted },
  FAIL: { label: "Fail", icon: "✕", color: colors.blocked },
} as const;
