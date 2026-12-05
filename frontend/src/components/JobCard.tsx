/**
 * One Radar card: fit + eligibility badges, title, company, place, pay, deadline, up to three reasons
 * and a chip for each requirement we could not check. The title button stretches over the whole card.
 */
import type { FeedItem } from "../api/types";
import { formatDate, formatSalary, placeLine } from "../format";
import { useJobDrawer } from "./JobDrawer";
import { EligibilityChip, FitBadge } from "./StatusBadges";

export function JobCard({ item }: { item: FeedItem }) {
  const { open } = useJobDrawer();
  const { posting, match } = item;
  const unknown = match.gates.filter((g) => g.status === "UNKNOWN");
  return (
    <li
      className="relative flex flex-col gap-2 rounded-xl border border-line bg-surface p-4 hover:border-ink/40"
      data-testid="job-card"
    >
      <div className="flex flex-wrap items-center gap-2">
        <FitBadge label={match.fit_label} />
        <EligibilityChip status={match.eligibility} />
        {item.application_status && (
          <span className="text-xs text-ink-muted">
            <span aria-hidden>✓ </span>
            {item.application_status}
          </span>
        )}
      </div>
      <div>
        <h2 className="font-semibold">
          {/* The ::after layer makes the whole card clickable with a single tab stop. */}
          <button
            type="button"
            onClick={() => open(posting.id)}
            className="text-left after:absolute after:inset-0 after:rounded-xl"
          >
            {posting.title}
          </button>
        </h2>
        <p className="text-sm text-ink-muted">
          {posting.company} · {placeLine(posting)}
        </p>
        <p className="text-sm text-ink-muted">
          {formatSalary(posting) ?? "Pay not stated"} ·{" "}
          {posting.deadline ? `Apply by ${formatDate(posting.deadline)}` : "No deadline stated"}
        </p>
      </div>
      {match.reasons.length > 0 && (
        <ul className="list-disc pl-5 text-sm">
          {match.reasons.slice(0, 3).map((r, i) => (
            <li key={i}>{r.text}</li>
          ))}
        </ul>
      )}
      {unknown.length > 0 && (
        <ul className="flex flex-wrap gap-2" aria-label="Not checked yet">
          {unknown.map((g) => (
            <li key={g.name} className="rounded-full border border-dashed border-ink-muted px-2 py-0.5 text-xs">
              <span aria-hidden>? </span>
              {g.name.replace("_", " ")} unknown
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}
