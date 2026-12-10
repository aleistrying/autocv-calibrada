/**
 * Radar: the daily feed. Capped and never padded with weak jobs. Filters map 1:1 to the
 * /v1/jobs/feed query parameters; sort is a segmented control that stays in view, the filters sit one click
 * deep in a popover, and the applied ones stay visible as removable chips (components/RadarFilters.tsx).
 * Empty state says why it is empty (what was checked, how many were weak or blocked) and offers the next step:
 * show the blocked ones, clear the filters, or change preferences.
 *
 * In "Best fit" order the list opens with "Today's 3": the three best jobs you have not acted on yet, as big
 * ranked cards, then the rest as one-line rows ("Also worth a look"). Save or mark one applied and it moves down
 * to the rows, and the next best fills its place. Blocked jobs never take a Today's 3 spot. In Newest and Salary
 * order there is no "best", so the list stays plain cards in that order (splitTodays3).
 */
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { FeedItem, FeedParams, RankingStage } from "../api/types";
import { Icon } from "../components/Icon";
import { JobCard } from "../components/JobCard";
import { ActiveFilters, FiltersButton, SortControl } from "../components/RadarFilters";
import { Button, Card, ErrorBox, Loading, PageTitle } from "../components/ui";
import { formatShortDateTime } from "../format";

const defaults: FeedParams = { sort: "fit", include_blocked: false };

/**
 * The filters and the sort live in the URL (?sort=date&city=Ottawa&work_mode=remote&education=bachelor&days=7
 * &blocked=1), so they survive a reload, the back button and a shared link. Defaults are left out of the URL, and
 * a value the API would refuse is ignored rather than sent.
 */
const SORTS = ["fit", "date", "salary"] as const;
const MODES = ["onsite", "hybrid", "remote"];
const LEVELS = ["none", "diploma", "bachelor", "master", "phd"];

function readParams(q: URLSearchParams): FeedParams {
  const sort = q.get("sort");
  const days = Number(q.get("days"));
  const mode = q.get("work_mode");
  const edu = q.get("education");
  return {
    sort: SORTS.find((s) => s === sort) ?? "fit",
    include_blocked: q.get("blocked") === "1",
    ...(q.get("city") ? { city: q.get("city")! } : {}),
    ...(mode && MODES.includes(mode) ? { work_mode: mode } : {}),
    ...(edu && LEVELS.includes(edu) ? { education: edu } : {}),
    ...(Number.isInteger(days) && days >= 1 && days <= 365 ? { posted_within_days: days } : {}),
  };
}

function writeParams(p: FeedParams): URLSearchParams {
  const q = new URLSearchParams();
  if (p.sort && p.sort !== "fit") q.set("sort", p.sort);
  if (p.city) q.set("city", p.city);
  if (p.work_mode) q.set("work_mode", p.work_mode);
  if (p.education) q.set("education", p.education);
  if (p.posted_within_days) q.set("days", String(p.posted_within_days));
  if (p.include_blocked) q.set("blocked", "1");
  return q;
}

/**
 * Today's 3: the first three jobs in Best-fit order that are not blocked, have skills to check and are not tracked yet (saved, applied...),
 * so acting on one refills the three. The rest keep the feed's order.
 */
function splitTodays3(items: FeedItem[]): { top: FeedItem[]; rest: FeedItem[] } {
  const top: FeedItem[] = [];
  for (const it of items) {
    if (top.length === 3) break;
    if (it.match.eligibility !== "FAIL" && it.match.fit_label !== "weak" &&
      it.match.skill_evidence !== false && !it.application_status) top.push(it);
  }
  return { top, rest: items.filter((it) => !top.includes(it)) };
}

export function Radar() {
  const [search, setSearch] = useSearchParams();
  const params = useMemo(() => readParams(search), [search]);
  // Replace, not push: each filter click would otherwise add a history entry, and Back should leave the Radar.
  // Each change starts from the address bar, not from this render: the router renders a navigation later (in a
  // transition), so two quick changes (a city still typing, then a work mode click) would otherwise drop one.
  // Kept stable through a ref (setSearch changes with the URL), because the debounced city field depends on it.
  const setSearchRef = useRef(setSearch);
  useEffect(() => {
    setSearchRef.current = setSearch;
  }, [setSearch]);
  const setParams = useCallback(
    (next: (p: FeedParams) => FeedParams) =>
      setSearchRef.current(writeParams(next(readParams(new URLSearchParams(window.location.search)))), { replace: true }),
    [],
  );
  // Background ranking: while the server is still scoring, ask again every 2 s (status and feed) and stop once it
  // says ready. The status carries words only (a stage), never a count, so nothing here can show how many jobs exist.
  const qc = useQueryClient();
  const status = useQuery({
    queryKey: ["ranking-status"],
    queryFn: api.rankingStatus,
    refetchInterval: (q) => (q.state.data?.state === "ranking" ? RANKING_POLL_MS : false),
  });
  const ranking = status.data?.state === "ranking";
  const topReady = status.data?.top_picks_ready ?? true;
  const wasRanking = useRef(false);
  useEffect(() => {
    // One last read of the feed when ranking ends, so the final order is on screen.
    if (wasRanking.current && !ranking) void qc.invalidateQueries({ queryKey: ["feed"] });
    wasRanking.current = ranking;
  }, [ranking, qc]);
  // Keep the previous list on screen while a new filter loads, so typing a city does not flash.
  const feed = useQuery({
    queryKey: ["feed", params],
    queryFn: () => api.feed(params),
    placeholderData: keepPreviousData,
    refetchInterval: ranking ? RANKING_POLL_MS : false,
  });
  // Filters that narrow the jobs checked ("Show blocked" widens the list, so it does not count here).
  const narrowed = !!(params.city || params.work_mode || params.education || params.posted_within_days);
  // Stable callbacks: the filter popover's debounced city field depends on `set`.
  const reset = useCallback(() => setParams((p) => ({ ...defaults, sort: p.sort })), [setParams]);
  const set = useCallback((patch: Partial<FeedParams>) => setParams((p) => ({ ...p, ...patch })), [setParams]);
  const data = feed.data;
  // A brand-new account has no confirmed facts, so nothing can match yet. Without this the empty state
  // said "No strong matches today" and a first-time user had no idea the next step is the Profile.
  // Asked only once the feed came back empty: no extra call for a normal day, and not in parallel with the
  // first feed call (on a brand-new account both lazily create the preferences row; see the PR notes).
  const profile = useQuery({ queryKey: ["profile"], queryFn: api.profile, enabled: data?.items.length === 0 });
  const noFacts = profile.data !== undefined && !profile.data.facts.some((f) => f.confirmed);
  // Facts read from a CV but not confirmed yet: the next step is to review them, not to upload again.
  const pendingFacts = profile.data?.facts.filter((f) => !f.confirmed).length ?? 0;
  const profileKnown = profile.data !== undefined || profile.isError; // avoids flashing the wrong empty state

  return (
    <>
      <PageTitle
        title="Radar"
        subtitle={
          data && !ranking && (
            <span data-testid="feed-summary">
              <strong className="font-semibold text-ink">{data.items.length} {data.items.length === 1 ? "match" : "matches"}</strong> ·{" "}
              {data.checked_count} {data.checked_count === 1 ? "job" : "jobs"}
              {narrowed ? " in these filters" : " checked"} · {formatShortDateTime(data.last_checked_at)}
            </span>
          )
        }
        actions={
          // Sort and Filters share one row; on phones it spans the width so the popover can, too. Hidden while
          // the user has no confirmed fact: nothing can match yet, so there is nothing to sort or filter.
          !noFacts && (
            <div className="flex w-full flex-wrap items-center justify-between gap-2 sm:w-auto sm:justify-end">
              <SortControl value={params.sort} onChange={(sort) => set({ sort })} />
              <FiltersButton params={params} set={set} onClear={reset} />
            </div>
          )
        }
      />
      {/* Applied filters stay in view as removable chips, even with the popover closed. */}
      <ActiveFilters params={params} set={set} onClear={reset} />

      {ranking && <RankingState stage={status.data?.stage ?? "sorting"} topReady={topReady} />}
      {feed.isPending && !ranking && <Loading label="Checking your jobs…" />}
      {feed.isPlaceholderData && feed.isFetching && <Loading label="Updating the list…" />}
      <ErrorBox error={feed.error} onRetry={() => void feed.refetch()} />
      {data && !ranking && data.items.length === 0 && noFacts && (
        <Card className="flex flex-col items-center gap-2 py-10 text-center" data-testid="feed-empty-no-facts">
          <Icon name={pendingFacts > 0 ? "check" : "upload"} size={32} className="text-ink-muted" />
          <p className="text-lg font-semibold">
            {pendingFacts > 0
              ? `${pendingFacts} ${pendingFacts === 1 ? "fact waits" : "facts wait"} for your OK.`
              : "Start with your CV."}
          </p>
          <p className="text-sm text-ink-muted">We match jobs to the facts you confirm in your Profile.</p>
          <Link
            to={pendingFacts > 0 ? "/profile" : "/welcome"}
            className="mt-2 inline-flex min-h-10 items-center gap-2 rounded-lg bg-acc px-4 text-[0.9375rem] font-semibold text-acc-ink hover:brightness-95"
            data-testid={pendingFacts > 0 ? "feed-review-facts" : undefined}
          >
            <Icon name={pendingFacts > 0 ? "user" : "upload"} size={16} />
            {pendingFacts > 0 ? "Review facts" : "Upload your CV"}
          </Link>
        </Card>
      )}
      {data && !ranking && data.items.length === 0 && profileKnown && !noFacts && (
        <EmptyFeed
          checked={data.checked_count}
          weak={data.hidden_weak}
          blocked={data.hidden_blocked}
          narrowed={narrowed}
          onShowBlocked={() => set({ include_blocked: true })}
          onClear={reset}
        />
      )}
      {data && data.items.length > 0 && (
        <>
          {params.sort === "fit" ? (
            <Todays3 items={data.items} />
          ) : (
            <ul className="grid grid-cols-1 gap-3 lg:grid-cols-2" aria-label="Matched jobs">
              {data.items.map((it) => (
                <JobCard key={it.posting.id} item={it} />
              ))}
            </ul>
          )}
          {!ranking && (
            <p className="mt-4 flex items-center gap-2 text-sm text-ink-muted" data-testid="feed-hidden">
              <Icon name="eyeOff" size={16} />
              {/* Only the counts that are not zero. */}
              Hidden:{" "}
              {[`${data.hidden_weak} weak`, !params.include_blocked && data.hidden_blocked > 0 && `${data.hidden_blocked} blocked`]
                .filter(Boolean)
                .join(", ")}
            </p>
          )}
        </>
      )}
    </>
  );
}

const RANKING_POLL_MS = 2000;
const STAGE_COPY: Record<RankingStage, string> = {
  sorting: "Sorting it out for you…",
  some: "Found some matches",
  enough: "Found enough matches",
  many: "Found a lot of matches",
  done: "",
};

/**
 * Shown while the server is still ranking. Until the top picks are ready: a calm "Finding your best matches…"
 * with a slow pulse (still under prefers-reduced-motion: see .rank-pulse in index.css) and the stage in words.
 * After that, one quiet line above the cards that fill in. No numbers anywhere: the stage is all we know.
 */
function RankingState({ stage, topReady }: { stage: RankingStage; topReady: boolean }) {
  if (topReady)
    return (
      <p role="status" className="mb-3 flex items-center gap-2 text-sm text-ink-muted" data-testid="ranking-quiet">
        <span className="rank-pulse" aria-hidden />
        Still looking — new matches will appear here
      </p>
    );
  return (
    <Card className="mb-4 flex flex-col items-center gap-2 py-10 text-center" data-testid="ranking-calm">
      <span className="rank-pulse rank-pulse-lg" aria-hidden />
      <p role="status" className="text-lg font-semibold">
        Finding your best matches…
      </p>
      <p className="text-sm text-ink-muted" data-testid="ranking-stage">
        {STAGE_COPY[stage]}
      </p>
    </Card>
  );
}

/** Best-fit order: "Today's 3" as ranked cards, then the rest as rows. */
function Todays3({ items }: { items: FeedItem[] }) {
  const { top, rest } = splitTodays3(items);
  const label = "text-[0.8125rem] font-bold uppercase tracking-[0.1em] text-ink-muted";
  return (
    <>
      {top.length > 0 && (
        <section aria-labelledby="todays-3" data-testid="todays-3">
          <h2 id="todays-3" className={`mb-2 font-sans ${label}`}>
            {top.length === 3 ? "Today's 3" : "Today's best"}
          </h2>
          <ol className="grid grid-cols-1 gap-3 md:grid-cols-3" aria-label="Matched jobs">
            {top.map((it, i) => (
              <JobCard key={it.posting.id} item={it} variant="hero" rank={i + 1} />
            ))}
          </ol>
        </section>
      )}
      {rest.length > 0 && (
        <section aria-labelledby="also-worth" className={top.length > 0 ? "mt-6" : ""} data-testid="also-worth">
          <h2 id="also-worth" className={`mb-2 font-sans ${label}`}>
            {top.length > 0 ? "Also worth a look" : "Your matches"}
          </h2>
          <ul className="flex flex-col gap-2" aria-label={top.length > 0 ? "More jobs" : "Matched jobs"}>
            {rest.map((it) => (
              <JobCard key={it.posting.id} item={it} variant="row" />
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

/**
 * No match to show. Three different causes, each with its own next step:
 * - the filters left no job at all ("checked" counts jobs after the filters) -> Clear filters;
 * - jobs were checked but were weak or blocked -> say how many, offer Show blocked (no count on the button:
 *   most blocked jobs are also weak, and those stay hidden even then);
 * - no job to check yet -> nothing to do but wait for the next daily check.
 */
function EmptyFeed({
  checked,
  weak,
  blocked,
  narrowed,
  onShowBlocked,
  onClear,
}: {
  checked: number;
  weak: number;
  blocked: number;
  narrowed: boolean;
  onShowBlocked: () => void;
  onClear: () => void;
}) {
  const filteredOut = narrowed && checked === 0;
  const title = filteredOut ? "No jobs match these filters." : checked === 0 ? "No jobs to check yet." : "No matches today.";
  const parts = [weak > 0 && `${weak} weak`, blocked > 0 && `${blocked} blocked`].filter(Boolean).join(", ");
  const detail = filteredOut
    ? "Clear a filter to see more."
    : checked === 0
      ? "New jobs arrive every day."
      : `We checked ${checked} ${narrowed ? "filtered " : ""}jobs${parts ? `: ${parts}` : ""}. We never pad the list with weak jobs.`;
  return (
    <Card className="flex flex-col items-center gap-2 py-10 text-center" data-testid="feed-empty">
      <Icon name="radar" size={32} className="text-ink-muted" />
      <p className="text-lg font-semibold">{title}</p>
      <p className="text-sm text-ink-muted" data-testid="feed-empty-detail">
        {detail}
      </p>
      <div className="mt-2 flex flex-wrap justify-center gap-2">
        {blocked > 0 && (
          <Button onClick={onShowBlocked} data-testid="feed-show-blocked">
            <Icon name="ban" size={16} />
            Show blocked
          </Button>
        )}
        {narrowed && (
          <Button onClick={onClear} data-testid="feed-clear-filters">
            <Icon name="x" size={16} />
            Clear filters
          </Button>
        )}
        {!narrowed && !filteredOut && checked > 0 && (
          <Link
            to="/welcome?edit=1"
            state={{ from: "/" }}
            className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-line bg-card px-4 text-[0.9375rem] font-medium hover:bg-sunken"
            data-testid="feed-edit-prefs"
          >
            <Icon name="sliders" size={16} />
            Edit preferences
          </Link>
        )}
      </div>
    </Card>
  );
}
