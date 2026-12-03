/**
 * Status badges. Color is never used alone: every badge shows an icon and a word.
 * - FitBadge: Strong / Possible / Weak
 * - EligibilityChip: Eligible / "Needs your answer" (outlined, for UNKNOWN) / Blocked
 * - GateRow: one hard gate with its reason and the posting quote it came from
 */
import type { FitLabel, Gate, GateStatus } from "../api/types";
import { eligibilityStyles, fitStyles, gateStyles } from "../design/tokens";

export function FitBadge({ label }: { label: FitLabel }) {
  const s = fitStyles[label];
  return (
    <span
      className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold text-white"
      style={{ background: s.color }}
    >
      <span aria-hidden>{s.icon}</span>
      {s.label}
    </span>
  );
}

export function EligibilityChip({ status }: { status: GateStatus }) {
  const s = eligibilityStyles[status];
  if (s.outlined) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-ink px-2 py-0.5 text-xs font-semibold text-ink">
        <span aria-hidden>{s.icon}</span>
        {s.label}
      </span>
    );
  }
  return (
    <span
      className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold text-white"
      style={{ background: s.color }}
    >
      <span aria-hidden>{s.icon}</span>
      {s.label}
    </span>
  );
}

export function GateRow({ gate }: { gate: Gate }) {
  const s = gateStyles[gate.status];
  return (
    <li className="flex flex-col gap-1 border-b border-line py-2 last:border-0">
      <div className="flex items-center gap-2 text-sm">
        <span className="inline-flex w-24 shrink-0 items-center gap-1 font-semibold" style={{ color: s.color }}>
          <span aria-hidden>{s.icon}</span>
          {s.label}
        </span>
        <span className="font-semibold capitalize">{gate.name.replace("_", " ")}</span>
      </div>
      <p className="text-sm text-ink-muted">{gate.reason}</p>
      {gate.posting_quote && (
        <blockquote className="border-l-4 border-line pl-2 text-sm italic text-ink-muted">
          “{gate.posting_quote}”
        </blockquote>
      )}
    </li>
  );
}
