/** One Radar card: title, company, place, salary, fit + eligibility badges and the first reason. */
import type { FeedItem } from "../api/types";
import { formatSalary, placeLine } from "../format";
import { useJobDrawer } from "./JobDrawer";
import { EligibilityChip, FitBadge } from "./StatusBadges";

export function JobCard({ item }: { item: FeedItem }) {
  const { open } = useJobDrawer();
  const { posting, match } = item;
  const salary = formatSalary(posting);
  return (
    <li>
      <button
        type="button"
        onClick={() => open(posting.id)}
        className="flex w-full flex-col gap-2 rounded-xl border border-line bg-surface p-4 text-left hover:border-ink/40"
        aria-label={`${posting.title} at ${posting.company}, ${match.fit_label} fit. Open details`}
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
          <h2 className="font-semibold">{posting.title}</h2>
          <p className="text-sm text-ink-muted">
            {posting.company} · {placeLine(posting)}
            {salary && ` · ${salary}`}
          </p>
        </div>
        {match.reasons[0] && <p className="text-sm">{match.reasons[0].text}</p>}
      </button>
    </li>
  );
}
