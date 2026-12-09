/**
 * One Radar job, in three sizes:
 * - "card" (default; Check a job, and the Radar in Newest / Salary order): fit label, title, company, place, pay
 *   and deadline (when stated), up to three reasons, and a chip for each requirement we could not check;
 * - "hero": the same card, roomier, with its rank (1-3) as a large outlined numeral, for "Today's 3";
 * - "row": one compact line for "Also worth a look": title, company, place and pay, the top reason, and the fit.
 * The title button stretches over the whole card; an unknown chip sits above it and opens the job on its question.
 */
import type { FeedItem, Gate } from "../api/types";
import { gateName } from "../design/tokens";
import { formatDate, formatSalary, placeLine, rankedReasons } from "../format";
import { Icon } from "./Icon";
import { useJobDrawer } from "./JobDrawer";
import { AiReason } from "./RankMode";
import { MatchBadges } from "./StatusBadges";
import { askFor } from "./UnknownQuestions";
import { Pill } from "./ui";

/**
 * The card's top edge in the fit's colour (blocked: red), so a list is scannable by colour; the bold
 * "Strong fit" / "Possible fit" label next to its icon carries the same meaning in words (never colour alone).
 * Each edge colour is at least 3:1 against the card in both themes (tokens.ts).
 */
const EDGE = { strong: "border-t-ok", possible: "border-t-warn", weak: "border-t-line-strong", blocked: "border-t-bad" } as const;

export type JobCardVariant = "card" | "hero" | "row";

export function JobCard({ item, variant = "card", rank }: { item: FeedItem; variant?: JobCardVariant; rank?: number }) {
  const { open } = useJobDrawer();
  const { posting, match } = item;
  const unknown = match.gates.filter((g) => g.status === "UNKNOWN");
  const salary = formatSalary(posting);
  const fit = match.eligibility === "FAIL" ? "blocked" : match.fit_label;
  const row = variant === "row";
  // Card titles sit under the Radar's section headings (h2) as h3; on Check a job the card is the section, so h2.
  const Title = variant === "card" ? "h2" : "h3";
  const reasons = rankedReasons(match.reasons, match.gates).slice(0, row ? 1 : undefined);
  const layout = row
    ? "gap-1 px-4 py-3 sm:grid sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center sm:gap-x-6"
    : variant === "hero"
      ? "gap-3 p-5"
      : "gap-3 p-4";
  return (
    <li
      className={`group relative flex flex-col rounded-md border border-t-3 border-line ${EDGE[fit]} bg-card ${layout} shadow-card transition-colors duration-[var(--dur-1)] hover:border-x-line-strong hover:border-b-line-strong`}
      data-fit={fit}
      data-variant={variant}
      data-testid="job-card"
      data-posting-id={posting.id}
    >
      {rank !== undefined && (
        // The list order already says the rank to a screen reader, so the numeral is hidden from it. Seen, it is
        // large text in line-strong (3:1 or more on the card in both themes), quiet but readable.
        <span
          aria-hidden="true"
          className="pointer-events-none absolute right-4 top-2 font-display text-[3.25rem] font-normal leading-none text-line-strong"
          data-testid="job-rank"
        >
          {rank}
        </span>
      )}
      <div className={`flex flex-wrap items-center gap-2 ${row ? "sm:col-start-2 sm:row-span-2 sm:row-start-1 sm:justify-end" : rank ? "pr-12" : ""}`}>
        {/* Eligible is the normal case on the Radar, so only the exceptions get a chip; Blocked hides the fit badge. */}
        <MatchBadges match={match} lead />
        {item.matched_via && (
          <Pill tone="neutral" icon="sparkles" testId="matched-via">
            via suggested role: {item.matched_via.title}
          </Pill>
        )}
        {item.application_status && (
          <Pill tone="neutral" icon="bookmark" className="capitalize" testId="tracked-status">
            {item.application_status}
          </Pill>
        )}
      </div>
      <div className={`min-w-0 ${row ? "sm:col-start-1 sm:row-start-1 sm:flex sm:flex-wrap sm:items-baseline sm:gap-x-3" : rank ? "pr-10" : ""}`}>
        <Title
          className={`font-display font-semibold ${row ? "text-[1.0625rem] leading-normal" : variant === "hero" ? "text-[1.375rem] leading-snug" : "text-xl leading-snug"}`}
        >
          {/* The ::after layer makes the whole card clickable with a single tab stop. Keyboard focus is
              drawn on that same layer, so the ring outlines the whole card (what Enter opens), not just the title;
              the "!" is needed because the global :focus-visible rule in index.css is unlayered and beats utilities. */}
          <button
            type="button"
            onClick={() => open(posting.id)}
            className="text-left after:absolute after:inset-0 after:rounded-md group-hover:underline group-hover:underline-offset-4 focus-visible:outline-none! focus-visible:after:outline-3 focus-visible:after:outline-offset-2 focus-visible:after:outline-focus"
            data-testid="job-open"
          >
            {posting.title}
          </button>
        </Title>
        <p className={`flex ${row ? "mt-0.5 sm:mt-0" : "mt-1"} flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-muted`}>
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
      {!row && <AiReason item={item} />}
      {reasons.length > 0 && (
        <ul
          className={`flex flex-col gap-1.5 ${row ? "text-sm text-ink-muted sm:col-start-1 sm:row-start-2" : "text-[0.9375rem]"}`}
          aria-label="Why it fits"
        >
          {/* A failed requirement listed as a reason is the blocker: red ✕, first. An open question gets the
              unknown's question mark. Only what really fits gets the green check (see reasonKind). */}
          {reasons.map(({ reason: r, kind }, i) => (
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
      {!row && unknown.length > 0 && (
        <ul className="relative z-10 flex flex-wrap gap-2" aria-label="Needs your answer">
          {unknown.map((g) => (
            <li key={g.name}>
              <button
                type="button"
                onClick={() => open(posting.id, { focus: g.name })}
                className="inline-flex min-h-8 items-center gap-1.5 rounded border border-dashed border-warn bg-warn-bg px-3 text-sm font-semibold text-warn hover:brightness-95"
                aria-label={`${gateName(g.name)}: ${g.reason}`}
                data-testid="unknown-chip"
                data-gate={g.name}
              >
                <Icon name="help" size={16} />
                {chipLabel(g)}?
              </button>
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

/** The unknown chip names the item when the question has one ("PMP?"), else the requirement ("Licence?"). */
function chipLabel(gate: Gate): string {
  const subject = askFor(gate).subject;
  return subject && subject.length <= 24 ? subject : gateName(gate.name);
}
