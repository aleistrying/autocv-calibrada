/**
 * Everything the user needs to judge a match: the three reasons in plain words, skills not shown
 * yet, and the hard requirements (each with its own icon, problems first). In dev mode only, the
 * scoring internals in a DevPanel (the API leaves them out otherwise).
 * Used by the job drawer and Check a job.
 * The questions for UNKNOWN requirements live in UnknownQuestions.tsx.
 */
import type { Gate, MatchResult } from "../api/types";
import { gateStyles } from "../design/tokens";
import { gateLook, pct, rankedReasons, type ReasonKind } from "../format";
import { Icon, type IconName } from "./Icon";
import { GateRow } from "./StatusBadges";
import { DevPanel } from "./DevMode";

const sourceLabel = { cv: "Your CV", posting: "Posting", preference: "Your preferences" };
const REASON_LOOK: Record<ReasonKind, { icon: IconName; tile: string }> = {
  blocked: { icon: "x", tile: "bg-bad-bg text-bad" },
  open: { icon: "help", tile: "bg-warn-bg text-warn" },
  lower: { icon: "chevronDown", tile: "bg-warn-bg text-warn" },
  ok: { icon: "check", tile: "bg-ok-bg text-ok" },
};

export function MatchDetails({ match }: { match: MatchResult }) {
  return (
    <div className="flex flex-col gap-5">
      {/* The "fit, not a hiring probability" note moved to onboarding / terms (owner's call, 2026-12-06). */}
      <section aria-labelledby="why-heading">
        <h3 id="why-heading" className="mb-2 text-base font-semibold">
          {/* A blocked job has no "fit" to explain: the heading says what the list is. */}
          {match.eligibility === "FAIL" ? "What we found" : "Why it fits"}
        </h3>
        {match.reasons.length === 0 ? (
          <p className="text-sm text-ink-muted">No reasons available yet.</p>
        ) : (
          <ol className="flex flex-col gap-3">
            {/* Blockers first in red with ✕, open questions with ?, and the green check only for what fits (reasonKind). */}
            {rankedReasons(match.reasons, match.gates).map(({ reason: r, kind }, i) => (
              <li key={i} className="flex gap-3" data-testid="reason-chip" data-kind={kind}>
                <span className={`mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full ${REASON_LOOK[kind].tile}`}>
                  <Icon name={REASON_LOOK[kind].icon} size={14} />
                </span>
                <div className="min-w-0">
                  <p className={`text-[0.9375rem] font-medium ${kind === "blocked" ? "text-bad" : ""}`}>{r.text}</p>
                  <p className="mt-0.5 text-sm text-ink-muted">
                    {kind === "blocked" && <span className="font-semibold text-bad">Blocks this job · </span>}
                    <span className="font-semibold">{sourceLabel[r.source]}</span>
                    {r.quote && <span className="italic"> · “{r.quote}”</span>}
                  </p>
                </div>
              </li>
            ))}
          </ol>
        )}
      </section>

      {match.missing_skills.length > 0 && (
        <section aria-labelledby="missing-heading">
          <h3 id="missing-heading" className="mb-2 text-base font-semibold">
            Skills not shown yet
          </h3>
          <ul className="flex flex-wrap gap-2">
            {match.missing_skills.map((s) => (
              <li key={s} className="rounded-full border border-line bg-card px-3 py-1 text-sm" data-testid="missing-skill">
                {s}
              </li>
            ))}
          </ul>
        </section>
      )}

      <Requirements gates={match.gates} />

      {/* Developer data: the API only sends these fields in dev mode (DEV_MODE), so users never get here. */}
      {match.scorers && <ScoringPanel match={match} />}
    </div>
  );
}

/** Problems first: a failed requirement, then the ones we could not check, then the soft misses that pass but rank
 * the job lower (gateLook), then the ones that pass. */
const STATUS_ORDER = { FAIL: 0, UNKNOWN: 1, LOWER: 2, PASS: 3 } as const;
const countWords = { PASS: "met", LOWER: "lower", UNKNOWN: "unknown", FAIL: "failed" } as const;
const countTone = { PASS: "text-ok", LOWER: "text-warn", UNKNOWN: "text-warn", FAIL: "text-bad" } as const;

/** The hard requirements as one scannable list, with a count per status in the heading. */
function Requirements({ gates }: { gates: Gate[] }) {
  const sorted = [...gates].sort((a, b) => STATUS_ORDER[gateLook(a)] - STATUS_ORDER[gateLook(b)]);
  const counts = (["FAIL", "UNKNOWN", "LOWER", "PASS"] as const)
    .map((st) => ({ st, n: gates.filter((g) => gateLook(g) === st).length }))
    .filter((c) => c.n > 0);
  return (
    <section aria-labelledby="gates-heading">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <h3 id="gates-heading" className="text-base font-semibold">
          Requirements
        </h3>
        <p className="flex flex-wrap items-center gap-x-3 text-sm text-ink-muted" data-testid="gate-counts">
          {counts.map(({ st, n }) => (
            <span key={st} className="inline-flex items-center gap-1 whitespace-nowrap">
              <Icon name={gateStyles[st].icon} size={14} className={countTone[st]} />
              {n} {countWords[st]}
            </span>
          ))}
        </p>
      </div>
      <p className="text-sm text-ink-muted">Unknown never blocks a job.</p>
      <ul className="mt-2 divide-y divide-line rounded-xl border border-line bg-card px-3">
        {sorted.map((g) => (
          <GateRow key={g.name} gate={g} />
        ))}
      </ul>
    </section>
  );
}

/** Dev mode only: the active scorer's fit, its contribution lines and every scorer's value for comparison. */
function ScoringPanel({ match }: { match: MatchResult }) {
  return (
    <DevPanel title="How it was scored" hint="The fit number behind the label, what moved it most, and other scorers for comparison." testId="dev-scoring">
      <p className="font-mono text-ink-muted">
        fit {pct(match.fit ?? 0)} · coverage {pct(match.coverage ?? 0)} · {match.active_scorer} · {match.scorer_version}
      </p>
      <ul className="mt-2 flex flex-col gap-1">
        {(match.explanations ?? []).map((e) => (
          <li key={e.feature}>
            {e.plain}{" "}
            <span className="font-mono text-ink-muted">
              ({e.contribution >= 0 ? "+" : ""}
              {e.contribution.toFixed(2)})
            </span>
          </li>
        ))}
      </ul>
      <table className="mt-2 w-full text-left font-mono">
        <caption className="sr-only">All scorer values for comparison</caption>
        <thead>
          <tr className="border-b border-line text-ink-muted">
            <th className="py-1 font-semibold">scorer</th>
            <th className="py-1 text-right font-semibold">value</th>
          </tr>
        </thead>
        <tbody>
          {(match.scorers ?? []).map((s) => (
            <tr key={s.name} className={s.name === match.active_scorer ? "font-semibold" : ""}>
              <td className="py-0.5">{s.name}</td>
              <td className="py-0.5 text-right tabular-nums">{s.value.toFixed(3)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </DevPanel>
  );
}
