/**
 * One Radar card: fit label, title, company, place, pay and deadline (when stated), up to three
 * reasons, and a chip for each requirement we could not check. The title button stretches over the
 * whole card; an unknown chip sits above it and opens the job on its question.
 */
import type { FeedItem } from "../api/types";
import { gateName } from "../design/tokens";
import { formatDate, formatSalary, isOpenQuestion, placeLine } from "../format";
import { Icon } from "./Icon";
import { useJobDrawer } from "./JobDrawer";
import { EligibilityChip, FitBadge } from "./StatusBadges";
import { Pill } from "./ui";

export function JobCard({ item }: { item: FeedItem }) {
  const { open } = useJobDrawer();
  const { posting, match } = item;
  const unknown = match.gates.filter((g) => g.status === "UNKNOWN");
  // A blocked job shows only "Blocked" and why. A fit label next to it ("Strong" + "Blocked") read as a
  // contradiction in usability testing, and its fit reasons don't matter while a hard requirement fails.
  const blocked = match.eligibility === "FAIL";
  const failed = match.gates.filter((g) => g.status === "FAIL");
  const salary = formatSalary(posting);
  return (
    <li
      className="group relative flex flex-col gap-3 rounded-xl border border-line bg-card p-4 shadow-card transition-colors duration-[var(--dur-1)] hover:border-line-strong"
      data-testid="job-card"
      data-posting-id={posting.id}
    >
      <div className="flex flex-wrap items-center gap-2">
        {!blocked && <FitBadge label={match.fit_label} />}
        {/* Eligible is the normal case on the Radar, so only the exceptions get a chip. */}
        {match.eligibility !== "PASS" && <EligibilityChip status={match.eligibility} />}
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
            className="text-left after:absolute after:inset-0 after:rounded-xl group-hover:underline group-hover:underline-offset-4 focus-visible:outline-none! focus-visible:after:outline-3 focus-visible:after:outline-offset-2 focus-visible:after:outline-acc"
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
      {blocked && failed.length > 0 && (
        <ul className="flex flex-col gap-1.5 text-[0.9375rem]" aria-label="Why it is blocked">
          {failed.map((g) => (
            <li key={g.name} className="flex items-start gap-2" data-testid="blocked-reason">
              <Icon name="ban" size={16} className="mt-0.5 text-bad" />
              <span>{g.reason}</span>
            </li>
          ))}
        </ul>
      )}
      {!blocked && match.reasons.length > 0 && (
        <ul className="flex flex-col gap-1.5 text-[0.9375rem]" aria-label="Why it fits">
          {match.reasons.slice(0, 3).map((r, i) => (
            <li key={i} className="flex items-start gap-2" data-testid="reason-chip">
              {/* An open question listed as a reason gets the unknown's question mark (see isOpenQuestion). */}
              {isOpenQuestion(r.text) ? (
                <Icon name="help" size={16} className="mt-0.5 text-warn" />
              ) : (
                <Icon name="check" size={16} className="mt-0.5 text-ok" />
              )}
              <span>{r.text}</span>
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
