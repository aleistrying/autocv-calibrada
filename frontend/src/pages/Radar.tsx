/**
 * Radar: the daily feed. Capped and never padded with weak jobs. Filters map 1:1 to the
 * /v1/jobs/feed query parameters. Empty state tells the user how many jobs we checked.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import type { FeedParams } from "../api/types";
import { JobCard } from "../components/JobCard";
import { Button, Card, ErrorBox, Field, Loading, PageTitle, inputClass } from "../components/ui";
import { formatDateTime } from "../format";

const defaults: FeedParams = { sort: "fit", include_blocked: false };

export function Radar() {
  const [params, setParams] = useState<FeedParams>(defaults);
  // Keep the previous list on screen while a new filter loads, so typing a city does not flash.
  const feed = useQuery({
    queryKey: ["feed", params],
    queryFn: () => api.feed(params),
    placeholderData: keepPreviousData,
  });
  const filtered = Boolean(
    params.city || params.work_mode || params.education || params.posted_within_days || params.include_blocked,
  );
  const reset = () => setParams((p) => ({ ...defaults, sort: p.sort }));
  const set = (patch: Partial<FeedParams>) => setParams((p) => ({ ...p, ...patch }));

  return (
    <>
      <PageTitle
        title="Radar"
        subtitle={
          feed.data && (
            <>
              Last checked {formatDateTime(feed.data.last_checked_at)} · {feed.data.checked_count} jobs checked
            </>
          )
        }
      />

      <Card className="mb-4">
        <form className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6" onSubmit={(e) => e.preventDefault()} aria-label="Feed filters">
          <Field label="City">
            <input className={inputClass} value={params.city ?? ""} onChange={(e) => set({ city: e.target.value || undefined })} placeholder="Any" />
          </Field>
          <Field label="Work mode">
            <select className={inputClass} value={params.work_mode ?? ""} onChange={(e) => set({ work_mode: e.target.value || undefined })}>
              <option value="">Any</option>
              <option value="remote">Remote</option>
              <option value="hybrid">Hybrid</option>
              <option value="onsite">On-site</option>
            </select>
          </Field>
          <Field label="Education">
            <select className={inputClass} value={params.education ?? ""} onChange={(e) => set({ education: e.target.value || undefined })}>
              <option value="">Any</option>
              <option value="none">None required</option>
              <option value="diploma">Diploma</option>
              <option value="bachelor">Bachelor</option>
              <option value="master">Master</option>
            </select>
          </Field>
          <Field label="Posted within">
            <select
              className={inputClass}
              value={params.posted_within_days ?? ""}
              onChange={(e) => set({ posted_within_days: e.target.value ? Number(e.target.value) : undefined })}
            >
              <option value="">Default</option>
              <option value="7">7 days</option>
              <option value="14">14 days</option>
              <option value="30">30 days</option>
            </select>
          </Field>
          <Field label="Sort by">
            <select className={inputClass} value={params.sort} onChange={(e) => set({ sort: e.target.value as FeedParams["sort"] })}>
              <option value="fit">Fit</option>
              <option value="date">Newest</option>
              <option value="salary">Salary</option>
            </select>
          </Field>
          <label className="flex items-center gap-2 self-end pb-2 text-sm">
            <input type="checkbox" checked={!!params.include_blocked} onChange={(e) => set({ include_blocked: e.target.checked })} />
            Show blocked jobs
          </label>
        </form>
      </Card>

      {feed.isPending && <Loading label="Checking your jobs…" />}
      {feed.isPlaceholderData && feed.isFetching && <Loading label="Updating the list…" />}
      <ErrorBox error={feed.error} onRetry={() => void feed.refetch()} />
      {feed.data && feed.data.items.length === 0 && (
        <Card className="text-center">
          <p className="text-lg font-semibold">No strong matches today. We checked {feed.data.checked_count} jobs.</p>
          <p className="mt-1 text-sm text-ink-muted">
            We never fill the list with weak jobs. Try widening your filters or confirming more facts in your Profile.
          </p>
          {filtered && (
            <Button className="mt-3" onClick={reset}>
              Clear filters
            </Button>
          )}
        </Card>
      )}
      {feed.data && feed.data.items.length > 0 && (
        <>
          <ul className="flex flex-col gap-3" aria-label="Matched jobs">
            {feed.data.items.map((it) => (
              <JobCard key={it.posting.id} item={it} />
            ))}
          </ul>
          <p className="mt-4 text-xs text-ink-muted">
            Hidden: {feed.data.hidden_weak} weak matches
            {!params.include_blocked && `, ${feed.data.hidden_blocked} blocked by a hard requirement`}.
          </p>
        </>
      )}
    </>
  );
}
