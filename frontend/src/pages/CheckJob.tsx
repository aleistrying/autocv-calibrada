/**
 * Check a job: ONE smart input. Paste text or Markdown, paste a link, or drop/choose a file (PDF, DOCX,
 * TXT, MD, HTML), and get a private score. There are no title or company fields any more: the backend
 * intake (backend/app/services/intake.py, POST /v1/analyze/source) reads them from the posting, and the
 * user can fix them under the result (PATCH /v1/analyze/{id}). The posting is stored with scope=private
 * for this user only; it never enters the shared catalog or other users' feeds.
 *
 * Flow: idle -> (text/link: "Score this job" | file: starts at once) -> progress (Reading, Extracting,
 * Scoring) -> result card in view, or a plain error with the one action that fixes it.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState, type DragEvent, type FormEvent, type ReactNode } from "react";
import { api, ApiError } from "../api/client";
import type { AnalyzeSourceIn, AnalyzeSourceOut } from "../api/types";
import { Icon, type IconName } from "../components/Icon";
import { JobCard } from "../components/JobCard";
import { Button, Card, PageTitle, inputClass } from "../components/ui";

const MIN_CHARS = 50;
const MAX_CHARS = 20_000;
const MAX_FILE_BYTES = 10 * 1024 * 1024; // same limit as the backend (MAX_UPLOAD_BYTES)
const TYPES_LABEL = "PDF · DOCX · TXT · MD · HTML";
const ACCEPT = ".pdf,.docx,.txt,.md,.markdown,.html,.htm,application/pdf,text/plain,text/markdown,text/html";
const URL_ONLY = /^(https?:\/\/|www\.)\S+$/i; // same rule as intake.looks_like_url on the server

// Local icons (Icon.tsx is being edited by another branch right now; move these there afterwards).
// Same 24 px grid, 2 px round stroke and currentColor as the shared set.
const localIcons = {
  link: <path d="M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1" />,
  paperclip: <path d="M21 11.5l-8.5 8.5a5.5 5.5 0 0 1-7.8-7.8l8.5-8.5a3.7 3.7 0 0 1 5.2 5.2l-8.5 8.5a1.8 1.8 0 0 1-2.6-2.6L15 7" />,
};
function LocalIcon({ name, size = 18, className = "" }: { name: keyof typeof localIcons; size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={`shrink-0 ${className}`}>
      {localIcons[name]}
    </svg>
  );
}

type Stage = 0 | 1 | 2; // Reading, Extracting, Scoring
const STAGES = ["Reading", "Extracting", "Scoring"] as const;

const KIND_LABEL: Record<AnalyzeSourceOut["source_kind"], string> = {
  text: "pasted text", markdown: "pasted Markdown", url: "link", pdf: "PDF", docx: "DOCX", txt: "text file",
  md: "Markdown file", html: "HTML file",
};

/** Identity of an input, to tell "the same thing again" from a changed one. */
function inputKey(input: AnalyzeSourceIn): string {
  if ("file" in input) return `f:${input.file.name}:${input.file.size}:${input.file.lastModified}`;
  return "url" in input ? `t:${input.url}` : `t:${input.text}`;
}

function formatBytes(n: number): string {
  return n < 1024 ? `${n} B` : n < 1024 * 1024 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** Client-side check so an obviously wrong file fails in 0.1 s instead of after an upload. The server
 * checks again (extension + magic bytes), so this is only for speed, never for safety. */
function fileProblem(file: File): string | null {
  if (file.size === 0) return "That file is empty.";
  if (file.size > MAX_FILE_BYTES) return "That file is over 10 MiB. Paste the text instead.";
  if (file.type.startsWith("image/")) return `Images can't be read yet. Use ${TYPES_LABEL.replaceAll(" ·", ",")}, or paste the text.`;
  return null;
}

export function CheckJob() {
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [stage, setStage] = useState<Stage>(0);
  const [localError, setLocalError] = useState<string | null>(null);
  const [result, setResult] = useState<AnalyzeSourceOut | null>(null);
  // What was sent last. The same input can't be sent twice in a row (it would only repeat the same result
  // or the same error); "Try again" on a network error is the exception, and it has its own button.
  const [sentKey, setSentKey] = useState<string | null>(null);
  const textRef = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const resultRef = useRef<HTMLElement>(null);
  // Bumped to move focus to the text box after a reset; an effect runs after the box is back on screen.
  const [focusTick, setFocusTick] = useState(0);
  useEffect(() => {
    if (focusTick) textRef.current?.focus();
  }, [focusTick]);

  const trimmed = text.trim();
  const isUrl = URL_ONLY.test(trimmed);
  const missing = isUrl ? 0 : Math.max(0, MIN_CHARS - trimmed.length);

  const analyze = useMutation({
    mutationFn: (input: AnalyzeSourceIn) => api.analyzeSource(input),
    onSuccess: (data) => {
      setResult(data);
      // The private job now shows in the feed and the drawer: refresh what may be cached.
      qc.invalidateQueries({ queryKey: ["feed"] });
    },
  });

  // Progress: the API is one request, so the three stages advance on a short timer and the last one
  // ("Scoring") holds until the answer arrives. A link or a file spends longer "Reading" than pasted text.
  useEffect(() => {
    if (!analyze.isPending) return;
    const slowRead = analyze.variables && !("text" in analyze.variables);
    setStage(0);
    const t1 = setTimeout(() => setStage(1), slowRead ? 900 : 350);
    const t2 = setTimeout(() => setStage(2), slowRead ? 1800 : 1100);
    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
    };
  }, [analyze.isPending, analyze.variables]);

  // On a phone the result lands below the fold, so a first-time user saw nothing happen: bring it into view.
  useEffect(() => {
    if (!result) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    resultRef.current?.scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" });
  }, [result]);

  const start = useCallback(
    (input: AnalyzeSourceIn) => {
      setSentKey(inputKey(input));
      setLocalError(null);
      setResult(null);
      analyze.mutate(input);
    },
    [analyze],
  );

  // A file starts at once: choosing or dropping one is already the decision, a second click adds nothing.
  const takeFile = useCallback(
    (f: File | undefined | null) => {
      if (!f) return;
      setFile(f);
      setText("");
      const problem = fileProblem(f);
      if (problem) {
        analyze.reset();
        setResult(null);
        setSentKey(inputKey({ file: f }));
        setLocalError(problem);
        return;
      }
      start({ file: f });
    },
    [analyze, start],
  );

  // The whole page is a drop target while this screen is open, so a file dropped a little outside the box
  // is checked instead of being opened by the browser (which would leave the app).
  useEffect(() => {
    let depth = 0;
    const hasFiles = (e: globalThis.DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes("Files");
    const enter = (e: globalThis.DragEvent) => {
      if (!hasFiles(e)) return;
      depth += 1;
      setDragging(true);
    };
    const leave = (e: globalThis.DragEvent) => {
      if (!hasFiles(e)) return;
      depth = Math.max(0, depth - 1);
      if (depth === 0) setDragging(false);
    };
    const over = (e: globalThis.DragEvent) => {
      if (hasFiles(e)) e.preventDefault();
    };
    const drop = (e: globalThis.DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth = 0;
      setDragging(false);
      takeFile(e.dataTransfer?.files?.[0]);
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
    };
  }, [takeFile]);

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (analyze.isPending) return;
    if (file) return start({ file });
    if (!trimmed || missing > 0) return;
    if (isUrl) {
      start({ url: trimmed.toLowerCase().startsWith("www.") ? `https://${trimmed}` : trimmed });
      setSentKey(`t:${text}`); // compare with what is in the box, not with the normalised link
    } else start({ text });
  };

  const clearAll = (focus = true) => {
    setFile(null);
    setText("");
    setLocalError(null);
    setResult(null);
    setSentKey(null);
    analyze.reset();
    if (fileRef.current) fileRef.current.value = "";
    if (focus) setFocusTick((n) => n + 1);
  };

  const error = localError ?? (analyze.error ? (analyze.error as Error).message : null);
  const errorCode = analyze.error instanceof ApiError ? analyze.error.code : localError ? "local_file" : null;
  const traceId = analyze.error instanceof ApiError ? analyze.error.traceId : undefined;
  const busy = analyze.isPending;
  const currentKey = file ? inputKey({ file }) : `t:${text}`;
  const canSubmit = !busy && currentKey !== sentKey && (file !== null || (trimmed.length > 0 && missing === 0));

  return (
    <>
      <PageTitle title="Check a job" subtitle="Paste text or a link, or drop a file. Private to you." />
      <Card className="p-3 sm:p-4">
        <form onSubmit={submit} className="flex flex-col gap-3">
          <DropZone dragging={dragging} file={file} busy={busy} onRemove={() => clearAll()}
            onDrop={(e: DragEvent) => {
              // Handled by the window listener above; stop here so the textarea doesn't insert the path.
              e.preventDefault();
            }}>
            <textarea
              ref={textRef}
              id="intake-input"
              aria-label="Job posting or link"
              data-testid="intake-input"
              className="block min-h-44 w-full resize-y rounded-t-[10px] bg-transparent px-3 py-3 text-base text-ink placeholder:text-ink-muted focus-visible:outline-none! sm:min-h-52"
              value={text}
              maxLength={MAX_CHARS}
              disabled={busy}
              placeholder="Paste a job posting or its link"
              onChange={(e) => {
                setText(e.target.value);
                setLocalError(null);
                if (analyze.isError) analyze.reset();
              }}
              onPaste={(e) => {
                // A file copied in the file manager pastes as a file, not as text.
                const pasted = e.clipboardData.files?.[0];
                if (pasted) {
                  e.preventDefault();
                  takeFile(pasted);
                }
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit();
              }}
            />
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-line px-2 py-1.5">
              <Button type="button" variant="ghost" size="sm" onClick={() => fileRef.current?.click()} disabled={busy}
                data-testid="intake-file-button">
                <LocalIcon name="paperclip" size={16} />
                Add file
              </Button>
              <span className="text-xs text-ink-muted">{TYPES_LABEL}</span>
              <span className="ml-auto text-xs text-ink-muted" data-testid="intake-count">
                {text.length > 0 && !isUrl ? `${text.length.toLocaleString("en-CA")} / ${MAX_CHARS.toLocaleString("en-CA")}` : ""}
              </span>
            </div>
          </DropZone>

          {/* Outside the drop zone on purpose: the zone swaps its content for the file chip, and the input
              must survive that so "Choose another file" can still open the chooser. */}
          <input
            ref={fileRef}
            type="file"
            accept={ACCEPT}
            hidden // opened by "Add file" and by drops; display:none inputs still open the chooser on click()
            aria-label="Choose a file"
            data-testid="intake-file-input"
            onChange={(e) => {
              takeFile(e.target.files?.[0]);
              e.target.value = ""; // so picking the same file again still fires a change
            }}
          />
          <div className="flex flex-wrap items-center gap-3">
            {/* Unavailable (nothing to send yet) looks clearly off: grey, flat, dashed outline, instead of the
                default faded marigold that testers read as "lighter" rather than "not yet". While it is working
                it keeps its colour, because then it is busy, not unavailable. */}
            <Button variant="primary" size="lg" type="submit" disabled={!canSubmit} data-testid="intake-submit"
              className={busy ? "" : "disabled:border disabled:border-dashed disabled:border-line-strong disabled:bg-sunken disabled:text-ink-muted disabled:opacity-100 disabled:shadow-none"}>
              <Icon name="search" size={18} />
              {busy ? "Checking…" : "Score this job"}
            </Button>
            <ModeHint isUrl={isUrl} url={trimmed} file={file} chars={trimmed.length} missing={missing} />
          </div>
        </form>

        {busy && <Progress stage={stage} />}
        {error && !busy && (
          <IntakeError message={error} code={errorCode} traceId={traceId}
            onPaste={() => clearAll()} onChooseFile={() => fileRef.current?.click()}
            onRetry={() => analyze.variables && start(analyze.variables)} />
        )}
      </Card>

      {result && (
        <section ref={resultRef} className="mt-4 scroll-mt-20" aria-labelledby="result-heading" data-testid="intake-result">
          <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
            <h2 id="result-heading" className="text-lg font-semibold">
              Result
            </h2>
            <Button variant="ghost" size="sm" onClick={() => clearAll()} data-testid="intake-again">
              <Icon name="plus" size={16} />
              Check another
            </Button>
          </div>
          <p className="mb-2 flex items-center gap-2 text-sm text-ink-muted">
            <Icon name="lock" size={16} />
            <span>
              <span className="font-semibold text-ink">Private, source not verified.</span> Read from{" "}
              {KIND_LABEL[result.source_kind]}.
              {result.truncated && " Long posting: we read the first 20,000 characters."}
            </span>
          </p>
          <ul>
            <LiveCard result={result} />
          </ul>
          <EditLabels
            result={result}
            onSaved={(next) => {
              setResult(next);
              qc.invalidateQueries({ queryKey: ["job", next.posting.id] });
              qc.invalidateQueries({ queryKey: ["feed"] });
            }}
          />
        </section>
      )}
    </>
  );
}

/** The input box. While a file is being dragged anywhere on the page it lights up and says "Drop to check";
 * once a file is chosen it shows that file instead of the text box. */
function DropZone({ dragging, file, busy, onRemove, onDrop, children }: {
  dragging: boolean; file: File | null; busy: boolean; onRemove: () => void; onDrop: (e: DragEvent) => void;
  children: ReactNode;
}) {
  return (
    // Keyboard focus in the text box draws the app's usual 3 px marigold ring around the whole box (the
    // textarea's own ring is turned off), so the focus outlines what you are typing into.
    <div
      data-testid="intake-dropzone"
      data-dragging={dragging || undefined}
      onDrop={onDrop}
      className={`relative rounded-xl border-2 border-dashed transition-[background-color,border-color] duration-[var(--dur-1)] focus-within:border-acc has-[textarea:focus-visible]:outline-3 has-[textarea:focus-visible]:outline-offset-2 has-[textarea:focus-visible]:outline-focus ${
        dragging ? "border-solid border-acc bg-sunken" : "border-line-strong bg-card"
      }`}
    >
      {file ? (
        <div className="flex min-h-44 flex-col items-center justify-center gap-3 px-4 py-6 text-center sm:min-h-52" data-testid="intake-file-chip">
          <span className="grid h-12 w-12 place-items-center rounded-full bg-sunken text-ink">
            <Icon name="fileText" size={24} />
          </span>
          <div className="min-w-0 max-w-full">
            <p className="truncate text-base font-semibold">{file.name}</p>
            <p className="text-sm text-ink-muted">{formatBytes(file.size)}</p>
          </div>
          <Button type="button" variant="secondary" size="sm" onClick={onRemove} disabled={busy} data-testid="intake-file-remove">
            <Icon name="x" size={16} />
            Remove
          </Button>
        </div>
      ) : (
        children
      )}
      {dragging && (
        // Covers the box while dragging so the target is obvious; pointer-events-none keeps the drop on the box.
        <div className="pointer-events-none absolute inset-0 grid place-items-center rounded-[10px] bg-sunken/95" data-testid="intake-drop-overlay">
          <span className="flex items-center gap-2 text-lg font-semibold">
            <Icon name="upload" size={22} />
            Drop to check
          </span>
        </div>
      )}
    </div>
  );
}

/** One short line next to the button saying how the input will be read: link, text, or file. */
function ModeHint({ isUrl, url, file, chars, missing }: { isUrl: boolean; url: string; file: File | null; chars: number; missing: number }) {
  let host = "";
  if (isUrl) {
    try {
      host = new URL(url.toLowerCase().startsWith("www.") ? `https://${url}` : url).hostname;
    } catch {
      host = "";
    }
  }
  if (file) return null;
  if (isUrl)
    return (
      <span className="inline-flex min-w-0 items-center gap-1.5 rounded-full bg-sunken px-3 py-1 text-sm font-medium" data-testid="intake-url-mode">
        <LocalIcon name="link" size={16} />
        <span className="truncate">Link{host ? ` · ${host}` : ""}</span>
      </span>
    );
  if (chars === 0) return null;
  if (missing > 0)
    return (
      <span className="text-sm text-ink-muted" data-testid="intake-hint">
        {missing} more characters needed
      </span>
    );
  return (
    <span className="inline-flex items-center gap-1.5 text-sm text-ink-muted" data-testid="intake-text-mode">
      <Icon name="fileText" size={16} />
      Text
    </span>
  );
}

/** Reading -> Extracting -> Scoring, with a tick on each finished step (never colour alone). */
function Progress({ stage }: { stage: Stage }) {
  return (
    <ol role="status" aria-live="polite" aria-label="Progress" className="mt-3 flex flex-wrap items-center gap-1 text-sm sm:gap-2" data-testid="intake-progress">
      {STAGES.map((label, i) => {
        const state = i < stage ? "done" : i === stage ? "now" : "next";
        return (
          <li key={label} className="flex items-center gap-2" data-state={state}>
            {/* Connectors only where the three steps fit on one line; on a phone a lone connector would wrap. */}
            {i > 0 && <span className={`hidden h-px w-8 sm:block ${i <= stage ? "bg-ink" : "bg-line-strong"}`} aria-hidden="true" />}
            <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 sm:px-3 ${
              state === "now" ? "bg-sunken font-semibold text-ink" : state === "done" ? "text-ok font-medium" : "text-ink-muted"
            }`}>
              {state === "done" ? <Icon name="check" size={16} /> : state === "now"
                ? <Icon name="loader" size={16} className="animate-spin motion-reduce:animate-none" />
                : <Icon name="circle" size={16} />}
              {label}
              {state === "now" && <span className="sr-only"> (in progress)</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

/** A plain error with the one action that fixes it: paste the text, pick another file, or try again. */
function IntakeError({ message, code, traceId, onPaste, onChooseFile, onRetry }: {
  message: string; code: string | null; traceId?: string; onPaste: () => void; onChooseFile: () => void; onRetry: () => void;
}) {
  const linkProblem = code !== null && ["url_not_supported", "url_unreadable", "url_not_allowed", "bad_url", "page_too_large"].includes(code);
  const fileProblem = code !== null && ["local_file", "empty_file", "file_too_large", "image_not_supported",
    "unsupported_type", "unreadable_file", "no_text", "too_many_pages"].includes(code);
  const transient = code === "network" || code === "http_error" || code === "internal_error";
  let action: { label: string; icon: IconName | "link"; run: () => void } | null = null;
  if (linkProblem) action = { label: "Paste text instead", icon: "fileText", run: onPaste };
  else if (fileProblem) action = { label: "Choose another file", icon: "upload", run: onChooseFile };
  else if (transient) action = { label: "Try again", icon: "refresh", run: onRetry };
  return (
    // Message on its own line first (on a phone the button goes underneath instead of squeezing the words).
    <div role="alert" className="mt-3 flex flex-col gap-2 rounded-lg bg-bad-bg p-3 text-bad sm:flex-row sm:items-center sm:gap-3" data-testid="intake-error">
      <p className="flex min-w-0 flex-1 items-start gap-2 text-[0.9375rem] font-medium">
        <Icon name="alert" size={18} className="mt-0.5" />
        <span className="min-w-0">
          {message}
          {traceId && <span className="ml-2 text-xs font-normal">(trace {traceId})</span>}
        </span>
      </p>
      {action && (
        <Button size="sm" onClick={action.run} data-testid="intake-error-action" className="self-start sm:self-auto">
          {action.icon === "link" ? <LocalIcon name="link" size={16} /> : <Icon name={action.icon} size={16} />}
          {action.label}
        </Button>
      )}
    </div>
  );
}

/** "Wrong title or company?" under the result: an inline fix that rescores the job (PATCH /v1/analyze/{id}). */
function EditLabels({ result, onSaved }: { result: AnalyzeSourceOut; onSaved: (next: AnalyzeSourceOut) => void }) {
  const [open, setOpen] = useState(false);
  const formRef = useRef<HTMLFormElement>(null);
  // The form opens under the card, often below the fold on a laptop: bring it into view.
  useEffect(() => {
    if (open) formRef.current?.scrollIntoView({ block: "nearest", behavior: "auto" });
  }, [open]);
  const [title, setTitle] = useState(result.posting.title);
  const [company, setCompany] = useState(result.posting.company);
  const save = useMutation({
    mutationFn: () => api.relabelCheckedJob(result.posting.id, { title: title.trim(), company: company.trim() }),
    onSuccess: (data) => {
      onSaved({ ...result, posting: data.posting, match: data.match });
      setOpen(false);
    },
  });
  useEffect(() => {
    setTitle(result.posting.title);
    setCompany(result.posting.company);
  }, [result.posting.title, result.posting.company]);

  if (!open)
    return (
      <p className="mt-2 flex flex-wrap items-center gap-2 text-sm text-ink-muted">
        Wrong title or company?
        <Button variant="ghost" size="sm" onClick={() => setOpen(true)} data-testid="intake-edit">
          <Icon name="pencil" size={16} />
          Edit
        </Button>
      </p>
    );
  const valid = title.trim().length > 0 && company.trim().length > 0;
  return (
    <form
      ref={formRef}
      className="mt-2 flex flex-col gap-2 rounded-xl border border-line bg-card p-3 sm:flex-row sm:items-end"
      data-testid="intake-edit-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (valid) save.mutate();
      }}
    >
      <label className="flex min-w-0 flex-1 flex-col gap-1 text-sm">
        <span className="font-semibold">Title</span>
        <input className={inputClass} value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} autoFocus />
      </label>
      <label className="flex min-w-0 flex-1 flex-col gap-1 text-sm">
        <span className="font-semibold">Company</span>
        <input className={inputClass} value={company} maxLength={300} onChange={(e) => setCompany(e.target.value)} />
      </label>
      <div className="flex gap-2">
        <Button type="submit" disabled={!valid || save.isPending} data-testid="intake-edit-save">
          <Icon name="check" size={16} />
          {save.isPending ? "Saving…" : "Save"}
        </Button>
        <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
      {save.error && <p role="alert" className="text-sm text-bad">{(save.error as Error).message}</p>}
    </form>
  );
}

/**
 * The result card, kept in step with the job as the server has it now: an answer given in the job drawer
 * ("Needs your answer") refetches ["job", id], and the card's fit and question chips follow. Before the first
 * fetch it shows the result the check returned.
 */
function LiveCard({ result }: { result: AnalyzeSourceOut }) {
  const live = useQuery({ queryKey: ["job", result.posting.id], queryFn: () => api.job(result.posting.id) });
  const match = live.data?.match ?? result.match;
  return <JobCard item={{ posting: result.posting, match, application_status: null }} />;
}
