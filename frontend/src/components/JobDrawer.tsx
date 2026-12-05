/**
 * Job detail drawer (Radix Dialog). Any component can open it with `useJobDrawer().open(postingId)`
 * — the Radar cards and the assistant's sources both do. Shows posting, match details,
 * Save / Mark applied, and thumbs up/down feedback on the match.
 */
import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useState, type ReactNode } from "react";
import { api } from "../api/client";
import type { AppStatus } from "../api/types";
import { formatDate, formatSalary, placeLine } from "../format";
import { MatchDetails } from "./MatchDetails";
import { useToast } from "./toast";
import { Button, ErrorBox, Loading } from "./ui";

const DrawerContext = createContext<{ open: (id: number) => void } | null>(null);

export function useJobDrawer() {
  const ctx = useContext(DrawerContext);
  if (!ctx) throw new Error("useJobDrawer must be used inside <JobDrawerProvider>");
  return ctx;
}

export function JobDrawerProvider({ children }: { children: ReactNode }) {
  const [jobId, setJobId] = useState<number | null>(null);
  return (
    <DrawerContext.Provider value={{ open: setJobId }}>
      {children}
      <Dialog.Root open={jobId !== null} onOpenChange={(o) => !o && setJobId(null)}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-40 bg-ink/40" />
          <Dialog.Content
            className="fixed right-0 top-0 z-50 h-full w-full max-w-xl overflow-y-auto bg-bg p-4 shadow-xl sm:p-6"
            aria-describedby={undefined}
          >
            {jobId !== null && <JobDetailBody key={jobId} id={jobId} />}
            <Dialog.Close asChild>
              <Button variant="ghost" className="absolute right-2 top-2" aria-label="Close job details">
                ✕
              </Button>
            </Dialog.Close>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </DrawerContext.Provider>
  );
}

function JobDetailBody({ id }: { id: number }) {
  const qc = useQueryClient();
  const job = useQuery({ queryKey: ["job", id], queryFn: () => api.job(id) });
  const toast = useToast();

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["job", id] });
    qc.invalidateQueries({ queryKey: ["applications"] });
    qc.invalidateQueries({ queryKey: ["feed"] });
  };
  const track = useMutation({
    mutationFn: async (status: AppStatus) => {
      const existing = job.data?.application;
      return existing ? api.patchApplication(existing.id, { status }) : api.createApplication(id, status);
    },
    onSuccess: (_, status) => {
      refresh();
      toast(status === "saved" ? "Saved to Applications" : "Marked as applied");
    },
  });
  const feedback = useMutation({ mutationFn: (value: 1 | -1) => api.feedback("match", id, value) });
  const sent = feedback.isSuccess ? feedback.variables : null;

  if (job.isPending)
    return (
      <div className="pt-6">
        <Dialog.Title className="sr-only">Job details</Dialog.Title>
        <Loading />
      </div>
    );
  if (job.error)
    return (
      <div className="pt-6">
        <Dialog.Title className="text-xl font-semibold">Job details</Dialog.Title>
        <ErrorBox error={job.error} onRetry={() => void job.refetch()} />
      </div>
    );
  const { posting, match, application } = job.data;
  const salary = formatSalary(posting);

  return (
    <article className="flex flex-col gap-4 pt-6">
      <header>
        <Dialog.Title className="text-xl font-semibold">{posting.title}</Dialog.Title>
        <p className="text-ink-muted">
          {posting.company} · {placeLine(posting)}
        </p>
        <p className="text-sm text-ink-muted">
          {salary ?? "Salary not stated"} · posted {formatDate(posting.published_at)}
          {posting.scope === "private" && " · private (only you can see this)"}
        </p>
        {posting.deadline && <p className="text-sm text-ink-muted">Apply by {formatDate(posting.deadline)}</p>}
        {posting.url && (
          <a className="text-sm underline" href={posting.url} target="_blank" rel="noreferrer">
            Open original posting
          </a>
        )}
      </header>

      <div className="flex flex-wrap gap-2">
        {application ? (
          <p className="text-sm">
            <span aria-hidden>✓ </span>Tracked as <strong>{application.status}</strong>
          </p>
        ) : (
          <Button variant="primary" onClick={() => track.mutate("saved")} disabled={track.isPending}>
            Save
          </Button>
        )}
        {application?.status !== "applied" && (
          <Button
            variant={application ? "primary" : "secondary"}
            onClick={() => track.mutate("applied")}
            disabled={track.isPending}
          >
            Mark applied
          </Button>
        )}
      </div>
      <ErrorBox error={track.error} />

      {match ? <MatchDetails match={match} /> : <p className="text-sm text-ink-muted">Not scored yet.</p>}

      <div className="flex items-center gap-2 text-sm">
        <span>Is this match useful?</span>
        <Button
          variant="ghost"
          aria-label="Thumbs up"
          aria-pressed={sent === 1}
          className="aria-pressed:bg-line"
          disabled={feedback.isPending}
          onClick={() => feedback.mutate(1)}
        >
          👍
        </Button>
        <Button
          variant="ghost"
          aria-label="Thumbs down"
          aria-pressed={sent === -1}
          className="aria-pressed:bg-line"
          disabled={feedback.isPending}
          onClick={() => feedback.mutate(-1)}
        >
          👎
        </Button>
        {sent && <span role="status">Thanks, your feedback helps calibrate the matcher.</span>}
      </div>
      <ErrorBox error={feedback.error} />

      <details>
        <summary className="cursor-pointer font-semibold">Full posting text</summary>
        <p className="mt-2 whitespace-pre-line text-sm">{posting.description}</p>
      </details>
    </article>
  );
}
