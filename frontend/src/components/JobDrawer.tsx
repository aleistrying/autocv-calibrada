/**
 * Job detail drawer (Radix Dialog). Any component can open it with `useJobDrawer().open(postingId)`
 * — the Radar cards and the assistant's sources both do. `open(id, { focus: gateName })` opens it on
 * that requirement's question (an unknown chip on a card does this). Shows the posting, the questions
 * we need the user to answer, match details, Save / Mark applied, and thumbs up/down feedback. In dev mode
 * (only then does the API send them) the scoring internals and the raw posting text, marked "Dev".
 */
import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useRef, useState, type ReactNode } from "react";
import { api } from "../api/client";
import type { AppStatus } from "../api/types";
import { formatDate, formatSalary, placeLine } from "../format";
import { Icon } from "./Icon";
import { MatchDetails } from "./MatchDetails";
import { UnknownQuestions } from "./UnknownQuestions";
import { FitIfUnblocked, MatchBadges } from "./StatusBadges";
import { useToast } from "./toast";
import { DevPanel } from "./DevMode";
import { Button, ErrorBox, Loading, Pill } from "./ui";

interface OpenOptions {
  /** Name of an UNKNOWN gate whose question should be brought into view. */
  focus?: string;
}

const DrawerContext = createContext<{ open: (id: number, opts?: OpenOptions) => void } | null>(null);

/** Returns `{ open(postingId, { focus? }) }` to open the job drawer; throws outside <JobDrawerProvider>. */
export function useJobDrawer() {
  const ctx = useContext(DrawerContext);
  if (!ctx) throw new Error("useJobDrawer must be used inside <JobDrawerProvider>");
  return ctx;
}

export function JobDrawerProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<{ id: number; focus?: string } | null>(null);
  // The drawer has no Dialog.Trigger (cards, chips and assistant sources open it), so Radix has nowhere to put
  // the focus back on close and drops it on <body>. Keep what opened it and return there, so a keyboard user
  // stays on the same card in the list.
  const opener = useRef<HTMLElement | null>(null);
  const open = (id: number, opts?: OpenOptions) => {
    if (state === null) opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setState({ id, focus: opts?.focus });
  };
  return (
    <DrawerContext.Provider value={{ open }}>
      {children}
      <Dialog.Root open={state !== null} onOpenChange={(o) => !o && setState(null)}>
        <Dialog.Portal>
          <Dialog.Overlay className="anim-scrim fixed inset-0 z-40 bg-scrim" />
          <Dialog.Content
            className="anim-panel fixed right-0 top-0 z-50 h-full w-full max-w-xl overflow-y-auto border-l border-line bg-bg shadow-xl"
            aria-describedby={undefined}
            onCloseAutoFocus={(e) => {
              const el = opener.current;
              if (el?.isConnected) {
                e.preventDefault();
                el.focus();
              }
            }}
            data-testid="job-drawer"
          >
            {state !== null && <JobDetailBody key={state.id} id={state.id} focus={state.focus} />}
            <Dialog.Close asChild>
              <Button variant="ghost" size="icon" className="absolute right-3 top-3" aria-label="Close job details">
                <Icon name="x" size={20} />
              </Button>
            </Dialog.Close>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </DrawerContext.Provider>
  );
}

function JobDetailBody({ id, focus }: { id: number; focus?: string }) {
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
      // A closed application (withdrawn / rejected) moving back to saved is "Track again".
      const reopened = status === "saved" && !!job.data?.application;
      refresh();
      toast(reopened ? "Back in Saved" : status === "saved" ? "Saved to Applications" : "Marked as applied");
    },
  });
  const feedback = useMutation({ mutationFn: (value: 1 | -1) => api.feedback("match", id, value) });
  const sent = feedback.isSuccess ? feedback.variables : null;

  if (job.isPending)
    return (
      <div className="p-6 pt-14">
        <Dialog.Title className="sr-only">Job details</Dialog.Title>
        <Loading />
      </div>
    );
  if (job.error)
    return (
      <div className="p-6 pt-14">
        <Dialog.Title className="text-xl font-semibold">Job details</Dialog.Title>
        <ErrorBox error={job.error} onRetry={() => void job.refetch()} />
      </div>
    );
  const { posting, match, application } = job.data;
  const salary = formatSalary(posting);

  return (
    <article className="flex flex-col gap-5 p-5 sm:p-6">
      <header className="flex flex-col gap-2 pr-10">
        {match && (
          <div className="flex flex-wrap items-center gap-2">
            {/* Blocked shows alone (MatchBadges); the fit it would have is muted text under the title. */}
            <MatchBadges match={match} showEligible />
            {posting.scope === "private" && (
              <Pill tone="neutral" icon="lock">
                Private
              </Pill>
            )}
          </div>
        )}
        <Dialog.Title className="text-[1.5rem] font-bold leading-tight tracking-tight">{posting.title}</Dialog.Title>
        {match && <FitIfUnblocked match={match} />}
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-muted">
          <span className="font-medium text-ink">{posting.company}</span>
          <span className="inline-flex items-center gap-1">
            <Icon name="mapPin" size={14} />
            {placeLine(posting)}
          </span>
          <span className="inline-flex items-center gap-1">
            <Icon name="money" size={14} />
            {salary ?? "Pay not stated"}
          </span>
          <span className="inline-flex items-center gap-1">
            <Icon name="clock" size={14} />
            Posted {formatDate(posting.published_at)}
          </span>
          {posting.deadline && (
            <span className="inline-flex items-center gap-1 font-medium text-ink">
              <Icon name="calendar" size={14} />
              Apply by {formatDate(posting.deadline)}
            </span>
          )}
        </p>
      </header>

      <div className="flex flex-wrap items-center gap-2">
        {application ? (
          <p className="inline-flex min-h-10 items-center gap-2 text-sm" data-testid="tracked-status">
            <Icon name="bookmark" size={16} className="text-ok" />
            Tracked as <strong className="capitalize">{application.status}</strong>
          </p>
        ) : (
          <Button variant="primary" onClick={() => track.mutate("saved")} disabled={track.isPending} data-testid="save-job">
            <Icon name="bookmark" size={16} />
            Save
          </Button>
        )}
        {/* The server allows saved -> applied only (TRANSITIONS in services/applications.py); offering it on
            any other status answered 409. A closed application (withdrawn / rejected) can go back to saved. */}
        {(!application || application.status === "saved") && (
          <Button
            variant={application ? "primary" : "secondary"}
            onClick={() => track.mutate("applied")}
            disabled={track.isPending}
            data-testid="mark-applied"
          >
            <Icon name="check" size={16} />
            Mark applied
          </Button>
        )}
        {(application?.status === "withdrawn" || application?.status === "rejected") && (
          <Button
            variant="secondary"
            onClick={() => track.mutate("saved")}
            disabled={track.isPending}
            data-testid="track-again"
          >
            <Icon name="bookmark" size={16} />
            Track again
          </Button>
        )}
        {posting.url && (
          <a
            className="ml-auto inline-flex min-h-10 items-center gap-1 rounded-lg px-2 text-sm font-medium underline underline-offset-4 hover:bg-sunken"
            href={posting.url}
            target="_blank"
            rel="noreferrer"
          >
            Original posting
            <Icon name="external" size={14} />
          </a>
        )}
      </div>
      <ErrorBox error={track.error} />

      {match && <UnknownQuestions match={match} postingId={id} postingUrl={posting.url} focus={focus} />}

      {match ? <MatchDetails match={match} /> : <p className="text-sm text-ink-muted">Not scored yet.</p>}

      <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4 text-sm">
        <span className="font-semibold">Useful match?</span>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Thumbs up"
          aria-pressed={sent === 1}
          className="aria-pressed:bg-ok-bg aria-pressed:text-ok"
          disabled={feedback.isPending}
          onClick={() => feedback.mutate(1)}
          data-testid="feedback-up"
        >
          <Icon name="thumbUp" size={18} />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Thumbs down"
          aria-pressed={sent === -1}
          className="aria-pressed:bg-bad-bg aria-pressed:text-bad"
          disabled={feedback.isPending}
          onClick={() => feedback.mutate(-1)}
          data-testid="feedback-down"
        >
          <Icon name="thumbDown" size={18} />
        </Button>
        {sent && (
          <span role="status" className="text-ink-muted">
            Thanks, noted.
          </span>
        )}
      </div>
      <ErrorBox error={feedback.error} />

      {/* Raw posting text is developer data: the API sends it only in dev mode. Users get "Original posting". */}
      {posting.description && (
        <DevPanel title="Full posting" testId="dev-posting">
          <p className="whitespace-pre-line">{posting.description}</p>
        </DevPanel>
      )}
    </article>
  );
}
