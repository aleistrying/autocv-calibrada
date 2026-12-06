/**
 * Status badges. Colour is never used alone: every badge shows an icon and a word.
 * - FitBadge: Strong / Possible / Weak
 * - EligibilityChip: Eligible / "Needs your answer" / Blocked
 * - GateRow: one hard gate with its reason and the posting quote it came from
 */
import type { FitLabel, Gate, GateStatus } from "../api/types";
import { eligibilityStyles, fitStyles, gateName, gateStyles, toneClass } from "../design/tokens";
import { Icon } from "./Icon";
import { Pill } from "./ui";

export function FitBadge({ label }: { label: FitLabel }) {
  const s = fitStyles[label];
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

export function GateRow({ gate }: { gate: Gate }) {
  const s = gateStyles[gate.status];
  return (
    <li className="flex gap-3 py-2" data-testid="gate-row">
      <span
        className={`mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full ${toneClass[s.tone]}`}
        title={s.label}
      >
        <Icon name={s.icon} size={14} />
        <span className="sr-only">{s.label}</span>
      </span>
      <div className="min-w-0 text-sm">
        <p className="font-semibold">{gateName(gate.name)}</p>
        <p className="text-ink-muted">{gate.reason}</p>
        {gate.posting_quote && <p className="mt-0.5 text-ink-muted italic">“{gate.posting_quote}”</p>}
      </div>
    </li>
  );
}
