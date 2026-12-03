/**
 * Assistant side sheet. The user asks a question; the answer always shows which tools were used and
 * why (chips), and its sources (click a posting source to open the job drawer). A no-match answer
 * gets its own muted styling. Write actions arrive as `proposed_action` and only run after Approve.
 */
import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { AgentAnswer } from "../api/types";
import { useJobDrawer } from "./JobDrawer";
import { Button, ErrorBox, inputClass } from "./ui";

const EXAMPLES = ["Which jobs match me in Ottawa?", "What skills am I missing for my saved jobs?", "Why is my top job a match?"];

export function AssistantSheet({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<AgentAnswer | null>(null);
  const [actionResult, setActionResult] = useState<string | null>(null);
  const qc = useQueryClient();

  const ask = useMutation({
    mutationFn: (q: string) => api.ask(q),
    onSuccess: (a) => {
      setAnswer(a);
      setActionResult(null);
    },
  });
  const approve = useMutation({
    mutationFn: (runId: number) => api.approve(runId),
    onSuccess: (r) => {
      setActionResult(r.message);
      setAnswer((a) => (a ? { ...a, proposed_action: null } : a));
      qc.invalidateQueries({ queryKey: ["applications"] });
      qc.invalidateQueries({ queryKey: ["feed"] });
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (question.trim().length >= 2) ask.mutate(question.trim());
  };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-30 bg-ink/30" />
        <Dialog.Content
          className="fixed right-0 top-0 z-30 flex h-full w-full max-w-md flex-col gap-4 overflow-y-auto bg-surface p-4 shadow-xl"
          aria-describedby="assistant-desc"
        >
          <div className="flex items-start justify-between">
            <div>
              <Dialog.Title className="text-xl font-semibold">Assistant</Dialog.Title>
              <p id="assistant-desc" className="text-sm text-ink-muted">
                Answers only from your jobs and profile, and shows its tools and sources.
              </p>
            </div>
            <Dialog.Close asChild>
              <Button variant="ghost" aria-label="Close assistant">
                ✕
              </Button>
            </Dialog.Close>
          </div>

          <form onSubmit={submit} className="flex flex-col gap-2">
            <label htmlFor="assistant-q" className="text-sm font-semibold">
              Your question
            </label>
            <textarea
              id="assistant-q"
              className={inputClass}
              rows={3}
              maxLength={1000}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
            />
            <div className="flex flex-wrap gap-2">
              {EXAMPLES.map((ex) => (
                <button key={ex} type="button" className="rounded-full border border-line px-2 py-1 text-xs" onClick={() => setQuestion(ex)}>
                  {ex}
                </button>
              ))}
            </div>
            <Button variant="primary" type="submit" disabled={ask.isPending}>
              {ask.isPending ? "Thinking…" : "Ask"}
            </Button>
          </form>
          <ErrorBox error={ask.error} />

          {answer && <AnswerView answer={answer} onClose={() => onOpenChange(false)} />}

          {answer?.proposed_action && (
            <div className="rounded-lg border-2 border-accent p-3" role="region" aria-label="Proposed action">
              <p className="text-sm font-semibold">
                <span aria-hidden>✎ </span>The assistant wants to make a change:
              </p>
              <p className="text-sm">{answer.proposed_action.summary}</p>
              <p className="mt-1 text-xs text-ink-muted">Nothing changes until you approve.</p>
              <div className="mt-2 flex gap-2">
                <Button onClick={() => approve.mutate(answer.proposed_action!.run_id)} disabled={approve.isPending}>
                  Approve
                </Button>
                <Button variant="ghost" onClick={() => setAnswer({ ...answer, proposed_action: null })}>
                  Cancel
                </Button>
              </div>
              <ErrorBox error={approve.error} />
            </div>
          )}
          {actionResult && (
            <p role="status" className="text-sm">
              <span aria-hidden>✓ </span>
              {actionResult}
            </p>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function AnswerView({ answer, onClose }: { answer: AgentAnswer; onClose: () => void }) {
  const { open } = useJobDrawer();
  return (
    <section aria-live="polite" className="flex flex-col gap-3">
      <div
        className={answer.no_match ? "rounded-lg border border-dashed border-blocked p-3 text-ink-muted" : "rounded-lg bg-bg p-3"}
        data-testid="assistant-answer"
      >
        {answer.no_match && <span aria-hidden>∅ </span>}
        <span className="whitespace-pre-line">{answer.answer}</span>
        <p className="mt-1 text-xs text-ink-muted">Confidence: {answer.confidence}</p>
      </div>

      {answer.tools_used.length > 0 && (
        <div>
          <h3 className="mb-1 text-sm font-semibold">Tools used</h3>
          <ul className="flex flex-col gap-1">
            {answer.tools_used.map((t, i) => (
              <li key={i} className="text-sm" data-testid="tool-chip">
                <span className="mr-2 inline-flex items-center gap-1 rounded-full border border-ink px-2 py-0.5 text-xs font-semibold">
                  <span aria-hidden>⚙</span>
                  {t.tool}
                </span>
                <span className="text-ink-muted">why: {t.why}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {answer.sources.length > 0 && (
        <div>
          <h3 className="mb-1 text-sm font-semibold">Sources</h3>
          <ul className="flex flex-col gap-2">
            {answer.sources.map((s, i) => (
              <li key={`${s.kind}-${s.id}-${i}`} className="text-sm">
                {s.kind === "posting" ? (
                  <button
                    type="button"
                    className="font-semibold underline"
                    onClick={() => {
                      onClose();
                      open(s.id);
                    }}
                  >
                    {s.title}
                  </button>
                ) : (
                  <span className="font-semibold">{s.title} (your profile)</span>
                )}
                {s.quote && <blockquote className="border-l-4 border-line pl-2 italic text-ink-muted">“{s.quote}”</blockquote>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
