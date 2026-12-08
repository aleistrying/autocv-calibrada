/**
 * Status badges. Colour is never used alone: every badge shows an icon and a word.
 * - FitBadge: Strong / Possible / Weak
 * - EligibilityChip: Eligible / "Needs your answer" / Blocked
 * - GateRow: one hard gate with its own icon, its status, its reason and the posting quote it came from
 */
import type { FitLabel, Gate, GateStatus, MatchResult } from "../api/types";
import { eligibilityStyles, fitStyles, gateName, gateStyles, toneClass } from "../design/tokens";
import { gateLook } from "../format";
import { Icon, type IconName } from "./Icon";
import { Pill } from "./ui";

/** Text colour of each tone, for the lead label (no tint behind it). Each is 6:1 or more on the card. */
const toneText = { ok: "text-ok", warn: "text-warn", bad: "text-bad", neutral: "text-ink-muted" } as const;

/**
 * `lead` is the Radar card's version, so the fit is the first thing read: "Strong fit" as a small uppercase
 * label in the fit's colour, with its icon (no pill behind it; the card's top edge carries the same colour).
 */
export function FitBadge({ label, lead = false }: { label: FitLabel; lead?: boolean }) {
  const s = fitStyles[label];
  if (lead) {
    return (
      <span className={`inline-flex items-center gap-1.5 text-[0.8125rem] font-bold uppercase leading-none tracking-[0.08em] ${toneText[s.tone]}`}
        data-testid="fit-label" data-fit={label}>
        <Icon name={s.icon} size={16} />
        {s.label} fit
      </span>
    );
  }
  return (
    <Pill tone={s.tone} icon={s.icon} testId="fit-label">
      {s.label}
    </Pill>
  );
}

export function EligibilityChip({ status }: { status: GateStatus }) {
  const s = eligibilityStyles[status];
  return (
    <Pill tone={s.tone} icon={s.icon} testId="eligibility">
      {s.label}
    </Pill>
  );
}

/**
 * Fit and eligibility as one rule, used by the Radar card, the drawer and Check a job (through JobCard):
 * a blocked job shows Blocked only. A green or amber fit badge next to "Blocked" read as "good job, but…".
 * Otherwise: the fit badge, plus the eligibility chip when it is not the normal Eligible (or always, with
 * showEligible, as the drawer does).
 */
export function MatchBadges({ match, showEligible = false, lead = false }: {
  match: MatchResult; showEligible?: boolean; lead?: boolean;
}) {
  if (match.eligibility === "FAIL") return <EligibilityChip status="FAIL" />;
  return (
    <>
      <FitBadge label={match.fit_label} lead={lead} />
      {(showEligible || match.eligibility !== "PASS") && <EligibilityChip status={match.eligibility} />}
    </>
  );
}

/** Drawer only: for a blocked job, the fit it would have, in muted text (never a coloured badge). */
export function FitIfUnblocked({ match }: { match: MatchResult }) {
  if (match.eligibility !== "FAIL" || match.fit_label === "weak") return null;
  return (
    <p className="text-sm text-ink-muted" data-testid="fit-if-unblocked">
      Would be {fitStyles[match.fit_label].label} if unblocked.
    </p>
  );
}

/**
 * One icon per hard requirement, so the list can be scanned by shape before reading. Keys are the gate
 * names from the matcher; an unknown name falls back to the generic shield.
 */
export const gateIcons: Record<string, IconName> = {
  location: "mapPin",
  work_mode: "laptop",
  education: "graduationCap",
  licence: "idCard",
  language: "languages",
  authorization: "passport",
  posted_window: "calendar",
  status: "doorOpen",
  experience: "briefcase",
};

/**
 * One requirement as a row: its own icon in a tile tinted by its status, the name and the reason, and on the
 * right the status as a word plus its ✓ / ⌄ / ? / ✗ icon (colour is never the only cue). A soft miss passes but
 * says "Ranked lower" in amber (gateLook); data-status stays the API's status.
 */
export function GateRow({ gate }: { gate: Gate }) {
  const look = gateLook(gate);
  const s = gateStyles[look];
  return (
    <li className="flex items-start gap-3 py-2.5" data-testid="gate-row" data-gate={gate.name} data-status={gate.status}
      data-look={look}>
      <span className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${toneClass[s.tone]}`}>
        <Icon name={gateIcons[gate.name] ?? "shield"} size={18} />
      </span>
      <div className="min-w-0 flex-1 text-sm">
        <p className="flex items-center justify-between gap-2">
          <span className="font-semibold">{gateName(gate.name)}</span>
          <Pill tone={s.tone} icon={s.icon} className="shrink-0">
            {s.label}
          </Pill>
        </p>
        <p className="mt-0.5 text-ink-muted">{gate.reason}</p>
        {gate.posting_quote && <p className="mt-0.5 text-ink-muted italic">“{gate.posting_quote}”</p>}
      </div>
    </li>
  );
}
