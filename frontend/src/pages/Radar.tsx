/**
 * Radar: the daily feed. Capped and never padded with weak jobs. Filters map 1:1 to the
 * /v1/jobs/feed query parameters; sort is a segmented control that stays in view, the filters sit one click
 * deep in a popover, and the applied ones stay visible as removable chips (components/RadarFilters.tsx).
 * Empty state tells the user how many jobs we checked.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { FeedParams } from "../api/types";
import { Icon } from "../components/Icon";
import { JobCard } from "../components/JobCard";
import { ActiveFilters, FiltersButton, SortControl, activeCount } from "../components/RadarFilters";
import { Button, Card, ErrorBox, Loading, PageTitle } from "../components/ui";

const defaults: FeedParams = { sort: "fit", include_blocked: false };

const timeOf = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "never";

export function Radar() {
  const [params, setParams] = useState<FeedParams>(defaults);
  // Keep the previous list on screen while a new filter loads, so typing a city does not flash.
  const feed = useQuery({
    queryKey: ["feed", params],
    queryFn: () => api.feed(params),
    placeholderData: keepPreviousData,
  });
  const active = activeCount(params);
  // Stable callbacks: the filter popover's debounced city field depends on `set`.
  const reset = useCallback(() => setParams((p) => ({ ...defaults, sort: p.sort })), []);
  const set = useCallback((patch: Partial<FeedParams>) => setParams((p) => ({ ...p, ...patch })), []);
  const data = feed.data;
  // A brand-new account has no confirmed facts, so nothing can match yet. Without this the empty state
  // said "No strong matches today" and a first-time user had no idea the next step is the Profile.
  // Asked only once the feed came back empty: no extra call for a normal day, and not in parallel with the
  // first feed call (on a brand-new account both lazily create the preferences row; see the PR notes).
  const profile = useQuery({ queryKey: ["profile"], queryFn: api.profile, enabled: data?.items.length === 0 });
  const noFacts = profile.data !== undefined && !profile.data.facts.some((f) => f.confirmed);
  const profileKnown = profile.data !== undefined || profile.isError; // avoids flashing the wrong empty state

  return (
    <>
      <PageTitle
        title="Radar"
        subtitle={
          data && (
            <span data-testid="feed-summary">
              <strong className="font-semibold text-ink">{data.items.length} matches</strong> · {data.checked_count} jobs
              checked · {timeOf(data.last_checked_at)}
            </span>
          )
        }
        actions={
          // Sort and Filters share one row; on phones it spans the width so the popover can, too.
          <div className="flex w-full flex-wrap items-center justify-between gap-2 sm:w-auto sm:justify-end">
            <SortControl value={params.sort} onChange={(sort) => set({ sort })} />
            <FiltersButton params={params} set={set} onClear={reset} />
          </div>
        }
      />
      {/* Applied filters stay in view as removable chips, even with the popover closed. */}
      <ActiveFilters params={params} set={set} onClear={reset} />

      {feed.isPending && <Loading label="Checking your jobs…" />}
      {feed.isPlaceholderData && feed.isFetching && <Loading label="Updating the list…" />}
      <ErrorBox error={feed.error} onRetry={() => void feed.refetch()} />
      {data && data.items.length === 0 && noFacts && (
        <Card className="flex flex-col items-center gap-2 py-10 text-center" data-testid="feed-empty-no-facts">
          <Icon name="upload" size={32} className="text-ink-muted" />
          <p className="text-lg font-semibold">Start with your CV.</p>
          <p className="text-sm text-ink-muted">We match jobs to the facts you confirm in your Profile.</p>
          <Link
            to="/profile"
            className="mt-2 inline-flex min-h-10 items-center gap-2 rounded-lg bg-acc px-4 text-[0.9375rem] font-semibold text-acc-ink hover:brightness-95"
          >
            <Icon name="user" size={16} />
            Go to Profile
          </Link>
        </Card>
      )}
      {data && data.items.length === 0 && profileKnown && !noFacts && (
        <Card className="flex flex-col items-center gap-2 py-10 text-center">
          <Icon name="radar" size={32} className="text-ink-muted" />
          <p className="text-lg font-semibold">No strong matches today. We checked {data.checked_count} jobs.</p>
          <p className="text-sm text-ink-muted">We never pad the list with weak jobs.</p>
          {active > 0 && (
            <Button className="mt-2" onClick={reset}>
              Clear filters
            </Button>
          )}
        </Card>
      )}
      {data && data.items.length > 0 && (
        <>
          <ul className="grid grid-cols-1 gap-3 lg:grid-cols-2" aria-label="Matched jobs">
            {data.items.map((it) => (
              <JobCard key={it.posting.id} item={it} />
            ))}
          </ul>
          <p className="mt-4 flex items-center gap-2 text-sm text-ink-muted" data-testid="feed-hidden">
            <Icon name="eyeOff" size={16} />
            Hidden: {data.hidden_weak} weak
            {!params.include_blocked && `, ${data.hidden_blocked} blocked`}
          </p>
        </>
      )}
    </>
  );
}
