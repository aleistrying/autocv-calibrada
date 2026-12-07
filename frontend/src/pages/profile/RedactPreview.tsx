/**
 * "See what the AI sees": the CV text exactly as a model would receive it, after ai/redact.py removed the
 * contact details. It calls POST /v1/cv/redact-preview, which stores nothing and calls no model.
 *
 * The link only shows when the server has that endpoint (one cheap probe per session: an empty form, which
 * the endpoint refuses without doing anything; a 404 means an older server, and the link stays hidden).
 * It previews the CV the user just chose; with none chosen yet it opens the file chooser first. The server sends
 * every count key (zeros too); only the non-zero ones become chips.
 */
import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Fragment, useRef } from "react";
import { api } from "../../api/client";
import { Icon } from "../../components/Icon";
import { Button, ErrorBox, Loading } from "../../components/ui";
import { countLabel } from "./redactLabels";

/** The text with every [PLACEHOLDER] the redaction put in marked, so the removed spots stand out. */
function Marked({ text }: { text: string }) {
  const parts = text.split(/(\[[A-Z_]+\])/g);
  return (
    <>
      {parts.map((p, i) =>
        /^\[[A-Z_]+\]$/.test(p) ? (
          <mark key={i} className="rounded bg-warn-bg px-0.5 font-semibold text-warn" data-testid="redact-mark">
            {p}
          </mark>
        ) : (
          <Fragment key={i}>{p}</Fragment>
        ),
      )}
    </>
  );
}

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
  const open = preview.isPending || preview.isSuccess || preview.isError;

  if (!available.data) return null;

  const run = (f: File) => preview.mutate(f);
  const counts = Object.entries(preview.data?.counts ?? {}).filter(([, n]) => n > 0);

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
      <Dialog.Root open={open} onOpenChange={(o) => !o && preview.reset()}>
        <Dialog.Portal>
          <Dialog.Overlay className="anim-scrim fixed inset-0 z-30 bg-scrim" />
          <Dialog.Content
            className="anim-panel fixed right-0 top-0 z-30 flex h-full w-full max-w-lg flex-col border-l border-line bg-card shadow-xl"
            aria-describedby="redact-desc"
            data-testid="redact-preview"
          >
            <div className="flex items-center gap-3 border-b border-line px-5 py-3">
              <span className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-ok-bg text-ok">
                <Icon name="shield" size={20} />
              </span>
              <div className="min-w-0 flex-1">
                <Dialog.Title className="text-lg font-bold leading-tight">What the AI sees</Dialog.Title>
                <p id="redact-desc" className="text-sm text-ink-muted">
                  Not saved. No AI was called.
                </p>
              </div>
              <Dialog.Close asChild>
                <Button variant="ghost" size="icon" aria-label="Close preview">
                  <Icon name="x" size={20} />
                </Button>
              </Dialog.Close>
            </div>
            <div className="flex min-h-0 flex-1 flex-col gap-3 px-5 py-4">
              {preview.isPending && <Loading label="Removing contact details…" />}
              <ErrorBox error={preview.error} onRetry={preview.variables ? () => run(preview.variables) : undefined} />
              {preview.data && (
                <>
                  <div className="flex flex-wrap items-center gap-2" aria-label="Removed" data-testid="redact-counts">
                    <span className="text-sm font-semibold">Removed:</span>
                    {counts.length === 0 ? (
                      <span className="text-sm text-ink-muted">nothing found</span>
                    ) : (
                      counts.map(([k, n]) => (
                        <span key={k} className="inline-flex items-center gap-1 rounded-full bg-ok-bg px-2.5 py-1 text-[0.8125rem] font-semibold text-ok"
                          data-testid="redact-count">
                          <Icon name="eyeOff" size={14} />
                          {countLabel(k, n)}
                        </span>
                      ))
                    )}
                  </div>
                  <pre className="min-h-0 flex-1 overflow-auto whitespace-pre-wrap break-words rounded-xl border border-line bg-bg p-3 font-sans text-sm leading-relaxed"
                    data-testid="redact-text" tabIndex={0}>
                    <Marked text={preview.data.text} />
                  </pre>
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
                </>
              )}
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </>
  );
}
