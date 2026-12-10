/**
 * Monitoring (admins only): one live screen of measured numbers from GET /v1/admin/metrics, polled every 10 s.
 * A KPI strip answers "is it healthy?" first; five cards below hold service, AI usage, guardrails, jobs data and
 * matching quality. Every number carries its time window and a "how measured" tooltip (hover or keyboard focus);
 * nothing here is typed in, and users appear only as "user #id". Charts are plain divs, no chart library.
 */
import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useState, type ReactNode } from "react";
import { api } from "../api/client";
import type { CountItem, DayCount, Metrics, UserMatchStats } from "../api/types";
import { Card, ErrorBox, Loading, Pill } from "../components/ui";
import { Icon, type IconName } from "../components/Icon";
import { toneClass, type Tone } from "../design/tokens";
import { formatShortDateTime, pct } from "../format";

const POLL_MS = 10_000;

// ------------------------------------------------------------------------------------------------ formatting
const num = (n: number) => (n >= 10_000 ? `${(n / 1000).toFixed(n >= 100_000 ? 0 : 1)}k` : n.toLocaleString("en-CA"));
const ms = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)} s` : `${Math.round(n)} ms`);
const usd = (n: number) => (n === 0 ? "$0" : n < 0.01 ? `$${n.toFixed(4)}` : `$${n.toFixed(2)}`);
function duration(s: number) {
  if (s < 90) return `${Math.round(s)} s`;
  if (s < 5400) return `${Math.round(s / 60)} min`;
  if (s < 172_800) return `${(s / 3600).toFixed(1)} h`;
  return `${(s / 86_400).toFixed(1)} d`;
}
const share = (part: number, whole: number) => (whole ? part / whole : 0);

/** Names of the guardrails that refused a request (backend/app/metrics.py) in 1-3 words. */
const HIT_NAMES: Record<string, string> = {
  "req-ip": "Requests / address",
  "req-user": "Requests / user",
  "signup-ip": "Sign-ups / address",
  user: "AI / user / hour",
  "llm-ip": "AI / address / hour",
  global: "AI daily budget",
  quota_analyze: "Check-a-job quota",
  quota_agent: "Assistant quota",
  quota_upload: "Upload quota",
  quota_other: "AI quota",
  too_many_attempts: "Sign-in attempts",
  demo_full: "Demo full",
  demo_read_only: "Read-only demo",
  request_too_large: "Body too large",
  ai_paused: "AI paused",
};
const hitName = (k: string) => HIT_NAMES[k] ?? k.replace(/[_-]/g, " ");
const codeName = (k: string) => k.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

/** The four labels a user sees on a job, in the order and colours of the feed. */
const LABELS: { key: "strong" | "possible" | "weak" | "blocked"; name: string; bar: string; icon: IconName }[] = [
  { key: "strong", name: "Strong", bar: "bg-ok", icon: "circleCheck" },
  { key: "possible", name: "Possible", bar: "bg-warn", icon: "circleHalf" },
  { key: "weak", name: "Not", bar: "bg-line-strong", icon: "circle" },
  { key: "blocked", name: "Blocked", bar: "bg-bad", icon: "ban" },
];

const EVAL_NAMES: Record<string, string> = {
  strong_precision: "Strong precision",
  strong_recall: "Strong recall",
  shown_precision: "Shown precision",
  shown_recall: "Shown recall",
  false_exclusion_rate: "False blocks",
  answer_accuracy: "Agent accuracy",
  tool_accuracy: "Tool accuracy",
  must_skills_f1: "Must-have F1",
  recall_at_5: "Retrieval R@5",
};
const LOWER_IS_BETTER = new Set(["false_exclusion_rate"]);

// ------------------------------------------------------------------------------------------------ pieces
/** A tooltip on hover and keyboard focus: the "how measured" line of a number. */
function How({ text, children, className = "" }: { text: string; children: ReactNode; className?: string }) {
  const id = useId();
  return (
    <span className={`group relative inline-flex outline-none ${className}`} tabIndex={0} aria-describedby={id}>
      {children}
      <span
        role="tooltip"
        id={id}
        className="pointer-events-none absolute left-0 top-full z-30 mt-1 hidden w-64 rounded-md border border-line bg-card p-2 text-left text-[0.8125rem] font-normal leading-snug text-ink shadow-card group-hover:block group-focus:block"
      >
        {text}
      </span>
    </span>
  );
}

/** The time window chip every number carries. */
function Win({ children }: { children: ReactNode }) {
  return <span className="whitespace-nowrap rounded border border-line px-1.5 py-0.5 font-mono text-xs text-ink-muted">{children}</span>;
}

/** A number with its label. `win` only when it differs from its card's window (the card header shows that one). */
function Stat({ label, value, how, win, tone, testId }: {
  label: string; value: ReactNode; how: string; win?: string; tone?: Tone; testId?: string;
}) {
  return (
    <How text={how} className="min-w-0 flex-col items-start gap-0.5">
      <span className="flex items-center gap-1.5 whitespace-nowrap text-[0.8125rem] text-ink-muted">
        {label}
        {win && <Win>{win}</Win>}
      </span>
      <span
        data-testid={testId}
        className={`text-[1.375rem] font-bold leading-tight tabular-nums ${tone && tone !== "neutral" ? `rounded px-1.5 ${toneClass[tone]}` : ""}`}
      >
        {value}
      </span>
    </How>
  );
}

function Section({ icon, title, win, children, testId, className = "" }: {
  icon: IconName; title: string; win: string; children: ReactNode; testId: string; className?: string;
}) {
  return (
    <Card data-testid={testId} className={`flex min-w-0 flex-col gap-4 ${className}`}>
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-sunken">
          <Icon name={icon} size={18} />
        </span>
        {title}
        <span className="ml-auto">
          <Win>{win}</Win>
        </span>
      </h2>
      {children}
    </Card>
  );
}

/** Vertical bars over time; the error part of each bar is red. Empty days still get a slot. */
function Bars({ points, label, how, height = "h-20" }: {
  points: { key: string; tick: string; count: number; errors?: number }[]; label: string; how: string; height?: string;
}) {
  const max = Math.max(1, ...points.map((p) => p.count));
  return (
    <figure className="min-w-0">
      <How text={how}>
        <figcaption className="mb-1 text-[0.8125rem] text-ink-muted">{label}</figcaption>
      </How>
      <div className={`flex items-end gap-[3px] ${height}`} role="img" aria-label={`${label}: ${points.map((p) => p.count).join(", ")}`}>
        {points.map((p) => (
          <div key={p.key} className="flex h-full min-w-0 flex-1 flex-col justify-end" title={`${p.tick}: ${p.count}${p.errors ? ` (${p.errors} errors)` : ""}`}>
            <div className="w-full bg-bad motion-safe:transition-[height]" style={{ height: `${(100 * (p.errors ?? 0)) / max}%` }} />
            <div
              className="w-full bg-[var(--chart-6)] motion-safe:transition-[height]"
              style={{ height: `${(100 * (p.count - (p.errors ?? 0))) / max}%`, minHeight: p.count ? 2 : 0 }}
            />
          </div>
        ))}
      </div>
      <div className="mt-1 flex justify-between font-mono text-xs text-ink-muted">
        <span>{points[0]?.tick}</span>
        <span>{points[points.length - 1]?.tick}</span>
      </div>
    </figure>
  );
}

const dayPoints = (days: DayCount[]) =>
  days.map((d) => ({ key: d.day, tick: d.day.slice(5), count: d.count, errors: d.errors }));

/** Horizontal bars for a ranked list of counts (guardrail hits, sources). */
function HBars({ items, empty, tone = "bg-[var(--chart-6)]", testId }: {
  items: { name: string; count: number; note?: string }[]; empty: string; tone?: string; testId?: string;
}) {
  if (!items.length) return <p className="flex items-center gap-2 text-base text-ink-muted" data-testid={testId}><Icon name="check" size={16} />{empty}</p>;
  const max = Math.max(1, ...items.map((i) => i.count));
  return (
    <ul className="flex flex-col gap-1.5" data-testid={testId}>
      {items.map((i) => (
        <li key={i.name} className="grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-2 text-sm">
          <span className="break-all">{i.name}</span>
          <span className="h-2.5 rounded-sm bg-sunken">
            <span className={`block h-full rounded-sm ${tone}`} style={{ width: `${(100 * i.count) / max}%` }} />
          </span>
          <span className="text-right font-semibold tabular-nums">{num(i.count)}{i.note && <span className="ml-1 font-normal text-ink-muted">{i.note}</span>}</span>
        </li>
      ))}
    </ul>
  );
}

/** A share of a whole as a filled track, with the value in words next to it. */
function Meter({ label, value, how, win, tone }: { label: string; value: number; how: string; win?: string; tone: Tone }) {
  const fill = { ok: "bg-ok", warn: "bg-warn", bad: "bg-bad", neutral: "bg-line-strong" }[tone];
  return (
    <How text={how} className="w-full flex-col gap-1">
      <span className="flex w-full items-center gap-2 text-sm">
        <span className="text-ink-muted">{label}</span>
        {win && <Win>{win}</Win>}
        <span className="ml-auto font-semibold tabular-nums">{pct(value)}</span>

      </span>
      <span className="h-2.5 w-full rounded-sm bg-sunken">
        <span className={`block h-full rounded-sm ${fill}`} style={{ width: `${Math.min(100, value * 100)}%` }} />
      </span>
    </How>
  );
}

/** Strong / Possible / Not / Blocked as one stacked bar (never colour alone: the legend has icon + word + %). */
function LabelBar({ row, legend = false }: { row: UserMatchStats; legend?: boolean }) {
  return (
    <div className="min-w-0">
      <div className="flex h-3 w-full overflow-hidden rounded-sm bg-sunken" role="img"
        aria-label={LABELS.map((l) => `${l.name} ${pct(share(row[l.key], row.matches))}`).join(", ")}>
        {LABELS.map((l) => (
          <span key={l.key} className={l.bar} style={{ width: `${100 * share(row[l.key], row.matches)}%` }} />
        ))}
      </div>
      {legend && (
        <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-base">

          {LABELS.map((l) => (
            <li key={l.key} className="flex items-center gap-1.5">
              <span className={`h-2.5 w-2.5 rounded-sm ${l.bar}`} />
              <Icon name={l.icon} size={14} className="text-ink-muted" />
              {l.name}
              <span className="font-semibold tabular-nums">{pct(share(row[l.key], row.matches))}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ the page
export function Monitoring() {
  const q = useQuery({ queryKey: ["admin-metrics"], queryFn: () => api.metrics(), refetchInterval: POLL_MS });
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const age = q.dataUpdatedAt ? Math.max(0, Math.round((now - q.dataUpdatedAt) / 1000)) : null;
  const stale = age !== null && age * 1000 > POLL_MS * 3;
  return (
    <>
      <header className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border border-dashed border-line-strong bg-sunken px-4 py-3" data-testid="monitoring-console">
        <h1 className="text-[1.625rem] font-bold leading-tight tracking-tight">Monitoring</h1>
        <Pill tone="neutral" icon="shield">Admins only</Pill>
        <span className="ml-auto flex items-center gap-2 text-sm text-ink-muted" role="status" aria-live="off" data-testid="monitoring-age">
          <span className={`h-2.5 w-2.5 rounded-full ${stale || q.isError ? "bg-bad" : "bg-ok motion-safe:animate-pulse"}`} aria-hidden="true" />
          {age === null ? "Loading" : stale ? `Stale · ${duration(age)} ago` : `Live · ${age} s ago`}
        </span>
      </header>
      {q.isPending && <Loading label="Measuring…" />}
      <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
      {q.data && <Body m={q.data} />}
    </>
  );
}

function Body({ m }: { m: Metrics }) {
  const s = m.service;
  const errRate = s.error_rate_4xx + s.error_rate_5xx;
  const win = s.uptime_s < s.window_s ? duration(s.uptime_s) : `${s.window_s / 60} min`;
  const healthTone: Tone = s.health !== "ok" ? "bad" : s.scheduler === "stopped" ? "warn" : "ok";
  return (
    <div className="flex flex-col gap-4">
      <section aria-label="Summary" className="grid grid-cols-2 gap-x-4 gap-y-3 rounded-md border border-line bg-card p-4 sm:grid-cols-3 lg:grid-cols-6" data-testid="kpis">
        <Stat label="Health" win="now" tone={healthTone} testId="kpi-health"
          value={<span className="inline-flex items-center gap-1.5"><Icon name={healthTone === "ok" ? "circleCheck" : "alert"} size={18} />{s.health === "ok" ? "OK" : "Degraded"}</span>}
          how={`GET /health logic, run now: SELECT 1 on ${s.db} took ${s.db_ms} ms; scheduler ${s.scheduler}.`} />
        <Stat label="Requests/min" win={win} value={s.requests_per_min.toFixed(1)} testId="kpi-rpm"
          how="API requests in the window ÷ minutes, from the http.request log events. This page's own polling is not counted. Resets on restart." />
        <Stat label="Errors" win={win} value={pct(errRate, 1)} testId="kpi-errors"
          tone={s.error_rate_5xx > 0.01 ? "bad" : errRate > 0.1 ? "warn" : "neutral"}
          how={`Responses with status ≥ 400: 4xx ${pct(s.error_rate_4xx, 1)}, 5xx ${pct(s.error_rate_5xx, 1)} of ${s.requests} requests.`} />
        <Stat label="p95 latency" win={win} value={ms(s.p95_ms)} testId="kpi-p95"
          tone={s.p95_ms > 3000 ? "bad" : s.p95_ms > 1000 ? "warn" : "neutral"}
          how={`95th percentile of server time per request (p50 ${ms(s.p50_ms)}), from the request middleware.`} />
        <Stat label="AI cost" win={`${m.ai.window_days} d`} value={m.ai.priced ? usd(m.ai.cost_usd) : "$0"} testId="kpi-cost"
          how={m.ai.priced ? "Σ tokens × the model's USD price per 1M tokens (ai/llm.py price table or BEDROCK_PRICE_*), over llm_calls." : "No priced model in the window: local and fake models cost nothing."} />
        <Stat label="Uptime" win="process" value={duration(s.uptime_s)} testId="kpi-uptime"
          how={`Since this API process started (${formatShortDateTime(s.started_at)}). In-memory numbers reset then.`} />
      </section>

      <div className="grid gap-4 lg:grid-cols-2 xl:grid-cols-3">
        <ServiceCard m={m} win={win} />
        <AICard m={m} />
        <GuardrailsCard m={m} />
        <JobsCard m={m} />
        <MatchingCard m={m} />
      </div>
    </div>
  );
}

function ServiceCard({ m, win }: { m: Metrics; win: string }) {
  const s = m.service;
  const points = s.per_minute.map((p) => ({ key: p.minute, tick: p.minute.slice(11, 16), count: p.requests, errors: p.errors }));
  const maxP95 = Math.max(1, ...s.routes.map((r) => r.p95_ms));
  return (
    <Section icon="activity" title="Service" win={win} testId="sec-service">
      <Bars points={points} label="Requests per minute" how="Requests counted per UTC minute from http.request events; red = status ≥ 400." />
      <How text="Per route group (first path part after /v1): p95 server time, bar scaled to the slowest group; then requests and errors." className="flex-col">
        <span className="text-[0.8125rem] text-ink-muted">p95 by route</span>
      </How>
      <ul className="flex flex-col gap-1.5" data-testid="routes">
        {s.routes.slice(0, 6).map((r) => (
          <li key={r.group} className="grid grid-cols-[minmax(0,7.5rem)_1fr_auto] items-center gap-2 text-sm">
            <span className="break-all font-mono">{r.group}</span>
            <span className="h-2.5 rounded-sm bg-sunken">
              <span className={`block h-full rounded-sm ${r.errors_5xx ? "bg-bad" : "bg-[var(--chart-6)]"}`} style={{ width: `${(100 * r.p95_ms) / maxP95}%` }} />
            </span>
            <span className="whitespace-nowrap text-right tabular-nums">
              <b>{ms(r.p95_ms)}</b> <span className="text-ink-muted">· {r.requests}{r.errors_4xx + r.errors_5xx ? ` · ${r.errors_4xx + r.errors_5xx} err` : ""}</span>
            </span>
          </li>
        ))}
        {!s.routes.length && <li className="text-sm text-ink-muted">No requests yet.</li>}
      </ul>
      <div className="flex flex-wrap gap-2">
        <How text="SELECT 1 on the app database, timed on this request.">
          <Pill tone={s.health === "ok" ? "ok" : "bad"} icon={s.health === "ok" ? "check" : "alert"}>DB {s.db} · {s.db_ms} ms</Pill>
        </How>
        <How text={`Background cron for the daily ingest (INGEST_CRON ${s.ingest_cron}, UTC); next run from the scheduler itself.`}>
          <Pill tone={s.scheduler === "running" ? "ok" : s.scheduler === "stopped" ? "bad" : "neutral"} icon="clock">
            Scheduler {s.scheduler}{s.scheduler_next_run ? ` · next ${formatShortDateTime(s.scheduler_next_run)}` : ""}
          </Pill>
        </How>
      </div>
    </Section>
  );
}

function AICard({ m }: { m: Metrics }) {
  const a = m.ai;
  const win = `${a.window_days} d`;
  return (
    <Section icon="sparkles" title="AI usage" win={win} testId="sec-ai">
      <div className="grid grid-cols-2 gap-3">
        <Stat label="Calls" value={num(a.calls)} how={`Rows in llm_calls (every model call, cache hits included); ${num(a.provider_calls)} reached the model.`} />
        <Stat label="Cache hits" value={pct(a.cache_hit_rate)} how="Share of llm_calls answered from the LLM cache (no model call, no cost)." />
        <Stat label="Failures" value={num(a.failures)} tone={a.failures ? "warn" : "neutral"}
          how={`llm_calls with ok = false: ${a.timeouts} timeouts, ${a.retries} invalid-JSON replies (each one retried once).`} />
        <Stat label="Tokens in/out" value={`${num(a.input_tokens)}/${num(a.output_tokens)}`} how="Input / output tokens the providers reported, summed over llm_calls." />
      </div>
      <Bars points={dayPoints(a.per_day)} label="Calls per day" height="h-16" how="llm_calls per UTC day; red = failed calls." />
      <ul className="flex flex-col divide-y divide-line text-sm" data-testid="ai-rows">
        {a.rows.slice(0, 4).map((r) => (
          <li key={`${r.provider}${r.model}${r.prompt_name}${r.prompt_version}`} className="flex items-center gap-2 py-1.5">
            <span className="flex min-w-0 flex-1 flex-col">
              <b className="break-all">{r.prompt_name} v{r.prompt_version.replace(/^v/, "")}</b>
              <span className="break-all text-[0.8125rem] text-ink-muted">{r.provider}/{r.model}</span>
            </span>
            <span className="whitespace-nowrap tabular-nums">{num(r.calls)}{r.errors ? <span className="text-bad"> · {r.errors} err</span> : ""}</span>
            <span className="w-16 text-right font-semibold tabular-nums">{usd(r.cost_usd)}</span>
          </li>
        ))}
        {!a.rows.length && <li className="py-1.5 text-ink-muted">No model calls in the window.</li>}
      </ul>
      <div className="flex flex-wrap gap-2">
        <How text={`Embedding batches since restart (embed.cache events): ${num(a.embed_texts)} texts asked, ${num(a.embed_computed)} computed by ${a.embed_provider}, the rest from cache. ${num(a.embed_cache_rows)} vectors stored.`}>
          <Pill tone="neutral" icon="search">Embedded {num(a.embed_computed)} of {num(a.embed_texts)} · since restart</Pill>

        </How>
        <How text="LLM_KILL_SWITCH: when on, every AI route answers 503 ai_paused and the rest of the app keeps working.">
          <Pill tone={a.kill_switch ? "warn" : "ok"} icon={a.kill_switch ? "ban" : "check"} testId="kill-switch">
            Kill switch {a.kill_switch ? "on" : "off"}
          </Pill>
        </How>
      </div>
    </Section>
  );
}

function GuardrailsCard({ m }: { m: Metrics }) {
  const g = m.guardrails;
  const named = (xs: CountItem[], name: (k: string) => string) => xs.map((x) => ({ name: name(x.name), count: x.count }));
  return (
    <Section icon="shield" title="Guardrails" win="since restart" testId="sec-guardrails">
      <How text="Requests refused by a limit: ratelimit.hit events (which counter tripped) and the guard error codes of http.request events." className="flex-col">
        <span className="text-[0.8125rem] text-ink-muted">Limit hits</span>
      </How>
      <HBars items={named(g.hits, hitName)} empty="No limit hit" tone="bg-warn" testId="guard-hits" />
      <How text="Uploads refused with an upload error code (size, pages, type, empty or unreadable file)." className="flex-col">
        <span className="text-[0.8125rem] text-ink-muted">Rejected uploads</span>
      </How>
      <HBars items={named(g.rejected_uploads, codeName)} empty="None rejected" tone="bg-bad" testId="guard-uploads" />
      {g.signups_cap > 0 ? (
        <Meter label={`Guest sign-ups ${g.signups_used} / ${g.signups_cap}`} win="now" value={share(g.signups_used, g.signups_cap)}
          tone={g.signups_used >= g.signups_cap ? "bad" : g.signups_used / g.signups_cap > 0.8 ? "warn" : "ok"}
          how="Guest + password accounts that exist now, against GUEST_SIGNUP_MAX_TOTAL (the same count check_signup uses)." />
      ) : (
        <How text="Guest + password accounts that exist now; GUEST_SIGNUP_MAX_TOTAL is 0, so there is no cap.">
          <Pill tone="neutral" icon="user">Guest sign-ups {g.signups_used} · no cap</Pill>
        </How>
      )}
    </Section>
  );
}

function JobsCard({ m }: { m: Metrics }) {
  const j = m.jobs;
  const runTone = (st: string): Tone => (st === "ok" ? "ok" : st === "running" ? "warn" : "bad");
  return (
    <Section icon="briefcase" title="Jobs data" win="now" testId="sec-jobs">
      <div className="grid grid-cols-3 gap-3">
        <Stat label="Active" value={num(j.active)} how="Postings with status active in the postings table." testId="jobs-active" />
        <Stat label="Gone" value={num(j.gone)} how="Postings no longer on their board (status gone after missed ingests)." />
        <Stat label="Total" value={num(j.total)} how="Every row in postings, public and users' checked jobs." />
      </div>
      <Bars points={dayPoints(j.new_per_day)} label="New postings per day" height="h-16" how="Postings by the UTC day they were first seen (postings.first_seen)." />
      <How text="Postings per source (the board they came from): bar and number = active; total when some are gone." className="flex-col">
        <span className="text-[0.8125rem] text-ink-muted">Active by source</span>
      </How>
      <HBars items={j.sources.slice(0, 4).map((x) => ({ name: x.source, count: x.active, note: x.total > x.active ? `of ${num(x.total)}` : undefined }))} empty="No postings" />
      <Meter label="Requirements read" value={j.with_requirements_rate} tone={j.with_requirements_rate >= 0.9 ? "ok" : "warn"}
        how="Active postings whose requirements the extractor filled (postings.requirements not null)." />
      <Meter label="≥ 1 must-have" value={j.with_must_have_rate} tone={j.with_must_have_rate >= 0.8 ? "ok" : "warn"}
        how={`Active postings with at least one must-have skill. The rest are mostly extraction misses, and their fit is capped at ${j.no_skill_fit_cap.toFixed(2)} (never Strong).`} />
      <ul className="flex flex-col gap-1 text-sm" data-testid="ingest-runs">
        {j.runs.slice(0, 4).map((r) => (
          <li key={r.id} className="flex items-start gap-2" title={r.error ?? undefined}>
            <Pill tone={runTone(r.status)} icon={r.status === "ok" ? "check" : r.status === "running" ? "loader" : "x"}>{r.status}</Pill>
            <span className="flex min-w-0 flex-1 flex-col">
              <span className="break-all font-mono">{r.source}</span>
              <span className="tabular-nums text-[0.8125rem] text-ink-muted">+{r.new} new · {formatShortDateTime(r.started_at)}</span>
            </span>
          </li>
        ))}
        {!j.runs.length && <li className="text-ink-muted">No ingest runs yet.</li>}
      </ul>
    </Section>
  );
}

function MatchingCard({ m }: { m: Metrics }) {
  const x = m.matching;
  const o = x.overall;
  return (
    <Section icon="radar" title="Matching" win="now" testId="sec-matching" className="lg:col-span-2 xl:col-span-2">
      <div className="grid gap-4 md:grid-cols-[3fr_2fr]">
        <div className="flex min-w-0 flex-col gap-3">
          <How text={`Labels of stored matches for active postings, all users: Blocked when a gate failed, else the fit label (Strong ≥ ${x.strong_threshold}, Possible ≥ ${x.possible_threshold}).`} className="flex-col">
            <span className="text-[0.8125rem] text-ink-muted">All users · {num(o.matches)} matches</span>
          </How>
          <LabelBar row={o} legend />
          <div className="grid grid-cols-3 gap-3">
            <Stat label="Unknown gate" value={pct(share(o.unknown, o.matches))} tone={share(o.unknown, o.matches) > 0.5 ? "warn" : "neutral"}
              how="Matches not blocked but with at least one gate the CV could not decide (eligibility UNKNOWN)." testId="unknown-rate" />
            <Stat label="Saved" value={num(o.saved)} how="Rows in applications (every job a user saved or tracked)." />
            <Stat label="Applied" value={num(o.applied)} how="Applications whose status is applied, interview, offer or rejected." />
          </div>
          <ul className="flex flex-col gap-2" data-testid="user-rows">
            {x.users.slice(0, 6).map((u) => (
              <li key={u.user} className="grid grid-cols-[minmax(0,8rem)_1fr_auto] items-center gap-2 text-sm">
                <span className="truncate"><b>{u.user}</b> <span className="text-ink-muted">{u.kind}</span></span>
                <LabelBar row={u} />
                <span className="flex items-center gap-1 whitespace-nowrap tabular-nums text-ink-muted" aria-label={`${u.matches} matches, ${u.saved} saved, ${u.applied} applied`}>
                  {u.matches}
                  <Icon name="bookmark" size={13} className="ml-1" />{u.saved}
                  <Icon name="send" size={13} className="ml-1" />{u.applied}
                </span>

              </li>
            ))}
          </ul>
        </div>
        <div className="min-w-0">
          <How text="The newest stored run of each eval (eval_runs, written by `dev.py eval`; the Lab charts the history)." className="flex-col">
            <span className="text-[0.8125rem] text-ink-muted">Latest evals</span>
          </How>
          <ul className="mt-2 grid grid-cols-2 gap-2" data-testid="evals">
            {x.evals.map((e) => {
              const good = LOWER_IS_BETTER.has(e.metric) ? e.value <= 0.1 : e.value >= 0.8;
              return (
                <li key={`${e.suite}${e.metric}`} title={`${e.suite} · ${e.variant} · n=${e.n} · ${formatShortDateTime(e.created_at)}`}
                  className="flex flex-col rounded-md border border-line px-2 py-1.5">
                  <span className="truncate text-[0.8125rem] text-ink-muted">{EVAL_NAMES[e.metric] ?? e.metric}</span>
                  <span className={`text-lg font-bold tabular-nums ${good ? "text-ok" : "text-warn"}`}>
                    <Icon name={good ? "check" : "alert"} size={14} className="mr-1 inline" />
                    {e.value.toFixed(2)}
                  </span>
                </li>
              );
            })}
            {!x.evals.length && <li className="col-span-2 text-base text-ink-muted">No eval runs stored. Run dev.py eval.</li>}
          </ul>
        </div>
      </div>
    </Section>
  );
}
