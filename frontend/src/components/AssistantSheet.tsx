/**
 * Assistant side sheet. The user asks a question; the answer always shows which tools were used and
 * why (chips), and its sources (click a posting source to open the job drawer). A no-match answer
 * gets its own muted styling and says so in words. Write actions arrive as `proposed_action` and only run
 * after Approve; Cancel says that nothing changed. Every answer can be rated (thumbs, saved as
 * `agent_answer` feedback). A failed call shows the error with "Try again", which repeats the question.
 * Layout: header, a scrolling answer area, and the question box pinned at the bottom.
 */
import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { ApiError, api } from "../api/client";
import type { AgentAnswer } from "../api/types";
import type { Tone } from "../design/tokens";
import { useAiInfo } from "./AiMode";
import { Icon, type IconName } from "./Icon";
import { useJobDrawer } from "./JobDrawer";
import { Button, ErrorBox, Pill, inputClass } from "./ui";
import { useSingleFlight } from "../lib/useSingleFlight";

/** Short chip label -> the full question it asks. */
const EXAMPLES = [
  { label: "Jobs in Ottawa", question: "Which jobs match me in Ottawa?" },
  { label: "Skills I'm missing", question: "What skills am I missing for my saved jobs?" },
  { label: "Why my top job?", question: "Why is my top job a match?" },
];

/** Plain-words names for the tools the assistant can call. Unknown tools show their own name. */
const TOOL_NAMES: Record<string, string> = {
  search_jobs: "Search your matches",
  explain_match: "Explain a match",
  search_postings: "Search job text",
  skill_gaps: "Check skill gaps",
  update_application: "Change an application",
};

const CANCELLED = "Cancelled. Nothing was changed.";

const CONFIDENCE: Record<AgentAnswer["confidence"], { tone: Tone; icon: IconName; label: string }> = {
  high: { tone: "ok", icon: "circleCheck", label: "High confidence" },
  medium: { tone: "warn", icon: "circleHalf", label: "Medium confidence" },
  low: { tone: "bad", icon: "alert", label: "Low confidence" },
};

export function AssistantSheet({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const ai = useAiInfo();
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<AgentAnswer | null>(null);
  const [actionResult, setActionResult] = useState<string | null>(null);
  const qc = useQueryClient();

  const ask = useMutation({
    mutationFn: (q: string) => api.ask(q),
    onMutate: () => {
      setAnswer(null);
      setActionResult(null);
    },
    onSuccess: (a) => {
      setAnswer(a);
      // The question now shows as a bubble above the answer; an empty box is ready for the next one. On an
      // error the text stays, so the user can send it again.
      setQuestion("");
    },
  });
  const approve = useMutation({
    mutationFn: (runId: number) => api.approve(runId),
    onSuccess: (r) => {
      setActionResult(r.message); // shown once, inline under the answer (no toast on top of it)
      setAnswer((a) => (a ? { ...a, proposed_action: null } : a));
      qc.invalidateQueries({ queryKey: ["applications"] });
      qc.invalidateQueries({ queryKey: ["feed"] });
    },
  });

  // One approve at a time: a double click sends one request (the second used to get a 409 "already approved").
  const runApprove = useSingleFlight((runId: number) => approve.mutateAsync(runId));

  const send = () => {
    if (question.trim().length >= 2) ask.mutate(question.trim());
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    send();
  };
  // Enter sends, Shift+Enter adds a new line.
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  };
  const pendingAction = answer?.proposed_action ?? null;
  // A 404 means the proposal's run is gone (e.g. the demo database was reset): it can never be approved, so the
  // card says so in plain words and Approve is disabled, instead of showing the API's raw "not found" message.
  const expired = approve.error instanceof ApiError && approve.error.status === 404;
  const empty = !answer && !ask.isPending && !ask.error;
  const canAsk = question.trim().length >= 2;
  const cancelled = actionResult === CANCELLED;

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="anim-scrim fixed inset-0 z-30 bg-scrim" />
        <Dialog.Content
          className="anim-panel fixed right-0 top-0 z-30 flex h-full w-full max-w-lg flex-col border-l border-line bg-card shadow-xl"
          aria-describedby="assistant-desc"
          onCloseAutoFocus={(e) => {
            // The Ask button opens this sheet but is not a Dialog.Trigger, so give the focus back to it by hand.
            e.preventDefault();
            document.querySelector<HTMLElement>('[data-testid="ask-open"]')?.focus();
          }}
          data-testid="assistant-sheet"
        >
          <div className="flex items-center gap-3 border-b border-line px-5 py-3">
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-acc text-acc-ink">
              <Icon name="sparkles" size={20} />
            </span>
            <div className="min-w-0 flex-1">
              <Dialog.Title className="text-lg font-bold leading-tight">Assistant</Dialog.Title>
              <p id="assistant-desc" className="text-sm text-ink-muted" data-testid="assistant-ai-mode">
                Answers from your jobs, with sources · AI: {ai?.label ?? "…"}
              </p>
            </div>
            <Dialog.Close asChild>
              <Button variant="ghost" size="icon" aria-label="Close assistant">
                <Icon name="x" size={20} />
              </Button>
            </Dialog.Close>
          </div>

          <div className="flex flex-1 flex-col gap-4 overflow-y-auto px-5 py-4">
            {empty && (
              <div className="flex flex-col items-start gap-3 pt-2">
                <p className="text-[1.0625rem] font-semibold">Try one</p>
                <div className="flex flex-wrap gap-2">
                  {EXAMPLES.map((ex) => (
                    <button
                      key={ex.label}
                      type="button"
                      className="inline-flex min-h-10 items-center gap-2 rounded-full border border-line bg-bg px-4 text-sm font-medium hover:bg-sunken"
                      onClick={() => {
                        setQuestion(ex.question);
                        ask.mutate(ex.question);
                      }}
                      data-testid="assistant-suggestion"
                    >
                      {ex.label}
                    </button>
                  ))}
                </div>
                <p className="flex items-center gap-2 text-sm text-ink-muted">
                  <Icon name="shield" size={16} />
                  Changes only after you approve.
                </p>
              </div>
            )}

            {ask.variables && (answer || ask.isPending || ask.error) && (
              <p className="ml-auto max-w-[85%] rounded-2xl rounded-br-md bg-sunken px-4 py-2 text-[0.9375rem]" data-testid="assistant-question">
                {ask.variables}
              </p>
            )}
            {ask.isPending && (
              <p role="status" className="flex items-center gap-2 text-sm text-ink-muted">
                <Icon name="loader" size={16} className="animate-spin" />
                Checking your jobs…
              </p>
            )}
            <ErrorBox error={ask.error} onRetry={ask.variables ? () => ask.mutate(ask.variables) : undefined} />

            {answer && !ask.isPending && (
              <AnswerView
                answer={answer}
                onClose={() => onOpenChange(false)}
                action={
                  pendingAction && (
                    <div
                      className="anim-rise flex flex-col gap-2 rounded-xl border-2 border-acc bg-bg p-4"
                      role="region"
                      aria-label="Proposed action"
                      data-testid="proposed-action"
                    >
                      <p className="flex items-center gap-2 text-sm font-semibold">
                        <Icon name="shield" size={16} />
                        Needs your OK
                      </p>
                      <p className="text-[1.0625rem] font-semibold">{pendingAction.summary}</p>
                      <div className="mt-1 flex gap-2">
                        <Button
                          variant="primary"
                          size="lg"
                          onClick={() => runApprove(pendingAction.run_id)}
                          disabled={approve.isPending || expired}
                          data-testid="approve-button"
                        >
                          {approve.isPending ? (
                            <Icon name="loader" size={18} className="animate-spin" />
                          ) : (
                            <Icon name="check" size={18} />
                          )}
                          {approve.isPending ? "Approving…" : "Approve"}
                        </Button>
                        <Button
                          variant="ghost"
                          size="lg"
                          disabled={approve.isPending}
                          onClick={() => {
                            if (answer) setAnswer({ ...answer, proposed_action: null });
                            setActionResult(CANCELLED);
                          }}
                          data-testid="cancel-action"
                        >
                          Cancel
                        </Button>
                      </div>
                      {expired ? (
                        <p role="status" className="flex items-center gap-2 text-sm font-medium" data-testid="action-expired">
                          <Icon name="clock" size={16} />
                          This suggestion has expired. Ask again.
                        </p>
                      ) : (
                        <ErrorBox error={approve.error} />
                      )}
                    </div>
                  )
                }
              />
            )}

            {actionResult && (
              <p
                role="status"
                className={`anim-rise flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium ${
                  cancelled ? "bg-sunken text-ink-muted" : "bg-ok-bg text-ok"
                }`}
                data-testid="action-result"
                data-cancelled={cancelled}
              >
                <Icon name={cancelled ? "ban" : "circleCheck"} size={18} />
                {actionResult}
              </p>
            )}
          </div>

          <form onSubmit={submit} className="flex items-end gap-2 border-t border-line px-5 py-3">
            <label htmlFor="assistant-q" className="sr-only">
              Your question
            </label>
            <textarea
              id="assistant-q"
              className={`${inputClass} flex-1 resize-none`}
              rows={2}
              maxLength={1000}
              value={question}
              placeholder="Ask about your jobs"
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={onKey}
              data-testid="assistant-input"
            />
            <Button
              variant={pendingAction ? "secondary" : "primary"}
              size="lg"
              type="submit"
              disabled={ask.isPending || !canAsk}
              data-testid="assistant-send"
            >
              <Icon name="send" size={18} />
              Ask
            </Button>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/** The answer, then the approval card (when the assistant proposes a change), then tools and sources. */
function AnswerView({ answer, onClose, action }: { answer: AgentAnswer; onClose: () => void; action?: ReactNode }) {
  const { open } = useJobDrawer();
  const conf = CONFIDENCE[answer.confidence];
  return (
    <section aria-live="polite" className="anim-rise flex flex-col gap-4">
      <div
        className={
          answer.no_match
            ? "rounded-2xl rounded-bl-md border border-dashed border-line-strong p-4 text-ink-muted"
            : "rounded-2xl rounded-bl-md bg-bg p-4"
        }
        data-testid="assistant-answer"
        data-no-match={answer.no_match}
      >
        {answer.no_match && (
          <p className="mb-1 flex items-center gap-2 text-sm font-semibold">
            <Icon name="search" size={16} />
            No match in your jobs or profile
          </p>
        )}
        <p className="whitespace-pre-line text-[0.9375rem] leading-relaxed">{answer.answer}</p>
        <div className="mt-3">
          <Pill tone={conf.tone} icon={conf.icon} testId="assistant-confidence">
            {conf.label}
          </Pill>
        </div>
      </div>

      {action}
      <AnswerFeedback runId={answer.run_id} />

      {answer.tools_used.length > 0 && (
        <div>
          <h3 className="mb-2 text-sm font-semibold text-ink-muted">Tools used</h3>
          <ul className="flex flex-col gap-2">
            {answer.tools_used.map((t, i) => (
              <li key={i} className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-sm" data-testid="tool-chip">
                <span
                  className="inline-flex items-center gap-1 self-center rounded-full bg-sunken px-2.5 py-1 text-[0.8125rem] font-semibold"
                  title={t.tool}
                >
                  <Icon name="wrench" size={14} />
                  {TOOL_NAMES[t.tool] ?? t.tool}
                </span>
                <span className="text-ink-muted">{t.why}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {answer.sources.length > 0 && (
        <div>
          <h3 className="mb-2 text-sm font-semibold text-ink-muted">Sources ({answer.sources.length})</h3>
          <ul className="flex flex-col gap-2">
            {answer.sources.map((s, i) => (
              <li key={`${s.kind}-${s.id}-${i}`}>
                {s.kind === "posting" ? (
                  <button
                    type="button"
                    className="flex w-full items-start gap-3 rounded-lg border border-line bg-card px-3 py-2 text-left hover:border-line-strong hover:bg-sunken"
                    onClick={() => {
                      onClose();
                      open(s.id);
                    }}
                    data-testid="source-chip"
                    data-posting-id={s.id}
                  >
                    <Icon name="fileText" size={18} className="mt-0.5 text-ink-muted" />
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-semibold underline underline-offset-4">{s.title}</span>
                      {s.quote && <span className="mt-0.5 block text-sm text-ink-muted">“{s.quote}”</span>}
                    </span>
                    <Icon name="chevronRight" size={16} className="mt-0.5 text-ink-muted" />
                  </button>
                ) : (
                  <div className="flex items-start gap-3 rounded-lg border border-line px-3 py-2" data-testid="source-chip">
                    <Icon name="user" size={18} className="mt-0.5 text-ink-muted" />
                    <span className="min-w-0 flex-1 text-sm">
                      <span className="block font-semibold">{s.title} (your profile)</span>
                      {s.quote && <span className="mt-0.5 block text-ink-muted">“{s.quote}”</span>}
                    </span>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

/** Thumbs on one answer, saved as `agent_answer` feedback (a second click changes the vote). Without a stored run id nothing is shown. */
function AnswerFeedback({ runId }: { runId: number | null }) {
  const send = useMutation({ mutationFn: (value: 1 | -1) => api.feedback("agent_answer", runId as number, value) });
  if (runId === null) return null;
  const sent = send.isSuccess ? send.variables : null;
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="answer-feedback">
      <span className="font-semibold">Useful answer?</span>
      <Button
        variant="ghost"
        size="icon"
        aria-label="Useful answer"
        aria-pressed={sent === 1}
        className="aria-pressed:bg-ok-bg aria-pressed:text-ok"
        disabled={send.isPending}
        onClick={() => send.mutate(1)}
        data-testid="answer-feedback-up"
      >
        <Icon name="thumbUp" size={18} />
      </Button>
      <Button
        variant="ghost"
        size="icon"
        aria-label="Not useful answer"
        aria-pressed={sent === -1}
        className="aria-pressed:bg-bad-bg aria-pressed:text-bad"
        disabled={send.isPending}
        onClick={() => send.mutate(-1)}
        data-testid="answer-feedback-down"
      >
        <Icon name="thumbDown" size={18} />
      </Button>
      {sent !== null && (
        <span role="status" className="text-ink-muted">
          Thanks, noted.
        </span>
      )}
      <ErrorBox error={send.error} />
    </div>
  );
}
