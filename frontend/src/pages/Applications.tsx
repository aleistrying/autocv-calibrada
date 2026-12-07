/**
 * Applications tracker: upcoming deadlines first, then every job grouped by status. The status menu
 * only offers the moves the server allows (backend/app/services/applications.py TRANSITIONS); the
 * server still validates, and a refused move (409) is shown next to the row.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Application, AppStatus } from "../api/types";
import { Icon } from "../components/Icon";
import { useJobDrawer } from "../components/JobDrawer";
import { useToast } from "../components/toast";
import { Button, Card, ErrorBox, Loading, PageTitle, inputClass } from "../components/ui";
import { formatDate, placeLine } from "../format";

const STATUSES: AppStatus[] = ["saved", "applied", "interview", "offer", "rejected", "withdrawn"];
const LABELS: Record<AppStatus, string> = {
  saved: "Saved",
  applied: "Applied",
  interview: "Interview",
  offer: "Offer",
  rejected: "Rejected",
  withdrawn: "Withdrawn",
};
/** Keep in step with TRANSITIONS in backend/app/services/applications.py. */
const NEXT: Record<AppStatus, AppStatus[]> = {
  saved: ["applied", "withdrawn"],
  applied: ["interview", "rejected", "withdrawn"],
  interview: ["offer", "rejected", "withdrawn"],
  offer: ["withdrawn"],
  rejected: ["saved"],
  withdrawn: ["saved"],
};
/** Statuses where a deadline still matters. */
const OPEN: AppStatus[] = ["saved", "applied", "interview", "offer"];
const DAY_MS = 24 * 60 * 60 * 1000;
type PatchBody = Parameters<typeof api.patchApplication>[1];

/** "YYYY-MM-DD" in local time, for a date input. */
function toDateInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** The user's own deadline wins over the posting's closing date. */
const deadlineOf = (a: Application) => a.deadline ?? a.posting.deadline;

function daysLeft(iso: string, now = new Date()): number {
  const end = new Date(iso);
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const startOfEnd = new Date(end.getFullYear(), end.getMonth(), end.getDate()).getTime();
  return Math.round((startOfEnd - startOfToday) / DAY_MS);
}

/** "Closes in 3 days (Dec 8, 2026)" with an icon, always words too, never colour alone. */
function DeadlineText({ iso }: { iso: string }) {
  const left = daysLeft(iso);
  const date = formatDate(iso);
  const cls = "inline-flex items-center gap-1";
  if (left < 0)
    return (
      <span className={`${cls} text-bad`}>
        <Icon name="ban" size={14} />
        Closed {date}
      </span>
    );
  if (left <= 7)
    return (
      <span className={`${cls} font-semibold text-warn`}>
        <Icon name="clock" size={14} />
        {left === 0 ? `Closes today (${date})` : `Closes in ${left} ${left === 1 ? "day" : "days"} (${date})`}
      </span>
    );
  return (
    <span className={cls}>
      <Icon name="calendar" size={14} />
      Closes {date}
    </span>
  );
}

export function Applications() {
  const apps = useQuery({ queryKey: ["applications"], queryFn: api.applications });
  return (
    <>
      {/* No subtitle: "Saved and applied jobs" only repeated what the title and the group headings say. */}
      <PageTitle title="Applications" />
      {apps.isPending && <Loading label="Loading your applications…" />}
      <ErrorBox error={apps.error} onRetry={() => void apps.refetch()} />
      {apps.data && apps.data.length === 0 && (
        <Card>
          {/* "Radar" is a link so the empty page has a way forward (the text is unchanged: the auto-demo reads it). */}
          <p>
            Nothing tracked yet. Save a job from the{" "}
            <Link to="/" className="font-semibold underline underline-offset-4">
              Radar
            </Link>{" "}
            to start.
          </p>
        </Card>
      )}
      {apps.data && apps.data.length > 0 && <Deadlines apps={apps.data} />}
      {apps.data &&
        STATUSES.map((status) => {
          const group = apps.data.filter((a) => a.status === status);
          if (group.length === 0) return null;
          return (
            <section key={status} className="mb-6" aria-labelledby={`h-${status}`}>
              <h2 id={`h-${status}`} className="mb-2 text-lg font-semibold">
                {LABELS[status]} ({group.length})
              </h2>
              <ul className="flex flex-col gap-3">
                {group.map((a) => (
                  <ApplicationRow key={a.id} app={a} />
                ))}
              </ul>
            </section>
          );
        })}
    </>
  );
}

function Deadlines({ apps }: { apps: Application[] }) {
  const { open } = useJobDrawer();
  const upcoming = apps
    .filter((a) => OPEN.includes(a.status))
    .flatMap((a) => {
      const iso = deadlineOf(a);
      return iso && daysLeft(iso) >= 0 ? [{ app: a, iso }] : [];
    })
    .sort((x, y) => new Date(x.iso).getTime() - new Date(y.iso).getTime());

  return (
    <section className="mb-6" aria-labelledby="h-deadlines">
      <Card>
        <h2 id="h-deadlines" className="mb-2 text-lg font-semibold">
          Coming deadlines
        </h2>
        {upcoming.length === 0 ? (
          <p className="text-sm text-ink-muted">No open deadlines. Postings without a closing date are not listed here.</p>
        ) : (
          <ul className="flex flex-col gap-1 text-sm">
            {upcoming.map(({ app, iso }) => (
              <li key={app.id} className="flex flex-wrap items-baseline gap-x-2">
                <DeadlineText iso={iso} />
                <span aria-hidden>·</span>
                <button type="button" className="min-h-6 text-left underline underline-offset-4" onClick={() => open(app.posting_id)}>
                  {app.posting.title}
                </button>
                <span className="text-ink-muted">({LABELS[app.status]})</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </section>
  );
}

function ApplicationRow({ app }: { app: Application }) {
  const qc = useQueryClient();
  const { open } = useJobDrawer();
  const [notes, setNotes] = useState(app.notes);
  const [date, setDate] = useState(toDateInput(app.deadline));
  const toast = useToast();
  const patch = useMutation({
    mutationFn: (body: PatchBody) => api.patchApplication(app.id, body),
    onSuccess: (_, body) => {
      toast(body.status ? `Moved to ${LABELS[body.status]}` : "Changes saved");
      qc.invalidateQueries({ queryKey: ["skill-gaps"] });
      return qc.invalidateQueries({ queryKey: ["applications"] });
    },
  });
  const deadline = deadlineOf(app);
  const dateChanged = date !== "" && date !== toDateInput(app.deadline);
  const saveChanges = () =>
    patch.mutate({
      ...(notes !== app.notes ? { notes } : {}),
      // End of the chosen day in the user's time zone.
      ...(dateChanged ? { deadline: new Date(`${date}T23:59:00`).toISOString() } : {}),
    });
  const lastMove = app.events.at(-1);
  // Collapsed by default: title, company, deadline, last move and the status menu. Notes and your own
  // deadline open with "Details", so a long list reads as a list.
  const [expanded, setExpanded] = useState(false);
  const detailsId = `app-details-${app.id}`;

  return (
    <li data-testid={`application-${app.id}`} data-open={expanded || undefined}>
      <Card className="flex flex-col gap-2">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <button type="button" className="min-h-6 text-left text-lg font-semibold underline underline-offset-4" onClick={() => open(app.posting_id)}>
              {app.posting.title}
            </button>
            <p className="text-sm text-ink-muted">
              {app.posting.company} · {placeLine(app.posting)}
            </p>
            <p className="text-sm">{deadline ? <DeadlineText iso={deadline} /> : <span className="text-ink-muted">No deadline given</span>}</p>
            <p className="text-xs text-ink-muted">
              {lastMove ? `${LABELS[lastMove.to_status as AppStatus] ?? lastMove.to_status} on ${formatDate(lastMove.at)}` : `Updated ${formatDate(app.updated_at)}`}
            </p>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <span>Status</span>
            <select
              className={inputClass}
              value={app.status}
              disabled={patch.isPending}
              onChange={(e) => patch.mutate({ status: e.target.value as AppStatus })}
              aria-label={`Status for ${app.posting.title}`}
            >
              <option value={app.status}>{LABELS[app.status]}</option>
              {NEXT[app.status].map((s) => (
                <option key={s} value={s}>
                  {s === "saved" ? "Back to saved" : `Mark ${LABELS[s].toLowerCase()}`}
                </option>
              ))}
            </select>
          </label>
        </div>
        <button
          type="button"
          className="inline-flex min-h-8 items-center gap-1 self-start rounded px-1 text-sm font-medium text-ink-muted hover:bg-sunken hover:text-ink"
          aria-expanded={expanded}
          aria-controls={detailsId}
          onClick={() => setExpanded((o) => !o)}
          data-testid="application-toggle"
        >
          <Icon name="chevronRight" size={16} className={`transition-transform duration-[var(--dur-2)] ${expanded ? "rotate-90" : ""}`} />
          {expanded ? "Hide details" : app.notes ? "Details · has notes" : "Details"}
        </button>
        {expanded && (
          <div id={detailsId} className="anim-rise flex flex-col gap-2">
            <div className="flex flex-col gap-2 sm:flex-row">
              <label className="flex flex-1 flex-col gap-1 text-sm">
                <span>Notes</span>
                <textarea className={inputClass} rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
              </label>
              <label className="flex flex-col gap-1 text-sm">
                <span>Your deadline</span>
                <input
                  type="date"
                  className={inputClass}
                  value={date}
                  onChange={(e) => setDate(e.target.value)}
                  aria-label={`Your deadline for ${app.posting.title}`}
                />
              </label>
            </div>
            <div>
              <Button onClick={saveChanges} disabled={(notes === app.notes && !dateChanged) || patch.isPending}>
                Save changes
              </Button>
            </div>
          </div>
        )}
        <ErrorBox error={patch.error} />
      </Card>
    </li>
  );
}
