/**
 * Everything the user needs to judge a match: eligibility, top-3 reasons in plain words, gates with
 * posting quotes, missing skills, and the scorer comparison. Used by the job drawer and Check a job.
 */
import type { MatchResult } from "../api/types";
import { pct } from "../format";
import { EligibilityChip, FitBadge, GateRow } from "./StatusBadges";

const sourceLabel = { cv: "From your CV", posting: "From the posting", preference: "From your preferences" };

export function MatchDetails({ match }: { match: MatchResult }) {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <FitBadge label={match.fit_label} />
        <EligibilityChip status={match.eligibility} />
        <span className="text-sm text-ink-muted">
          Fit {pct(match.fit)} · based on {pct(match.coverage)} of the criteria we could check
        </span>
      </div>
      <p className="rounded-lg border border-line bg-surface p-2 text-sm">
        <span aria-hidden>ℹ </span>This is fit, not a hiring probability.
      </p>

      <section aria-labelledby="why-heading">
        <h3 id="why-heading" className="mb-2 font-semibold">
          Why this match
        </h3>
        {match.reasons.length === 0 ? (
          <p className="text-sm text-ink-muted">No reasons available yet.</p>
        ) : (
          <ol className="flex list-decimal flex-col gap-2 pl-5 text-sm">
            {match.reasons.slice(0, 3).map((r, i) => (
              <li key={i}>
                {r.text}
                <span className="ml-1 text-xs text-ink-muted">({sourceLabel[r.source]})</span>
                {r.quote && <blockquote className="mt-1 border-l-4 border-line pl-2 italic text-ink-muted">“{r.quote}”</blockquote>}
              </li>
            ))}
          </ol>
        )}
      </section>

      {match.missing_skills.length > 0 && (
        <section aria-labelledby="missing-heading">
          <h3 id="missing-heading" className="mb-2 font-semibold">
            Skills you have not shown yet
          </h3>
          <ul className="flex flex-wrap gap-2">
            {match.missing_skills.map((s) => (
              <li key={s} className="rounded-full border border-line px-2 py-0.5 text-xs">
                {s}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section aria-labelledby="gates-heading">
        <h3 id="gates-heading" className="mb-1 font-semibold">
          Requirements check
        </h3>
        <p className="mb-1 text-xs text-ink-muted">“Unknown” never blocks a job; it means we need your answer.</p>
        <ul>
          {match.gates.map((g) => (
            <GateRow key={g.name} gate={g} />
          ))}
        </ul>
      </section>

      <details className="text-sm">
        <summary className="cursor-pointer font-semibold">How the score was computed ({match.active_scorer})</summary>
        <ul className="mt-2 flex flex-col gap-1">
          {match.explanations.map((e) => (
            <li key={e.feature}>
              {e.plain} <span className="text-xs text-ink-muted">({e.contribution >= 0 ? "+" : ""}{e.contribution.toFixed(2)})</span>
            </li>
          ))}
        </ul>
        <table className="mt-2 w-full text-left text-xs">
          <caption className="sr-only">All scorer values for comparison</caption>
          <thead>
            <tr>
              <th className="py-1">Scorer</th>
              <th className="py-1">Value</th>
            </tr>
          </thead>
          <tbody>
            {match.scorers.map((s) => (
              <tr key={s.name} className={s.name === match.active_scorer ? "font-semibold" : ""}>
                <td className="py-0.5">{s.name}</td>
                <td className="py-0.5">{s.value.toFixed(3)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}
