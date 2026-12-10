/**
 * Profile: the user's facts (confirm / edit / date / remove), a short preferences summary, CV upload and
 * skill gaps. Only confirmed, unexpired facts are used for matching.
 *
 * Layout: facts are the main column; preferences, CV and gaps sit in a side column.
 * - Facts waiting for an answer come first, each with the CV line it came from.
 * - Confirmed facts are grouped by kind, in the server's order: kinds a job can require as a must first,
 *   most important fact first inside each group (backend/app/services/fact_order.py). Each fact is one
 *   compact row: value, then its dates or years, level and "in N jobs" in muted text. The CV quote opens
 *   on demand; edit and remove are quiet icon buttons.
 * - Preferences are a summary; "Edit preferences" opens the onboarding wizard (/welcome?edit=1).
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useEffect, useRef, useState, type CSSProperties, type DragEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import type { Fact, FactCreate, FactPatch, Preferences } from "../api/types";
import { Icon } from "../components/Icon";
import { RankModeToggle } from "../components/RankMode";
import { useToast } from "../components/toast";
import { Button, Card, ErrorBox, Loading, PageTitle, Pill, SectionTitle, inputClass } from "../components/ui";
import { DEGREE, FOCUS, MODES, money, relocateMode, relocateText } from "./onboarding/choices";
import { KindPicker } from "./profile/KindPicker";
import { useAiInfo } from "../components/AiMode";
import { readJson, writeJson } from "../lib/storage";
import { RedactPreviewLink, UploadSheet, staggerStyle } from "./profile/RedactPreview";
import { countLabel } from "./profile/redactLabels";
import { SuggestedRoles } from "./profile/SuggestedRoles";
import { KIND_META, KIND_ORDER, KindIcon, KindTile, LevelChip, isKind, type FactKind } from "./profile/kinds";
import { durationLabel, formatFactDate, isPast, parseDateInput, rangeLabel, yearsLabel, type DateRole } from "./profile/dates";
import { UNDO_MS, scheduleRemoval, undoRemoval, useHiddenFacts } from "./profile/pendingRemoval";

// The server's MAX_CV_UPLOAD_BYTES is 20 MiB by default but 5 MiB on the public demo (infra/deploy/demo.env.example),
// and the API does not report it. 5 MB is true on both, so the copy below never promises more than the server takes.
const MAX_CV_MB = 5;
const MAX_CV_BYTES = MAX_CV_MB * 1024 * 1024;
const CV_EXTENSIONS = [".pdf", ".docx"];
const PICKS_KEY = "autocv.skillPicks";
/** Side-card heading tiles: a little colour so the column is not all grey (marigold marks Preferences, the
 * settings the user owns). Icons are 4:1 or more on their tint in both themes (--tint-* in index.css). */
const TILE = {
  prefs: "bg-[var(--tint-acc)] text-[var(--chart-3)]",
  cv: "bg-[var(--tint-6)] text-[var(--chart-6)]",
  gaps: "bg-[var(--tint-5)] text-[var(--chart-5)]",
};

export function Profile() {
  const profile = useQuery({ queryKey: ["profile"], queryFn: api.profile });
  // A fact being removed is hidden for the few seconds its "Undo" toast is up (pendingRemoval.ts).
  const hidden = useHiddenFacts();
  const facts = (profile.data?.facts ?? []).filter((f) => !hidden.has(f.id));
  const confirmed = facts.filter((f) => f.confirmed).length;
  return (
    <>
      <PageTitle
        title="Profile"
        subtitle={
          profile.data ? (
            <>
              <strong className="font-semibold text-ink">{confirmed} confirmed facts</strong> · only these are used for matching
            </>
          ) : undefined
        }
      />
      {profile.isPending && <Loading label="Loading your profile…" />}
      <ErrorBox error={profile.error} onRetry={() => void profile.refetch()} />
      {profile.data && (
        // Preferences come first in the DOM so phones show them before the long fact list; on wide screens
        // the grid puts the facts in the left column and preferences at the top of the right one.
        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem] lg:grid-rows-[auto_1fr]">
          <div className="lg:col-start-2 lg:row-start-1">
            <PreferencesSummary prefs={profile.data.preferences} />
          </div>
          <div className="lg:col-start-1 lg:row-span-2 lg:row-start-1">
            <FactsSection facts={facts} />
          </div>
          <div className="flex flex-col gap-4 lg:col-start-2 lg:row-start-2">
            <CvUpload />
            <SkillGaps />
          </div>
        </div>
      )}
    </>
  );
}

/** Refresh everything that depends on the user's facts. */
function useInvalidateFacts() {
  const qc = useQueryClient();
  // Resolves once the profile (and the rest) have been fetched again, for callers that wait for the new list.
  return () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: ["profile"] }),
      qc.invalidateQueries({ queryKey: ["feed"] }),
      qc.invalidateQueries({ queryKey: ["skill-gaps"] }),
      qc.invalidateQueries({ queryKey: ["preferences-suggest"] }),
    ]);
}

/** Plain-words reason a file cannot be uploaded, or null when it looks fine. */
function checkCv(file: File): string | null {
  const name = file.name.toLowerCase();
  if (!CV_EXTENSIONS.some((ext) => name.endsWith(ext))) return "Please choose a PDF or DOCX file.";
  if (file.size === 0) return "That file is empty.";
  if (file.size > MAX_CV_BYTES) return `That file is larger than ${MAX_CV_MB} MB.`;
  return null;
}

/**
 * A real button that opens the file chooser, the chosen file's name next to it, and a drop target around both.
 * The native input stays (hidden) for the chooser and for keyboard-free tests, so the browser's own
 * "No file chosen" text never shows.
 *
 * Sending a file starts two real requests together: the redaction preview (fast, no model) and the upload (which
 * redacts again on the server, then extracts with the model). The upload sheet (profile/RedactPreview.tsx) shows the
 * cleaning from the first and the progress and facts from the second; the facts are the same rows as the page's
 * "To confirm" list, so they can be confirmed or edited right there.
 */
export function CvUpload() {
  const invalidate = useInvalidateFacts();
  const ai = useAiInfo();
  const [problem, setProblem] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const [lastFile, setLastFile] = useState<File | null>(null); // what "See what the AI sees" previews
  const [dragging, setDragging] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [sheetOpen, setSheetOpen] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const upload = useMutation({ mutationFn: api.uploadCv, onSuccess: invalidate });
  const preview = useMutation({ mutationFn: api.redactPreview });
  // The facts this upload added that still wait for an answer, live from the profile (a confirm drops one).
  const profile = useQuery({ queryKey: ["profile"], queryFn: api.profile });
  const hidden = useHiddenFacts();
  const newIds = new Set((upload.data?.facts ?? []).map((f) => f.id));
  // Until the profile is fetched again after the upload, the upload's own copy of the facts is the newest.
  const fresh = profile.data && profile.dataUpdatedAt > upload.submittedAt;
  const waiting = (fresh ? profile.data!.facts.filter((f) => newIds.has(f.id)) : (upload.data?.facts ?? [])).filter(
    (f) => !f.confirmed && !hidden.has(f.id),
  );

  // Show the real elapsed time while the server reads the CV (no fake percentages).
  useEffect(() => {
    if (!upload.isPending) return;
    setSeconds(0);
    const timer = window.setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => window.clearInterval(timer);
  }, [upload.isPending]);

  const send = (file: File | undefined) => {
    if (!file) return;
    const reason = checkCv(file);
    setProblem(reason);
    setChosen(file.name);
    setLastFile(reason ? null : file);
    if (reason) {
      upload.reset();
      return;
    }
    preview.reset();
    preview.mutate(file);
    upload.mutate(file);
    setSheetOpen(true);
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    if (!upload.isPending) send(e.dataTransfer.files?.[0]);
  };

  return (
    <Card>
      <SectionTitle icon="upload" tile={TILE.cv}>Upload CV</SectionTitle>
      <div
        className={`flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border-2 border-dashed p-3 transition-[background-color,border-color] duration-[var(--dur-1)] ${
          dragging ? "border-solid border-acc bg-sunken" : "border-line-strong"
        }`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        data-testid="cv-drop"
      >
        <Button type="button" variant="secondary" onClick={() => fileRef.current?.click()} disabled={upload.isPending}
          data-testid="cv-choose">
          <Icon name="upload" size={18} />
          {chosen ? "Choose another" : "Choose CV"}
        </Button>
        <span className="min-w-0 flex-1 truncate text-sm text-ink-muted" data-testid="cv-filename" title={chosen ?? undefined}>
          {chosen ? (
            <span className="inline-flex max-w-full items-center gap-1.5 font-semibold text-ink">
              <Icon name="fileText" size={16} className="shrink-0" />
              <span className="truncate">{chosen}</span>
            </span>
          ) : (
            "or drop it here"
          )}
        </span>
        <input
          ref={fileRef}
          type="file"
          hidden // opened by the button; display:none inputs still open the chooser on click()
          aria-label="CV file"
          accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          onChange={(e) => {
            send(e.target.files?.[0]);
            e.target.value = ""; // lets the same file be chosen again
          }}
          disabled={upload.isPending}
        />
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <p className="flex items-start gap-2 text-sm text-ink-muted" data-testid="cv-ai-mode">
          <Icon name="shield" size={16} className="mt-0.5 shrink-0 text-ok" />
          <span>
            <strong className="font-semibold text-ink">AI: {ai?.label ?? "…"}</strong> · your CV is cleaned first. PDF or
            DOCX, up to {MAX_CV_MB} MB.
          </span>
        </p>
        <RedactPreviewLink
          file={lastFile}
          onChoose={setLastFile}
          // A file picked from the preview is not uploaded yet; one already sent (upload.variables) needs no offer.
          onUpload={lastFile && upload.variables !== lastFile && !upload.isPending ? () => send(lastFile) : undefined}
        />
      </div>
      {upload.isPending && !sheetOpen && <Loading label={`Reading your CV… ${seconds} s`} />}
      {problem && (
        <p role="alert" className="mt-2 flex items-center gap-2 text-sm text-bad">
          <Icon name="alert" size={16} />
          {problem}
        </p>
      )}
      <ErrorBox error={upload.error} onRetry={upload.variables ? () => upload.mutate(upload.variables) : undefined} />
      {upload.data && (
        // Not a live region: the upload sheet announces the result once.
        <p className="mt-2 flex items-start gap-2 text-sm">
          <Icon name="circleCheck" size={16} className="mt-0.5 text-ok" />
          <span>
            Read {upload.data.document.filename}: {upload.data.facts.length} facts to review. Removed before AI:{" "}
            {Object.entries(upload.data.redactions)
              .filter(([, v]) => v > 0)
              .map(([k, v]) => countLabel(k, v))
              .join(", ") || "nothing"}
            .
          </span>
        </p>
      )}
      <UploadSheet
        open={sheetOpen}
        onClose={() => setSheetOpen(false)}
        preview={preview}
        upload={{ isSuccess: upload.isSuccess, error: upload.error, retry: upload.variables ? () => upload.mutate(upload.variables) : undefined }}
        seconds={seconds}
        found={upload.data?.facts.length ?? 0}
        waiting={waiting.length}
        confirmAll={waiting.length > 1 ? <ConfirmAll facts={waiting} primary /> : undefined}
        facts={
          waiting.length > 0 ? (
            <ul className="flex flex-col gap-2" aria-label="Facts to confirm">
              {waiting.map((f, i) => (
                <FactRow key={f.id} fact={f} pending className="anim-stagger" style={staggerStyle(i)} />
              ))}
            </ul>
          ) : (
            <p className="flex items-center gap-2 text-[0.9375rem] text-ink-muted" data-testid="cv-facts-empty">
              <Icon name="circleCheck" size={18} className="text-ok" />
              {upload.data?.facts.length ? "All reviewed." : "Nothing new to review."}
            </p>
          )
        }
      />
    </Card>
  );
}

export function FactsSection({ facts }: { facts: Fact[] }) {
  const pending = facts.filter((f) => !f.confirmed);
  const confirmed = facts.filter((f) => f.confirmed);
  // Group in the server's kind order; facts arrive already sorted inside each kind.
  const groups = KIND_ORDER.map((kind) => ({ kind, facts: confirmed.filter((f) => f.kind === kind) })).filter(
    (g) => g.facts.length > 0,
  );
  const other = confirmed.filter((f) => !isKind(f.kind));
  return (
    <Card className="flex flex-col gap-4">
      <div className="flex flex-col gap-3">
        {/* One title per level: the page title and its "N confirmed facts" already name this list, so the card's
            own heading is for screen readers only. */}
        <h2 className="sr-only">Your facts</h2>
        <AddFact />
      </div>
      {pending.length > 0 && (
        <section aria-labelledby="pending-heading" className="rounded-xl bg-warn-bg p-3" data-testid="pending-facts">
          <h3 id="pending-heading" className="mb-1 flex items-center gap-2 font-semibold text-warn">
            <Icon name="help" size={18} />
            To confirm from your CV ({pending.length})
          </h3>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-ink-muted">Check the quote, then confirm.</p>
            {pending.length > 1 && <ConfirmAll facts={pending} />}
          </div>
          <ul className="flex flex-col gap-2">
            {pending.map((f) => (
              <FactRow key={f.id} fact={f} pending />
            ))}
          </ul>
        </section>
      )}
      <section aria-labelledby="confirmed-heading">
        <h3 id="confirmed-heading" className="mb-2 flex items-center gap-2 font-semibold">
          <Icon name="circleCheck" size={18} className="text-ok" />
          Confirmed
          <span className="text-sm font-normal text-ink-muted">· most important first</span>
        </h3>
        {confirmed.length === 0 ? (
          <p className="text-sm text-ink-muted">None yet. Upload your CV or add a fact.</p>
        ) : (
          <div className="gap-4 xl:columns-2">
            {groups.map((g) => (
              <FactGroup key={g.kind} title={KIND_META[g.kind].group} kind={g.kind} facts={g.facts} />
            ))}
            {other.length > 0 && <FactGroup title="Other" kind="other" facts={other} />}
          </div>
        )}
      </section>
    </Card>
  );
}

/** Confirm every waiting fact in one go (one request per fact, one toast for all). `primary`: the upload sheet's main action. */
function ConfirmAll({ facts, primary = false }: { facts: Fact[]; primary?: boolean }) {
  const invalidate = useInvalidateFacts();
  const toast = useToast();
  const all = useMutation({
    mutationFn: async () => {
      for (const f of facts) await api.patchFact(f.id, { confirmed: true });
    },
    onSuccess: () => toast(`Confirmed ${facts.length} facts`),
    onSettled: invalidate, // also after a partial failure, so the list shows what is left
  });
  return (
    <div>
      <Button
        size={primary ? undefined : "sm"}
        variant={primary ? "primary" : undefined}
        onClick={() => all.mutate()}
        disabled={all.isPending}
        data-testid="confirm-all"
      >
        <Icon name="check" size={16} />
        {all.isPending ? "Confirming…" : `Confirm all ${facts.length}`}
      </Button>
      <ErrorBox error={all.error} onRetry={() => all.mutate()} />
    </div>
  );
}

function FactGroup({ title, kind, facts }: { title: string; kind: string; facts: Fact[] }) {
  const id = `group-${kind}`;
  return (
    <section aria-labelledby={id} className="mb-4 break-inside-avoid" data-testid="fact-group" data-kind={kind}>
      <h4 id={id} className="mb-1 flex items-center gap-2 text-[0.9375rem] font-semibold">
        <KindTile kind={kind} />
        {title}
        <span className="font-normal text-ink-muted">{facts.length}</span>
      </h4>
      <ul className="divide-y divide-line rounded-lg border border-line">
        {facts.map((f) => (
          <FactRow key={f.id} fact={f} />
        ))}
      </ul>
    </section>
  );
}

/** The level word (Basic / Working / Advanced or Fluent) for a kind that has levels, shown as a LevelChip. */
function factLevel(fact: Fact): { word: string; level: number } | null {
  const meta = isKind(fact.kind) ? KIND_META[fact.kind] : null;
  if (!meta?.levels || !fact.level) return null;
  const level = Math.min(fact.level, 3);
  return { word: meta.levels[level - 1], level };
}

/** The muted details after a fact's value: dates or years, and how many jobs ask for it (the level is a chip). */
function factMeta(fact: Fact): string[] {
  const kind = isKind(fact.kind) ? fact.kind : null;
  const meta = kind ? KIND_META[kind] : null;
  const out: string[] = [];
  if (meta?.dates === "span") {
    // Stated years win (for an overall-experience fact they cover more than the one range quoted);
    // without them, the length of the span is shown instead.
    if (fact.years != null) out.push(yearsLabel(fact.years));
    const range = rangeLabel(fact.start_date, fact.end_date);
    if (range) out.push(range);
    const span = fact.years == null && fact.start_date ? durationLabel(fact.start_date, fact.end_date) : null;
    if (span) out.push(span);
  } else if (meta?.years && fact.years != null) {
    out.push(yearsLabel(fact.years));
  }
  if (meta?.dates === "licence" && fact.start_date) out.push(`Issued ${formatFactDate(fact.start_date, "start")}`);
  if (fact.valid_until && !isPast(fact.valid_until)) {
    out.push(`${meta?.dates === "licence" ? "Expires" : "Until"} ${formatFactDate(fact.valid_until, "valid")}`);
  }
  if (fact.match_uses) out.push(`in ${fact.match_uses} ${fact.match_uses === 1 ? "job" : "jobs"}`);
  return out;
}

const needsDates = (f: Fact) =>
  isKind(f.kind) && KIND_META[f.kind].dates === "span" && !f.start_date && !f.end_date;

function FactRow({
  fact,
  pending = false,
  className = "",
  style,
}: {
  fact: Fact;
  pending?: boolean;
  /** The upload sheet staggers its rows in (anim-stagger + --i). */
  className?: string;
  style?: CSSProperties;
}) {
  const invalidate = useInvalidateFacts();
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [quoteOpen, setQuoteOpen] = useState(false);
  // A confirmed waiting fact turns green with a check for a moment before it leaves the list, so the click
  // visibly worked (the toast alone is easy to miss behind the upload sheet).
  const [justConfirmed, setJustConfirmed] = useState(false);
  const patch = useMutation({
    mutationFn: (body: FactPatch) => api.patchFact(fact.id, body),
    onSuccess: (_, body) => {
      setEditing(false);
      toast(body.value !== undefined ? `Saved “${body.value}”` : `Confirmed “${fact.value}”`);
      if (pending && body.confirmed && body.value === undefined) {
        setJustConfirmed(true);
        window.setTimeout(invalidate, 700);
      } else invalidate();
    },
  });
  // Removal waits UNDO_MS behind an "Undo" toast before it reaches the server (pendingRemoval.ts).
  const remove = () => {
    scheduleRemoval(fact.id, () =>
      api.deleteFact(fact.id).then(invalidate, (e: unknown) => {
        toast(`Could not remove “${fact.value}”. Try again.`);
        throw e;
      }),
    );
    toast(`Removed “${fact.value}”`, { action: { label: "Undo", onClick: () => undoRemoval(fact.id) }, ms: UNDO_MS });
  };
  const datesProblem = patch.error instanceof ApiError && patch.error.code === "invalid_dates" ? patch.error.message : null;
  const expired = isPast(fact.valid_until);
  const busy = patch.isPending;
  const meta = factMeta(fact);
  const level = factLevel(fact);
  const quoteId = `quote-${fact.id}`;
  const quiet = "h-8 w-8 text-ink-muted hover:text-ink"; // quiet 32 px icon buttons (WCAG 2.5.8 needs 24)

  return (
    <li
      className={`flex flex-col gap-1 px-3 py-1.5 transition-colors duration-300 ${pending ? (justConfirmed ? "rounded-lg border border-ok bg-ok-bg" : "rounded-lg border border-line bg-card") : ""} ${className}`}
      style={style}
      data-testid="fact-row"
      data-fact-id={fact.id}
    >
      {/* A waiting fact carries a Confirm button too: on a phone its buttons wrap under the value. */}
      <div className={`flex items-center gap-2 ${pending ? "flex-wrap" : ""}`}>
        <div className={`min-w-0 flex-1 ${pending ? "basis-48" : ""}`}>
          {pending && (
            <p className="flex items-center gap-1 text-xs font-semibold tracking-wide text-ink-muted uppercase">
              <KindIcon kind={fact.kind} size={14} />
              {isKind(fact.kind) ? KIND_META[fact.kind].one : fact.kind}
            </p>
          )}
          <p className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <span className={`text-base font-semibold break-words ${expired ? "text-ink-muted line-through" : ""}`}>{fact.value}</span>
            {level && <LevelChip word={level.word} level={level.level} />}
            {meta.length > 0 && (
              <span className="text-sm text-ink-muted">
                {/* Each detail stays on one line; the line may break only at the separators. */}
                {meta.map((m, i) => (
                  <Fragment key={m}>
                    {i > 0 && " · "}
                    <span className="whitespace-nowrap">{m}</span>
                  </Fragment>
                ))}
              </span>
            )}
            {expired && (
              <Pill tone="bad" icon="ban" className="self-center">
                Expired {formatFactDate(fact.valid_until, "valid")}
              </Pill>
            )}
            {!editing && needsDates(fact) && (
              <button
                type="button"
                onClick={() => setEditing(true)}
                className="inline-flex min-h-6 items-center gap-1 rounded-full border border-dashed border-line-strong px-2 text-xs font-semibold text-ink-muted hover:bg-sunken"
                aria-label={`Add dates to ${fact.value}`}
              >
                <Icon name="calendar" size={12} />
                Add dates
              </button>
            )}
          </p>
        </div>
        {!editing && (
          <div className="ml-auto flex shrink-0 items-center gap-0.5">
            {pending && justConfirmed && (
              <span className="inline-flex min-h-8 items-center gap-1 px-2 text-sm font-semibold text-ok" role="status">
                <Icon name="check" size={16} />
                Confirmed
              </span>
            )}
            {pending && !justConfirmed && (
              <Button size="sm" onClick={() => patch.mutate({ confirmed: true })} disabled={busy} aria-label={`Confirm ${fact.value}`}>
                <Icon name="check" size={16} />
                {busy ? "Confirming…" : "Confirm"}
              </Button>
            )}
            {!pending && fact.evidence_quote && (
              <Button
                variant="ghost"
                size="icon"
                className={quiet}
                onClick={() => setQuoteOpen((o) => !o)}
                aria-expanded={quoteOpen}
                aria-controls={quoteId}
                aria-label={`${quoteOpen ? "Hide" : "Show"} quote for ${fact.value}`}
                title="CV quote"
              >
                <Icon name="fileText" size={16} />
              </Button>
            )}
            <Button variant="ghost" size="icon" className={quiet} onClick={() => setEditing(true)} aria-label={`Edit ${fact.value}`} title="Edit">
              <Icon name="pencil" size={16} />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              className={`${quiet} hover:bg-bad-bg hover:text-bad`}
              onClick={remove}
              disabled={busy}
              aria-label={`Remove ${fact.value}`}
              title="Remove"
            >
              <Icon name="trash" size={16} />
            </Button>
          </div>
        )}
      </div>
      {/* The CV line this fact came from: always shown while it waits for an answer, on demand after. */}
      {(pending || quoteOpen) &&
        (fact.evidence_quote ? (
          <p id={quoteId} className="anim-rise text-sm text-ink-muted italic">
            <span className="sr-only">From your CV: </span>“{fact.evidence_quote}”
          </p>
        ) : (
          <p className="text-sm text-ink-muted">{fact.source === "user" ? "Added by you" : "No quote from your CV"}</p>
        ))}
      {editing && (
        <FactEditor
          fact={fact}
          busy={busy}
          serverProblem={datesProblem}
          onCancel={() => {
            setEditing(false);
            patch.reset();
          }}
          onSave={(body) => patch.mutate(body)}
        />
      )}
      {/* Dates the server refused (422 invalid_dates) show inside the editor, next to the date fields. */}
      <ErrorBox error={datesProblem ? null : patch.error} />
    </li>
  );
}

/** Inline editor: the value, plus only the date and years fields that apply to this kind. */
function FactEditor({
  fact,
  busy,
  serverProblem,
  onCancel,
  onSave,
}: {
  fact: Fact;
  busy: boolean;
  /** The server's reason for refusing the dates (422 invalid_dates), shown where the dates are. */
  serverProblem: string | null;
  onCancel: () => void;
  onSave: (body: FactPatch) => void;
}) {
  const meta = isKind(fact.kind) ? KIND_META[fact.kind] : null;
  const shape = meta?.dates ?? "none";
  const [value, setValue] = useState(fact.value);
  const [start, setStart] = useState(formatFactDate(fact.start_date, "start"));
  const [end, setEnd] = useState(formatFactDate(fact.end_date, "end"));
  const [valid, setValid] = useState(formatFactDate(fact.valid_until, "valid"));
  const [years, setYears] = useState(fact.years?.toString() ?? "");
  const [level, setLevel] = useState<number | null>(fact.level ?? null);
  const [problem, setProblem] = useState<string | null>(null);

  const submit = () => {
    const body: FactPatch = { value: value.trim(), confirmed: true };
    const read = (text: string, role: DateRole) => parseDateInput(text, role);
    if (shape === "span" || shape === "licence") {
      const s = read(start, "start");
      if (s === undefined) return setProblem("Start: use a year like 2021 or a month like Mar 2021.");
      body.start_date = s;
    }
    if (shape === "span") {
      const e = read(end, "end");
      if (e === undefined) return setProblem("End: use a year like 2023 or a month like Jun 2023.");
      if (e && body.start_date && e < body.start_date) return setProblem("The end is before the start.");
      body.end_date = e;
    }
    if (shape === "licence" || shape === "valid") {
      const v = read(valid, "valid");
      if (v === undefined) return setProblem("Use a year like 2027 or a month like Sep 2027.");
      if (v && body.start_date && v < body.start_date) return setProblem("It expires before it was issued.");
      body.valid_until = v;
    }
    if (meta?.years) body.years = years.trim() === "" ? null : Math.max(0, Number(years));
    if (meta?.levels) body.level = level;
    setProblem(null);
    onSave(body);
  };

  const dateField = (label: string, text: string, set: (v: string) => void, placeholder: string) => (
    <label className="flex min-w-0 flex-col gap-1 text-sm">
      <span className="font-semibold">{label}</span>
      <input className={`${inputClass} w-full`} value={text} onChange={(e) => set(e.target.value)} placeholder={placeholder} />
    </label>
  );

  return (
    <form
      className="anim-rise mt-1 flex flex-col gap-3 rounded-lg bg-sunken p-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) submit();
      }}
      onKeyDown={(e) => e.key === "Escape" && onCancel()}
    >
      <input
        className={`${inputClass} w-full`}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        aria-label={`New value for ${fact.value}`}
        autoFocus
      />
      {meta?.levels && <LevelPicker words={meta.levels} value={level} onChange={setLevel} />}
      {(shape !== "none" || meta?.years) && (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          {(shape === "span" || shape === "licence") &&
            dateField(shape === "licence" ? "Issued" : "Start", start, setStart, "Mar 2021")}
          {shape === "span" && dateField("End", end, setEnd, "Empty = now")}
          {(shape === "licence" || shape === "valid") && dateField(shape === "licence" ? "Expires" : "Valid until", valid, setValid, "Sep 2027")}
          {meta?.years && (
            <label className="flex min-w-0 flex-col gap-1 text-sm">
              <span className="font-semibold">Years</span>
              <input className={`${inputClass} w-full`} type="number" min={0} max={60} step={0.5} value={years} onChange={(e) => setYears(e.target.value)} />
            </label>
          )}
        </div>
      )}
      {(problem ?? serverProblem) && (
        <p role="alert" className="flex items-center gap-2 text-sm text-bad" data-testid="fact-date-problem">
          <Icon name="alert" size={16} />
          {problem ?? serverProblem}
        </p>
      )}
      <div className="flex gap-2">
        <Button size="sm" type="submit" disabled={busy || !value.trim()}>
          Save
        </Button>
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/**
 * Add a fact by hand. A link like /profile?add=language&value=French (the job drawer's "Edit in Profile") opens
 * it on that kind with the value filled in, scrolled into view and focused. Kinds with levels (language, skill)
 * get a level choice: a job that asks "what is your French level?" needs one.
 */
function AddFact() {
  const invalidate = useInvalidateFacts();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const asked = params.get("add");
  const [kind, setKind] = useState<FactKind>(asked && isKind(asked) ? asked : "skill");
  const [value, setValue] = useState(asked ? (params.get("value") ?? "") : "");
  const [level, setLevel] = useState<number | null>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const levels = KIND_META[kind].levels;

  useEffect(() => {
    if (!asked) return;
    formRef.current?.scrollIntoView({ block: "center" });
    inputRef.current?.focus();
    inputRef.current?.select();
    // Done with the link: a reload or "back" should not open it again.
    setParams((p) => {
      p.delete("add");
      p.delete("value");
      return p;
    }, { replace: true });
  }, [asked, setParams]);

  const add = useMutation({
    mutationFn: (fact: FactCreate) => api.updateProfile({ new_facts: [fact] }),
    onSuccess: (_, fact) => {
      toast(`Added “${fact.value}”`);
      setValue("");
      setLevel(null);
      invalidate();
    },
  });
  return (
    <form
      ref={formRef}
      className="flex flex-wrap items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) add.mutate({ kind, value: value.trim(), ...(levels && level ? { level } : {}) });
      }}
      data-testid="add-fact"
      data-kind={kind}
    >
      <KindPicker value={kind} onChange={setKind} />
      <input
        ref={inputRef}
        className={`${inputClass} min-w-0 flex-1 basis-28`}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        aria-label="Add a fact"
        placeholder={`Add a ${KIND_META[kind].one.toLowerCase()}`}
        data-testid="add-fact-value"
      />
      {levels && <LevelPicker words={levels} value={level} onChange={setLevel} />}
      <Button type="submit" disabled={!value.trim() || add.isPending}>
        <Icon name="plus" size={16} />
        Add
      </Button>
      <ErrorBox error={add.error} />
    </form>
  );
}

/** Three small toggle buttons for a level (1-3); pressing the chosen one again clears it. */
function LevelPicker({ words, value, onChange }: { words: string[]; value: number | null; onChange: (l: number | null) => void }) {
  return (
    <div role="group" aria-label="Level" className="inline-flex overflow-hidden rounded-lg border border-line" data-testid="level-picker">
      {words.map((w, i) => (
        <button
          key={w}
          type="button"
          aria-pressed={value === i + 1}
          onClick={() => onChange(value === i + 1 ? null : i + 1)}
          className="min-h-10 bg-card px-3 text-sm font-medium text-ink hover:bg-sunken aria-pressed:bg-ink aria-pressed:text-bg"
        >
          {w}
        </button>
      ))}
    </div>
  );
}

/** Preferences as a few short lines; "Edit preferences" opens the onboarding wizard on its summary. */
function PreferencesSummary({ prefs }: { prefs: Preferences }) {
  const navigate = useNavigate();
  const empty = prefs.target_titles.length === 0 && prefs.locations.length === 0;
  const modes = MODES.filter((m) => prefs.work_modes.includes(m.value)).map((m) => m.label);
  const strict = (key: string) => (prefs.hard_constraints.includes(key) ? " (must match)" : "");
  const rows: [string, string][] = [
    ["Work", prefs.target_titles.join(", ") || "Any title"],
    ["Ranks first", FOCUS.find((f) => f.value === (prefs.fit_focus ?? "skills"))!.label],
    ["Where", `${prefs.locations.join(", ") || "Anywhere"}${strict("location")}`],
    ["Mode", `${modes.join(", ") || "Any"}${strict("work_mode")}`],
    ["Pay from", prefs.min_salary_cad ? `${money(prefs.min_salary_cad)} a year` : "Any pay"],
    ["Jobs a day", String(prefs.feed_cap)],
    ["Degree above mine", DEGREE.find((d) => d.value === (prefs.degree_strictness ?? "strict"))!.label],
    ["Relocate", relocateText(relocateMode(prefs.open_to_relocate, prefs.relocate_to), prefs.relocate_to ?? [])],
  ];
  return (
    <Card className="border-t-4 border-t-acc" data-testid="prefs-card">
      <div className="mb-2 flex items-center justify-between gap-2">
        <SectionTitle icon="sliders" tile={TILE.prefs}>Preferences</SectionTitle>
        {!empty && (
          <Button size="sm" onClick={() => navigate("/welcome?edit=1", { state: { from: "/profile" } })} data-testid="prefs-edit">
            <Icon name="pencil" size={16} />
            Edit preferences
          </Button>
        )}
      </div>
      {empty ? (
        <div className="flex flex-col items-start gap-2">
          <p className="text-sm text-ink-muted">Not set yet. We can fill them in from your CV.</p>
          <Button variant="primary" onClick={() => navigate("/welcome", { state: { from: "/profile" } })} data-testid="prefs-setup">
            <Icon name="sparkles" size={16} />
            Set up preferences
          </Button>
        </div>
      ) : (
        <dl className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-[0.9375rem]" data-testid="prefs-summary">
          {rows.map(([label, value]) => (
            <div key={label} className="contents">
              <dt className="text-sm text-ink-muted">{label}</dt>
              <dd className="font-semibold break-words">{value}</dd>
            </div>
          ))}
        </dl>
      )}
      <SuggestedRoles />
      <RankModeToggle prefs={prefs} />
    </Card>
  );
}

function loadPicks(): string[] {
  const raw = readJson(PICKS_KEY);
  return Array.isArray(raw) ? raw.filter((x): x is string => typeof x === "string") : [];
}

function SkillGaps() {
  const gaps = useQuery({ queryKey: ["skill-gaps"], queryFn: () => api.skillGaps() });
  // Job titles let each gap cite the saved jobs it came from.
  const apps = useQuery({ queryKey: ["applications"], queryFn: api.applications });
  const [picks, setPicks] = useState<string[]>(loadPicks);
  useEffect(() => writeJson(PICKS_KEY, picks), [picks]);

  const titleOf = (id: number) => apps.data?.find((a) => a.posting_id === id)?.posting.title ?? `Job #${id}`;
  const items = gaps.data?.items ?? [];
  const picked = items.filter((g) => picks.includes(g.skill));
  const togglePick = (skill: string) => setPicks((p) => (p.includes(skill) ? p.filter((s) => s !== skill) : [...p, skill]));

  return (
    <Card>
      <SectionTitle icon="briefcase" tile={TILE.gaps}>Skill gaps</SectionTitle>
      <p className="mb-2 text-sm text-ink-muted">From your saved jobs. Tick what to learn.</p>
      {gaps.isPending && <Loading label="Comparing with your saved jobs…" />}
      <ErrorBox error={gaps.error} onRetry={() => void gaps.refetch()} />
      {gaps.data && items.length === 0 && (
        <p className="text-sm text-ink-muted">
          {gaps.data.posting_ids.length === 0
            ? "Save some jobs from the Radar to see which skills they share."
            : "No gaps: your confirmed facts cover every skill your saved jobs ask for."}
        </p>
      )}
      {items.length > 0 && (
        <>
          <p role="status" className="mb-2 text-sm font-medium">
            {picked.length === 0 ? "Nothing picked yet." : `You picked ${picked.length}: ${picked.map((g) => g.skill).join(", ")}.`}
          </p>
          <ul className="flex flex-col divide-y divide-line">
            {items.map((g) => (
              <li key={g.skill} className="py-2">
                <label className="flex items-start gap-2">
                  <input
                    type="checkbox"
                    className="mt-0.5"
                    checked={picks.includes(g.skill)}
                    onChange={() => togglePick(g.skill)}
                  />
                  <span className="flex min-w-0 flex-col">
                    <span className="font-semibold">{g.skill}</span>
                    <span className="text-sm text-ink-muted">
                      {g.job_count} {g.job_count === 1 ? "job" : "jobs"} · {g.required_count} required
                    </span>
                    <span className="text-sm break-words text-ink-muted">{g.posting_ids.map(titleOf).join(" · ")}</span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}
