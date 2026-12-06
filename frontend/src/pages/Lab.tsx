/**
 * Lab (internal): evaluation metrics over time, one line chart per suite+metric with one line per
 * variant; the latest run of each variant; LLM call stats; ingest runs with a "Run ingest now" button.
 * Data comes from eval_runs (written by `python scripts/dev.py eval`), llm_calls and ingest_runs.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client";
import type { EvalRun } from "../api/types";
import { Button, Card, ErrorBox, Loading, PageTitle } from "../components/ui";
import { Icon } from "../components/Icon";
import { chartColors } from "../design/tokens";
import { formatDateTime } from "../format";

// Distinguishable line colors (tokens.ts); lines also differ by dash pattern so color is not the only cue.
const LINE_COLORS = chartColors.lines;
/** Secondary table columns are left out on phones (the summary line above still has them). */
const WIDE_ONLY = "hidden sm:table-cell";
const DASHES = ["", "6 3", "2 2", "8 4 2 4"];

function groupBy<V>(xs: V[], key: (x: V) => string): Record<string, V[]> {
  const out: Record<string, V[]> = {};
  for (const x of xs) (out[key(x)] ??= []).push(x);
  return out;
}

export function Lab() {
  const runs = useQuery({ queryKey: ["eval-runs"], queryFn: () => api.evalRuns() });
  const bySuite = groupBy(runs.data ?? [], (r) => r.suite);
  return (
    <>
      <PageTitle title="Lab" subtitle="Internal: eval metrics over time." />
      {runs.isPending && <Loading />}
      <ErrorBox error={runs.error} />
      <div className="flex flex-col gap-6">
        {runs.data && runs.data.length === 0 && (
          <Card>
            <p>
              No evaluation runs yet. Run <code>python scripts/dev.py eval</code>.
            </p>
          </Card>
        )}
        {Object.entries(bySuite).map(([suite, list]) => (
          <SuiteSection key={suite} suite={suite} runs={list} />
        ))}
        <LlmStats />
        <IngestRuns />
      </div>
    </>
  );
}

function SuiteSection({ suite, runs }: { suite: string; runs: EvalRun[] }) {
  const metrics = [...new Set(runs.flatMap((r) => Object.keys(r.metrics)))].sort();
  const variants = [...new Set(runs.map((r) => r.variant))].sort();
  const latest = variants.map((v) => runs.filter((r) => r.variant === v).sort((a, b) => b.created_at.localeCompare(a.created_at))[0]);

  return (
    <Card>
      <h2 className="mb-2 text-lg font-semibold capitalize">{suite.replace("_", " ")}</h2>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="mb-1 text-left text-sm font-semibold">Latest run per variant</caption>
          <thead>
            <tr className="border-b border-line">
              <th className="py-1 pr-2">Variant</th>
              <th className="py-1 pr-2">n</th>
              {metrics.map((m) => (
                <th key={m} className="py-1 pr-2">
                  {m}
                </th>
              ))}
              <th className="py-1">When</th>
            </tr>
          </thead>
          <tbody>
            {latest.map((r) => (
              <tr key={r.variant} className="border-b border-line last:border-0">
                <td className="py-1 pr-2 font-semibold">{r.variant}</td>
                <td className="py-1 pr-2">{r.n}</td>
                {metrics.map((m) => (
                  <td key={m} className="py-1 pr-2">
                    {r.metrics[m] !== undefined ? r.metrics[m].toFixed(3) : "—"}
                  </td>
                ))}
                <td className="py-1">{formatDateTime(r.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
        {metrics.map((m) => (
          <MetricChart key={m} metric={m} runs={runs} variants={variants} />
        ))}
      </div>
    </Card>
  );
}

function MetricChart({ metric, runs, variants }: { metric: string; runs: EvalRun[]; variants: string[] }) {
  // One row per timestamp; one column per variant.
  const rows = Object.entries(groupBy(runs, (r) => r.created_at))
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([at, rs]) => {
      const row: Record<string, number | string> = { at: formatDateTime(at) };
      for (const r of rs) if (r.metrics[metric] !== undefined) row[r.variant] = r.metrics[metric];
      return row;
    });
  return (
    <figure>
      <figcaption className="mb-1 text-sm font-semibold">{metric}</figcaption>
      <div className="h-56 w-full">
        <ResponsiveContainer>
          <LineChart data={rows} margin={{ top: 8, right: 8, bottom: 8, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke={chartColors.grid} />
            <XAxis dataKey="at" tick={{ fontSize: 12, fill: chartColors.text }} stroke={chartColors.grid} />
            <YAxis tick={{ fontSize: 12, fill: chartColors.text }} stroke={chartColors.grid} width={44} />
            <Tooltip contentStyle={{ background: "var(--card)", border: "1px solid var(--line)", color: "var(--ink)" }} />
            <Legend wrapperStyle={{ fontSize: 12 }} formatter={(value) => <span className="text-ink">{value}</span>} />
            {variants.map((v, i) => (
              <Line
                key={v}
                type="monotone"
                dataKey={v}
                stroke={LINE_COLORS[i % LINE_COLORS.length]}
                strokeDasharray={DASHES[i % DASHES.length]}
                dot
                connectNulls
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

function LlmStats() {
  const stats = useQuery({ queryKey: ["llm-stats"], queryFn: api.llmStats });
  return (
    <Card>
      <h2 className="mb-2 text-lg font-semibold">LLM calls</h2>
      {stats.isPending && <Loading />}
      <ErrorBox error={stats.error} />
      {stats.data && (
        <>
          <p className="mb-2 text-sm">
            {stats.data.total_calls} calls · error rate {(stats.data.error_rate * 100).toFixed(1)}% · cache hits{" "}
            {(stats.data.cache_hit_rate * 100).toFixed(1)}% · p50 {Math.round(stats.data.p50_ms)} ms · p95{" "}
            {Math.round(stats.data.p95_ms)} ms
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">LLM calls by purpose and prompt version</caption>
              <thead>
                <tr className="border-b border-line">
                  {["Purpose", "Prompt", "Provider / model", "Calls", "Errors", "Cache", "p50 ms", "p95 ms", "Tokens in/out"].map((h, i) => (
                    <th key={h} className={`py-1 pr-2 ${i >= 5 ? WIDE_ONLY : ""}`}>
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {stats.data.rows.map((r, i) => (
                  <tr key={i} className="border-b border-line last:border-0">
                    <td className="py-1 pr-2">{r.purpose}</td>
                    <td className="py-1 pr-2">
                      {r.prompt_name}.{r.prompt_version}
                    </td>
                    <td className="py-1 pr-2">
                      {r.provider} / {r.model || "—"}
                    </td>
                    <td className="py-1 pr-2">{r.calls}</td>
                    <td className="py-1 pr-2">{r.errors}</td>
                    <td className={`py-1 pr-2 ${WIDE_ONLY}`}>{r.cache_hits}</td>
                    <td className={`py-1 pr-2 ${WIDE_ONLY}`}>{Math.round(r.p50_ms)}</td>
                    <td className={`py-1 pr-2 ${WIDE_ONLY}`}>{Math.round(r.p95_ms)}</td>
                    <td className={`py-1 pr-2 ${WIDE_ONLY}`}>
                      {r.input_tokens}/{r.output_tokens}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Card>
  );
}

function IngestRuns() {
  const qc = useQueryClient();
  const runs = useQuery({ queryKey: ["ingest-runs"], queryFn: api.ingestRuns });
  const start = useMutation({
    mutationFn: api.runIngest,
    onSuccess: () => setTimeout(() => qc.invalidateQueries({ queryKey: ["ingest-runs"] }), 1000),
  });
  return (
    <Card>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">Ingest runs</h2>
        <Button variant="primary" onClick={() => start.mutate()} disabled={start.isPending}>
          Run ingest now
        </Button>
      </div>
      {start.data && (
        <p role="status" className="text-sm">
          <Icon name="circleCheck" size={16} className="mr-1 inline text-ok" />
          Started run {start.data.run_ids.join(", ")}
        </p>
      )}
      <ErrorBox error={start.error ?? runs.error} />
      {runs.isPending && <Loading />}
      {runs.data && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Recent ingest runs</caption>
            <thead>
              <tr className="border-b border-line">
                {["#", "Source", "Started", "Status", "Counts", "Error"].map((h) => (
                  <th key={h} className="py-1 pr-2">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {runs.data.map((r) => (
                <tr key={r.id} className="border-b border-line last:border-0">
                  <td className="py-1 pr-2">{r.id}</td>
                  <td className="py-1 pr-2">{r.source}</td>
                  <td className="py-1 pr-2">{formatDateTime(r.started_at)}</td>
                  <td className="py-1 pr-2">
                    <span className="inline-flex items-center gap-1">
                      <Icon
                        name={r.status === "ok" ? "check" : r.status === "failed" ? "x" : "clock"}
                        size={14}
                        className={r.status === "ok" ? "text-ok" : r.status === "failed" ? "text-bad" : "text-ink-muted"}
                      />
                      {r.status}
                    </span>
                  </td>
                  <td className="py-1 pr-2">
                    {Object.entries(r.counts)
                      .filter(([, v]) => v)
                      .map(([k, v]) => `${k} ${v}`)
                      .join(", ")}
                  </td>
                  <td className="py-1 pr-2">{r.error ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
