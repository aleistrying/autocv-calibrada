/**
 * One Radar card: fit label, title, company, place, pay and deadline (when stated), up to three
 * reasons, and a chip for each requirement we could not check. The title button stretches over the
 * whole card; an unknown chip sits above it and opens the job on its question.
 */
import type { FeedItem } from "../api/types";
import { gateName } from "../design/tokens";
import { formatDate, formatSalary, placeLine, rankedReasons } from "../format";
import { Icon } from "./Icon";
import { useJobDrawer } from "./JobDrawer";
import { AiReason } from "./RankMode";
import { MatchBadges } from "./StatusBadges";
import { Pill } from "./ui";

/**
 * The card's left edge in the fit's colour (blocked: red), so a list is scannable by colour down the side; the
 * bold "Strong fit" / "Possible fit" label next to its icon carries the same meaning in words (never colour alone).
 * Each edge colour is at least 3:1 against the card in both themes (tokens.ts).
 */
const EDGE = { strong: "border-l-ok", possible: "border-l-warn", weak: "border-l-line-strong", blocked: "border-l-bad" } as const;

export function JobCard({ item }: { item: FeedItem }) {
  const { open } = useJobDrawer();
  const { posting, match } = item;
  const unknown = match.gates.filter((g) => g.status === "UNKNOWN");
  const salary = formatSalary(posting);
  const edge = EDGE[match.eligibility === "FAIL" ? "blocked" : match.fit_label];
  return (
    <li
      className={`group relative flex flex-col gap-3 rounded-xl border border-l-4 border-line ${edge} bg-card p-4 shadow-card transition-colors duration-[var(--dur-1)] hover:border-y-line-strong hover:border-r-line-strong`}
      data-fit={match.eligibility === "FAIL" ? "blocked" : match.fit_label}
      data-testid="job-card"
      data-posting-id={posting.id}
    >
      <div className="flex flex-wrap items-center gap-2">
        {/* Eligible is the normal case on the Radar, so only the exceptions get a chip; Blocked hides the fit badge. */}
        <MatchBadges match={match} lead />
        {item.application_status && (
          <Pill tone="neutral" icon="bookmark" className="capitalize" testId="tracked-status">
            {item.application_status}
          </Pill>
        )}
      </div>
      <div className="min-w-0">
        <h2 className="text-lg font-semibold leading-snug">
          {/* The ::after layer makes the whole card clickable with a single tab stop. Keyboard focus is
              drawn on that same layer, so the ring outlines the whole card (what Enter opens), not just the title;
              the "!" is needed because the global :focus-visible rule in index.css is unlayered and beats utilities. */}
          <button
            type="button"
            onClick={() => open(posting.id)}
            className="text-left after:absolute after:inset-0 after:rounded-xl group-hover:underline group-hover:underline-offset-4 focus-visible:outline-none! focus-visible:after:outline-3 focus-visible:after:outline-offset-2 focus-visible:after:outline-focus"
            data-testid="job-open"
          >
            {posting.title}
          </button>
        </h2>
        <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-muted">
          <span className="font-medium text-ink">{posting.company}</span>
          <span className="inline-flex items-center gap-1">
            <Icon name="mapPin" size={14} />
            {placeLine(posting)}
          </span>
          {salary && (
            <span className="inline-flex items-center gap-1">
              <Icon name="money" size={14} />
              {salary}
            </span>
          )}
          {posting.deadline && (
            <span className="inline-flex items-center gap-1">
              <Icon name="calendar" size={14} />
              By {formatDate(posting.deadline)}
            </span>
          )}
        </p>
      </div>
      <AiReason item={item} />
      {match.reasons.length > 0 && (
        <ul className="flex flex-col gap-1.5 text-[0.9375rem]" aria-label="Why it fits">
          {/* A failed requirement listed as a reason is the blocker: red ✕, first. An open question gets the
              unknown's question mark. Only what really fits gets the green check (see reasonKind). */}
          {rankedReasons(match.reasons, match.gates).map(({ reason: r, kind }, i) => (
            <li key={i} className="flex items-start gap-2" data-testid="reason-chip" data-kind={kind}>
              {kind === "blocked" && <Icon name="x" size={16} className="mt-0.5 text-bad" />}
              {kind === "open" && <Icon name="help" size={16} className="mt-0.5 text-warn" />}
              {kind === "lower" && <Icon name="chevronDown" size={16} className="mt-0.5 text-warn" />}
              {kind === "ok" && <Icon name="check" size={16} className="mt-0.5 text-ok" />}
              <span className={kind === "blocked" ? "font-medium text-bad" : ""}>{r.text}</span>
            </li>
          ))}
        </ul>
      )}
      {unknown.length > 0 && (
        <ul className="relative z-10 flex flex-wrap gap-2" aria-label="Needs your answer">
          {unknown.map((g) => (
            <li key={g.name}>
              <button
                type="button"
                onClick={() => open(posting.id, { focus: g.name })}
                className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-dashed border-warn bg-warn-bg px-3 text-sm font-semibold text-warn hover:brightness-95"
                aria-label={`${gateName(g.name)}: ${g.reason}`}
                data-testid="unknown-chip"
                data-gate={g.name}
              >
                <Icon name="help" size={16} />
                {gateName(g.name)}?
              </button>
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}
