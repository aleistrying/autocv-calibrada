/**
 * Radar: the daily feed. Capped and never padded with weak jobs. Filters map 1:1 to the
 * /v1/jobs/feed query parameters; sort stays in view, the rarer filters sit one click deep.
 * Empty state tells the user how many jobs we checked.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { FeedParams } from "../api/types";
import { Icon } from "../components/Icon";
import { JobCard } from "../components/JobCard";
import { Button, Card, ErrorBox, Field, Loading, PageTitle, inputClass } from "../components/ui";

const defaults: FeedParams = { sort: "fit", include_blocked: false };

const timeOf = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "never";

export function Radar() {
  const [params, setParams] = useState<FeedParams>(defaults);
  const [showFilters, setShowFilters] = useState(false);
  // Keep the previous list on screen while a new filter loads, so typing a city does not flash.
  const feed = useQuery({
    queryKey: ["feed", params],
    queryFn: () => api.feed(params),
    placeholderData: keepPreviousData,
  });
  const active = [params.city, params.work_mode, params.education, params.posted_within_days, params.include_blocked].filter(Boolean).length;
  const reset = () => setParams((p) => ({ ...defaults, sort: p.sort }));
  const set = (patch: Partial<FeedParams>) => setParams((p) => ({ ...p, ...patch }));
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
          <div className="flex items-end gap-2">
            <label className="flex items-center gap-2 text-sm">
              <span className="font-semibold">Sort</span>
              <select
                className={inputClass}
                value={params.sort}
                onChange={(e) => set({ sort: e.target.value as FeedParams["sort"] })}
                aria-label="Sort by"
              >
                <option value="fit">Best fit</option>
                <option value="date">Newest</option>
                <option value="salary">Salary</option>
              </select>
            </label>
            <Button
              onClick={() => setShowFilters((s) => !s)}
              aria-expanded={showFilters}
              aria-controls="feed-filters"
              data-testid="filters-toggle"
            >
              <Icon name="sliders" size={16} />
              Filters
              {active > 0 && (
                <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-acc px-1 text-xs font-bold text-acc-ink">
                  {active}
                </span>
              )}
            </Button>
          </div>
        }
      />

      {showFilters && (
        <Card className="anim-rise mb-4">
          <form
            id="feed-filters"
            className="grid grid-cols-2 items-end gap-3 sm:grid-cols-3 lg:grid-cols-5"
            onSubmit={(e) => e.preventDefault()}
            aria-label="Feed filters"
          >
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
            <div className="col-span-2 flex flex-wrap items-center gap-3 sm:col-span-1">
              <label className="flex min-h-10 items-center gap-2 text-sm">
                <input
                  type="checkbox"
                 
                  checked={!!params.include_blocked}
                  onChange={(e) => set({ include_blocked: e.target.checked })}
                />
                Show blocked
              </label>
              {active > 0 && (
                <Button variant="ghost" size="sm" onClick={reset}>
                  Clear
                </Button>
              )}
            </div>
          </form>
        </Card>
      )}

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
