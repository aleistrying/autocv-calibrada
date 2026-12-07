/**
 * AI re-rank (beta, opt-in), kept in one file: the Profile's "Order my matches" choice and the Radar card's
 * AI line. The rules still decide which jobs are shown and their labels; the AI only changes the order.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { KeyboardEvent } from "react";
import { api } from "../api/client";
import type { FeedItem, Preferences, RankMode } from "../api/types";
import { Icon } from "./Icon";
import { ErrorBox } from "./ui";

const MODES: { value: RankMode; label: string }[] = [
  { value: "rules", label: "Rules (default)" },
  { value: "ai", label: "AI re-rank (beta)" },
];

/** "Order my matches": Rules or AI re-rank. Saved at once; the AI choice is disabled when the server has it off. */
export function RankModeToggle({ prefs }: { prefs: Preferences }) {
  const qc = useQueryClient();
  const config = useQuery({ queryKey: ["auth-config"], queryFn: api.authConfig, staleTime: Infinity });
  const enabled = config.data?.rerank_enabled === true;
  const current: RankMode = prefs.rank_mode ?? "rules";
  const save = useMutation({
    mutationFn: (rank_mode: RankMode) => {
      const rest: Partial<Preferences> = { ...prefs };
      delete rest.updated_at; // read-only on the server
      return api.updateProfile({ preferences: { ...(rest as Omit<Preferences, "updated_at">), rank_mode } });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["profile"] });
      void qc.invalidateQueries({ queryKey: ["feed"] });
    },
  });
  const pick = (v: RankMode) => {
    if (v !== current && (v === "rules" || enabled) && !save.isPending) save.mutate(v);
  };
  const onKeys = (e: KeyboardEvent<HTMLDivElement>) => {
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) return;
    e.preventDefault();
    const next: RankMode = current === "rules" ? "ai" : "rules";
    pick(next);
    e.currentTarget.querySelector<HTMLElement>(`[data-value="${next}"]`)?.focus();
  };
  return (
    <div className="mt-3 flex flex-col gap-1.5 border-t border-line pt-3" data-testid="rank-mode">
      <span id="rank-mode-label" className="text-sm font-semibold">
        Order my matches
      </span>
      <div
        role="radiogroup"
        aria-labelledby="rank-mode-label"
        aria-describedby="rank-mode-help"
        className="inline-flex self-start rounded-lg border border-line bg-sunken p-0.5"
        onKeyDown={onKeys}
      >
        {MODES.map((m) => {
          const on = m.value === current;
          const off = m.value === "ai" && !enabled;
          return (
            <button
              key={m.value}
              type="button"
              role="radio"
              aria-checked={on}
              aria-disabled={off || undefined}
              tabIndex={on ? 0 : -1}
              data-value={m.value}
              data-testid={`rank-mode-${m.value}`}
              onClick={() => pick(m.value)}
              className={`min-h-9 whitespace-nowrap rounded-md px-2.5 text-sm transition-colors duration-[var(--dur-1)] sm:px-3 ${
                on ? "bg-card font-semibold text-ink shadow-card" : "font-medium text-ink-muted hover:text-ink"
              } ${off ? "cursor-not-allowed opacity-60 hover:text-ink-muted" : ""}`}
            >
              {m.label}
            </button>
          );
        })}
      </div>
      <p id="rank-mode-help" className="text-sm text-ink-muted">
        {enabled
          ? "AI re-rank sends your profile, without contact details, to an AI model that re-orders your top matches. Labels and hidden jobs stay the same."
          : "AI re-rank is off on this server. Your matches are in the rules order."}
      </p>
      <ErrorBox error={save.error} />
    </div>
  );
}

/** The Radar card's "Why first (AI)" line, only for jobs the AI judge ordered. Marked as AI in words and icon. */
export function AiReason({ item }: { item: FeedItem }) {
  const ai = item.ai_rerank;
  if (!ai) return null;
  return (
    <p className="flex items-start gap-2 rounded-lg bg-sunken px-3 py-2 text-sm" data-testid="ai-reason">
      <Icon name="sparkles" size={16} className="mt-0.5 shrink-0 text-ink-muted" />
      <span className="min-w-0">
        <strong className="font-semibold">Why first (AI):</strong> {ai.reason}
        {ai.quote && <span className="mt-0.5 block text-ink-muted">“{ai.quote}”</span>}
      </span>
    </p>
  );
}
