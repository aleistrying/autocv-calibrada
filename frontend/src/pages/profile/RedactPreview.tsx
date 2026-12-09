/**
 * What the AI sees of a CV, shown as a short sequence: the CV text appears, its personal details (names, emails,
 * phones, links, addresses) are struck through and swapped for the [TAG] the model gets, and, for an upload, a line
 * says what is sent where, then the facts found rise in one by one.
 *
 * The data is the real redaction of THIS file: POST /v1/cv/redact-preview returns the redacted text, the counts and
 * `segments` (the original text in pieces, each removed piece with its kind; backend ai.redact.redaction_segments).
 * Without segments (a server that could not line them up, or an older one) only the redacted text is shown.
 *
 * Two uses, one sheet:
 * - `RedactPreviewLink`: "See what the AI sees" before uploading. Stores nothing, calls no model. The link only
 *   shows when the server has the endpoint (one cheap probe per session: GET on the same path, its capability
 *   flag; a 404 or 405 means an older server, and the link stays hidden).
 * - `UploadSheet`: opened by the upload itself (Profile). The progress line follows the real requests: "Cleaning
 *   personal details…" until the preview answers, "Reading your CV with Claude Haiku… 4 s" while the upload (which
 *   redacts again on the server and only then calls the model) is pending, then "12 facts found". It never runs
 *   ahead of the requests; it can trail them by the length of the animation (about 2.4 s).
 *
 * Motion: about 2.4 s in all, every step 200 ms with the motion tokens, items 50 ms apart; "Skip" jumps to the end;
 * with reduced motion everything shows at once. Screen readers hear the result once (one status line set at the
 * end), never each frame.
 */
import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Fragment, useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { api } from "../../api/client";
import type { RedactPreview } from "../../api/types";
import { sentLine, useAiInfo, withModel } from "../../components/AiMode";
import { Icon, type IconName } from "../../components/Icon";
import { Button, ErrorBox } from "../../components/ui";
import { countLabel } from "./redactLabels";

/** Steps of the sequence: text shown, details struck, [TAG]s in, "sent to" line, ready for the facts. */
type Phase = "wait" | "raw" | "struck" | "clean" | "sent" | "ready";
const ORDER: Phase[] = ["wait", "raw", "struck", "clean", "sent", "ready"];
// When each step starts, in ms after the redaction arrives. Each step's own motion is 200 ms (--dur-2), plus at most
// 9 x 50 ms of stagger, so it settles before the next one begins.
const AT: [Phase, number][] = [["raw", 0], ["struck", 600], ["clean", 1300], ["sent", 1950], ["ready", 2400]];
const STAGGER_CAP = 9; // items after the 10th share its delay, so a long list never waits more than 450 ms

const reducedMotion = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
const atLeast = (phase: Phase, step: Phase) => ORDER.indexOf(phase) >= ORDER.indexOf(step);
export const staggerStyle = (i: number) => ({ "--i": Math.min(i, STAGGER_CAP) }) as CSSProperties;

/**
 * Plays the steps once the redaction is in (`ready`). `last` is where it stops ("clean" for the preview, "ready" for
 * an upload). `failed`: no redaction to show (older server or an error), so it goes straight to the end.
 */
function useSequence(ready: boolean, failed: boolean, last: Phase) {
  const [phase, setPhase] = useState<Phase>("wait");
  useEffect(() => {
    if (failed || (ready && reducedMotion())) {
      setPhase(last);
      return;
    }
    if (!ready) {
      setPhase("wait");
      return;
    }
    const stop = ORDER.indexOf(last);
    const timers = AT.filter(([p]) => ORDER.indexOf(p) <= stop).map(([p, ms]) => window.setTimeout(() => setPhase(p), ms));
    return () => timers.forEach(window.clearTimeout);
  }, [ready, failed, last]);
  return { phase, skip: () => setPhase(last), playing: phase !== "wait" && phase !== last };
}

/** The CV text: personal details marked, then struck, then each one replaced by the [TAG] the AI gets. */
function CleanedText({ data, phase }: { data: RedactPreview; phase: Phase }) {
  const clean = atLeast(phase, "clean");
  let n = 0;
  const chip = (tag: string, key: number, i: number) => (
    <mark key={key} className="rd-chip rounded bg-ok-bg px-0.5 font-semibold text-ok" style={staggerStyle(i)} data-testid="redact-mark">
      [{tag.toUpperCase()}]
    </mark>
  );
  const body = data.segments
    ? data.segments.map((s, k) => {
        if (!s.tag) return <Fragment key={k}>{s.text}</Fragment>;
        const i = n++;
        return clean ? (
          chip(s.tag, k, i)
        ) : (
          <span key={k} className="rd-pii" style={staggerStyle(i)} data-testid="redact-pii" data-tag={s.tag}>
            {s.text}
          </span>
        );
      })
    : // No segments: the redacted text alone, its [TAG]s marked (nothing original to strike).
      data.text.split(/(\[[A-Z_]+\])/g).map((p, k) =>
        /^\[[A-Z_]+\]$/.test(p) ? chip(p.slice(1, -1), k, n++) : <Fragment key={k}>{p}</Fragment>,
      );
  return (
    <pre
      className="anim-rise min-h-0 flex-1 overflow-auto rounded-xl border border-line bg-bg p-3 font-sans text-sm leading-relaxed break-words whitespace-pre-wrap"
      data-testid="redact-text"
      data-phase={phase}
      tabIndex={0}
      aria-label="CV text as the AI gets it"
    >
      {body}
    </pre>
  );
}

/** "Removed: 1 name · 1 email": only the non-zero counts (the server sends every key). */
function RemovedCounts({ counts }: { counts: Record<string, number> }) {
  const shown = Object.entries(counts).filter(([, n]) => n > 0);
  return (
    <div className="anim-rise flex flex-wrap items-center gap-2" aria-label="Removed" data-testid="redact-counts">
      <span className="text-sm font-semibold">Removed:</span>
      {shown.length === 0 ? (
        <span className="text-sm text-ink-muted">nothing found</span>
      ) : (
        shown.map(([k, n], i) => (
          <span
            key={k}
            className="anim-stagger inline-flex items-center gap-1 rounded-full bg-ok-bg px-2.5 py-1 text-[0.8125rem] font-semibold text-ok"
            style={staggerStyle(i)}
            data-testid="redact-count"
          >
            <Icon name="eyeOff" size={14} />
            {countLabel(k, n)}
          </span>
        ))
      )}
    </div>
  );
}

/** Plain words for what was removed, for the one status announcement. */
function removedWords(counts: Record<string, number>): string {
  return (
    Object.entries(counts)
      .filter(([, n]) => n > 0)
      .map(([k, n]) => countLabel(k, n))
      .join(", ") || "nothing"
  );
}

/** The right-hand sheet both uses share: icon, title, one line under it, close button, then the body. */
function Sheet({
  open,
  onClose,
  title,
  subtitle,
  testId,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle: ReactNode;
  testId: string;
  children: ReactNode;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="anim-scrim fixed inset-0 z-30 bg-scrim" />
        <Dialog.Content
          aria-describedby={`${testId}-desc`}
          data-testid={testId}
          // Focus the sheet itself, not its Close button: a screen reader reads the title and the AI line first, and
          // no focus ring lands on "Close" before anyone pressed a key. Tab still reaches every control.
          onOpenAutoFocus={(e) => {
            e.preventDefault();
            (e.currentTarget as HTMLElement | null)?.focus();
          }}
          className="anim-panel fixed right-0 top-0 z-30 flex h-full w-full max-w-lg flex-col border-l border-line bg-card shadow-xl outline-none"
        >
          <div className="flex items-center gap-3 border-b border-line px-5 py-3">
            <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-ok-bg text-ok">
              <Icon name="shield" size={20} />
            </span>
            <div className="min-w-0 flex-1">
              <Dialog.Title className="text-lg leading-tight font-bold">{title}</Dialog.Title>
              <p id={`${testId}-desc`} className="text-sm text-ink-muted" data-testid="ai-mode">
                {subtitle}
              </p>
            </div>
            <Dialog.Close asChild>
              <Button variant="ghost" size="icon" aria-label="Close">
                <Icon name="x" size={20} />
              </Button>
            </Dialog.Close>
          </div>
          <div className="flex min-h-0 flex-1 flex-col gap-3 px-5 py-4">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/**
 * One progress line: icon + what is happening now, then its actions: Skip while the animation plays, Done after.
 * With facts still waiting, the next step is to confirm them: `primary` ("Confirm all N") is the main button and
 * Done becomes a quiet "Later" that closes the sheet (the facts stay in the Profile's "To confirm" list).
 */
function StageLine({
  icon,
  spin,
  text,
  onSkip,
  onDone,
  later = false,
  primary,
}: {
  icon: IconName;
  spin?: boolean;
  text: string;
  onSkip?: () => void;
  onDone?: () => void;
  later?: boolean;
  primary?: ReactNode;
}) {
  return (
    // With two buttons the row wraps on a phone: the line keeps one line of its own, the buttons go under it.
    <div className="flex min-h-9 flex-wrap items-center gap-2">
      <p
        className={`flex items-center gap-2 text-[0.9375rem] font-semibold ${primary ? "flex-auto whitespace-nowrap" : "min-w-0 flex-1"}`}
        data-testid="cv-stage"
        aria-hidden
      >
        <Icon name={icon} size={18} className={spin ? "shrink-0 animate-spin text-ink-muted" : "shrink-0 text-ok"} />
        <span className="min-w-0">{text}</span>
      </p>
      {onSkip && (
        <Button variant="ghost" size="sm" onClick={onSkip} data-testid="cv-skip">
          Skip
        </Button>
      )}
      {onDone && (
        // One group, so on a phone both buttons move under the line together.
        <div className="ml-auto flex items-center gap-2">
          <Button variant={later ? "ghost" : "primary"} onClick={onDone} data-testid="cv-done">
            {later ? "Later" : "Done"}
          </Button>
          {primary}
        </div>
      )}
    </div>
  );
}

/**
 * Link that opens the redaction preview sheet for `file` (POST /v1/cv/redact-preview). Availability is probed once
 * per page load (`api.hasRedactPreview`), since an older server may not have the endpoint.
 */
export function RedactPreviewLink({
  file,
  onChoose,
  onUpload,
}: {
  file: File | null;
  onChoose: (f: File) => void;
  /** Set while the previewed file is not uploaded yet: the sheet then offers "Upload this CV" as its next step. */
  onUpload?: () => void;
}) {
  const available = useQuery({
    queryKey: ["redact-preview-available"],
    queryFn: api.hasRedactPreview,
    staleTime: Infinity,
    retry: false,
  });
  const preview = useMutation({ mutationFn: api.redactPreview });
  const pickRef = useRef<HTMLInputElement>(null);
  const { phase, skip, playing } = useSequence(preview.isSuccess, preview.isError, "clean");
  const open = preview.isPending || preview.isSuccess || preview.isError;

  if (!available.data) return null;

  const run = (f: File) => preview.mutate(f);
  const done = preview.data && atLeast(phase, "clean");

  return (
    <>
      <button
        type="button"
        className="inline-flex min-h-6 items-center gap-1.5 text-sm font-semibold text-ink underline decoration-line-strong underline-offset-4 hover:decoration-ink"
        onClick={() => (file ? run(file) : pickRef.current?.click())}
        data-testid="redact-preview-open"
      >
        <Icon name="eye" size={16} />
        See what the AI sees
      </button>
      <input
        ref={pickRef}
        type="file"
        hidden
        aria-label="Choose a file to preview" // not "CV file ...": getByLabel("CV file") must stay the upload input
        accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) {
            onChoose(f);
            run(f);
          }
        }}
      />
      <Sheet open={open} onClose={() => preview.reset()} title="What the AI sees" subtitle="Not saved. No AI was called." testId="redact-preview">
        {!done && !preview.isError && (
          <StageLine icon="loader" spin text="Cleaning personal details…" onSkip={preview.data && playing ? skip : undefined} />
        )}
        <ErrorBox error={preview.error} onRetry={preview.variables ? () => run(preview.variables) : undefined} />
        {preview.data && (
          <>
            {done && <RemovedCounts counts={preview.data.counts} />}
            {/* The next step sits above the text, so it never hides under (or behind) a long CV. */}
            {onUpload && (
              <Button
                variant="primary"
                size="lg"
                className="self-start"
                onClick={() => {
                  preview.reset();
                  onUpload();
                }}
                data-testid="redact-upload"
              >
                <Icon name="upload" size={18} />
                Upload this CV
              </Button>
            )}
            <CleanedText data={preview.data} phase={phase} />
            <p role="status" className="sr-only">
              {done ? `Removed before AI: ${removedWords(preview.data.counts)}.` : ""}
            </p>
          </>
        )}
      </Sheet>
    </>
  );
}

/**
 * The upload, step by step. `preview` and `upload` are the two real requests Profile starts together for one file;
 * `facts` is the review list (Profile's own fact rows for the facts this upload added), shown once the sequence
 * reaches them; each row carries `staggerStyle(i)` and the `anim-stagger` class.
 */
export function UploadSheet({
  open,
  onClose,
  preview,
  upload,
  seconds,
  found,
  waiting,
  confirmAll,
  facts,
}: {
  open: boolean;
  onClose: () => void;
  preview: { data?: RedactPreview; isError: boolean };
  upload: { isSuccess: boolean; error: unknown; retry?: () => void };
  /** Seconds the upload has been running (real time, for the progress line). */
  seconds: number;
  /** How many new facts the upload found. */
  found: number;
  /** How many of those still wait for a Confirm (a confirm drops one). */
  waiting: number;
  /** The "Confirm all N" button, shown as the sheet's main action while more than one fact waits. */
  confirmAll?: ReactNode;
  facts: ReactNode;
}) {
  const ai = useAiInfo();
  const { phase, skip, playing } = useSequence(Boolean(preview.data), preview.isError, "ready");
  const cleaned = Boolean(preview.data) && atLeast(phase, "clean");
  const showFacts = upload.isSuccess && atLeast(phase, "ready");
  const failed = Boolean(upload.error);

  const stage = failed
    ? null
    : showFacts
      ? { icon: "circleCheck" as const, text: found === 1 ? "1 fact found" : found ? `${found} facts found` : "No new facts found" }
      : !cleaned && !preview.isError
        ? { icon: "loader" as const, spin: true, text: "Cleaning personal details…" }
        : { icon: "loader" as const, spin: true, text: `Reading your CV${withModel(ai)}…${seconds >= 1 ? ` ${seconds} s` : ""}` };

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={showFacts && found > 0 ? "Check your facts" : "Reading your CV"}
      subtitle={`AI: ${ai?.label ?? "…"} · your CV is cleaned first`}
      testId="cv-sequence"
    >
      {stage && (
        <StageLine
          {...stage}
          onSkip={playing ? skip : undefined}
          onDone={showFacts ? onClose : undefined}
          later={waiting > 0}
          primary={confirmAll}
        />
      )}
      <ErrorBox error={upload.error} onRetry={upload.retry} />
      {preview.data && cleaned && <RemovedCounts counts={preview.data.counts} />}
      {atLeast(phase, "sent") && (
        <p className="anim-rise flex items-center gap-2 text-base" data-testid="cv-sent">
          <Icon name={ai?.sends_out ? "send" : "lock"} size={16} className="shrink-0 text-ok" />
          {sentLine(ai)}
        </p>
      )}
      {preview.data && !showFacts && <CleanedText data={preview.data} phase={phase} />}
      {showFacts && (
        <div className="-mx-1 flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto px-1" data-testid="cv-facts">
          {facts}
        </div>
      )}
      {/* The one announcement: the result, set once at the end (the stage line above is hidden from screen readers). */}
      <p role="status" className="sr-only">
        {showFacts
          ? [stage?.text, preview.data && `Removed before AI: ${removedWords(preview.data.counts)}`, sentLine(ai)].filter(Boolean).join(". ") + "."
          : ""}
      </p>
      {failed && (
        <Button className="self-start" onClick={onClose} data-testid="cv-done">
          Close
        </Button>
      )}
    </Sheet>
  );
}
