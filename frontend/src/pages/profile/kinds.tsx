/**
 * Fact kinds as the Profile shows them: group label, icon, which dates apply, and level words.
 *
 * KIND_ORDER is the server's group order (backend/app/services/fact_order.py): kinds a job can require
 * as a must first (experience, education, licence, work permit, language), then the scored ones
 * (skills, domains). The server also sorts the facts inside each group, so the page only groups.
 *
 * Four icons (graduation cap, badge, passport, speech) are drawn here instead of in components/Icon.tsx,
 * which another area owns; they follow the same 24 px grid and 2 px round stroke.
 */
import type { ReactNode } from "react";
import { Icon, type IconName } from "../../components/Icon";

export const KIND_ORDER = ["experience", "education", "licence", "authorization", "language", "skill", "domain"] as const;
export type FactKind = (typeof KIND_ORDER)[number];

/** Which date fields a kind has: a start-end span, an issue + expiry, an expiry only, or none. */
export type DateShape = "span" | "licence" | "valid" | "none";

interface KindMeta {
  group: string; // group heading
  one: string; // one fact of this kind, used in the kind picker and aria labels
  dates: DateShape;
  years: boolean; // shows and edits "years"
  levels?: string[]; // words for level 1..3
}

export const KIND_META: Record<FactKind, KindMeta> = {
  experience: { group: "Experience", one: "Experience", dates: "span", years: true },
  education: { group: "Education", one: "Education", dates: "span", years: false },
  licence: { group: "Licences", one: "Licence", dates: "licence", years: false },
  authorization: { group: "Work permit", one: "Work permit", dates: "valid", years: false },
  language: { group: "Languages", one: "Language", dates: "none", years: false, levels: ["Basic", "Working", "Fluent"] },
  skill: { group: "Skills", one: "Skill", dates: "none", years: true, levels: ["Basic", "Working", "Advanced"] },
  domain: { group: "Domains", one: "Domain", dates: "none", years: false },
};

export const isKind = (k: string): k is FactKind => (KIND_ORDER as readonly string[]).includes(k);

const local: Record<string, ReactNode> = {
  cap: (
    <>
      <path d="M2 9l10-5 10 5-10 5z" />
      <path d="M6 11v5c0 1.7 2.7 3 6 3s6-1.3 6-3v-5M22 9v6" />
    </>
  ),
  badge: (
    <>
      <circle cx="12" cy="9" r="6" />
      <path d="M8.5 14L7 22l5-3 5 3-1.5-8" />
    </>
  ),
  passport: (
    <>
      <rect x="5" y="3" width="14" height="18" rx="2" />
      <circle cx="12" cy="10" r="3" />
      <path d="M9 17h6" />
    </>
  ),
  speech: (
    <>
      <path d="M4 5h11a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H9l-4 4v-4H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z" />
      <path d="M17 9h3a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-1v3l-3-3" />
    </>
  ),
};

const shared: Partial<Record<FactKind, IconName>> = { experience: "briefcase", skill: "wrench", domain: "building" };
const localFor: Partial<Record<FactKind, string>> = {
  education: "cap",
  licence: "badge",
  authorization: "passport",
  language: "speech",
};

export function KindIcon({ kind, size = 18, className = "" }: { kind: string; size?: number; className?: string }) {
  const name = isKind(kind) ? shared[kind] : undefined;
  if (name) return <Icon name={name} size={size} className={className} />;
  const body = isKind(kind) && localFor[kind] ? local[localFor[kind]!] : local.badge;
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={`shrink-0 ${className}`}
    >
      {body}
    </svg>
  );
}

/**
 * One calm hue per kind, from the chart tokens (index.css), so groups are told apart at a glance: the icon in
 * that hue on a light tint of it. Every icon is at least 4.5:1 on its tile in both themes (computed, not
 * eyeballed); the group name next to it carries the meaning, so the colour is never alone. Red and the
 * ok-green tint are kept for status; green here is only the languages' hue.
 */
const KIND_TILE: Record<FactKind, string> = {
  experience: "bg-[color-mix(in_oklab,var(--chart-6)_14%,var(--card))] text-[var(--chart-6)]",
  education: "bg-[color-mix(in_oklab,var(--chart-5)_14%,var(--card))] text-[var(--chart-5)]",
  licence: "bg-[color-mix(in_oklab,var(--chart-3)_14%,var(--card))] text-[var(--chart-3)]",
  authorization: "bg-[color-mix(in_oklab,var(--chart-9)_14%,var(--card))] text-[var(--chart-9)]",
  language: "bg-[color-mix(in_oklab,var(--chart-2)_14%,var(--card))] text-[var(--chart-2)]",
  skill: "bg-[color-mix(in_oklab,var(--chart-1)_10%,var(--card))] text-[var(--chart-1)]",
  domain: "bg-[color-mix(in_oklab,var(--chart-4)_14%,var(--card))] text-[var(--chart-4)]",
};

/** The kind's icon on its tinted tile (group headings). */
export function KindTile({ kind, size = 16 }: { kind: string; size?: number }) {
  const tile = isKind(kind) ? KIND_TILE[kind] : "bg-sunken text-ink-muted";
  return (
    <span className={`inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${tile}`} data-testid="kind-tile">
      <KindIcon kind={kind} size={size} />
    </span>
  );
}

/** Level 1..3 as a small chip: the word says it, the tint only helps scanning (top level green, middle tinted). */
export function LevelChip({ word, level }: { word: string; level: number }) {
  const tone =
    level >= 3
      ? "bg-ok-bg text-ok"
      : level === 2
        ? "bg-[color-mix(in_oklab,var(--chart-6)_14%,var(--card))] text-[var(--chart-6)]"
        : "bg-sunken text-ink-muted";
  return (
    <span className={`inline-flex items-center gap-1 self-center rounded-full px-2 py-0.5 text-xs font-semibold ${tone}`}
      data-testid="level-chip" data-level={level}>
      <svg width={12} height={12} viewBox="0 0 12 12" aria-hidden="true" className="shrink-0">
        {[0, 1, 2].map((i) => (
          <rect key={i} x={1 + i * 4} y={8 - i * 3} width={2.5} height={3 + i * 3} rx={0.8}
            fill="currentColor" opacity={i < level ? 1 : 0.3} />
        ))}
      </svg>
      {word}
    </span>
  );
}
