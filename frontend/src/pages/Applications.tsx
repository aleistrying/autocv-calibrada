/**
 * Applications tracker, grouped by status. Status changes go through PATCH, which validates the
 * transition on the server (an invalid move returns 409 and is shown as an error).
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import type { Application, AppStatus } from "../api/types";
import { useJobDrawer } from "../components/JobDrawer";
import { useToast } from "../components/toast";
import { Button, Card, ErrorBox, Loading, PageTitle, inputClass } from "../components/ui";
import { formatDate, placeLine } from "../format";

const STATUSES: AppStatus[] = ["saved", "applied", "interview", "offer", "rejected", "withdrawn"];

export function Applications() {
  const apps = useQuery({ queryKey: ["applications"], queryFn: api.applications });
  return (
    <>
      <PageTitle title="Applications" subtitle="Everything you saved or applied to, in one place." />
      {apps.isPending && <Loading />}
      <ErrorBox error={apps.error} onRetry={() => void apps.refetch()} />
      {apps.data && apps.data.length === 0 && (
        <Card>
          <p>Nothing tracked yet. Save a job from the Radar to start.</p>
        </Card>
      )}
      {apps.data &&
        STATUSES.map((status) => {
          const group = apps.data.filter((a) => a.status === status);
          if (group.length === 0) return null;
          return (
            <section key={status} className="mb-6" aria-labelledby={`h-${status}`}>
              <h2 id={`h-${status}`} className="mb-2 text-lg font-semibold capitalize">
                {status} ({group.length})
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

function ApplicationRow({ app }: { app: Application }) {
  const qc = useQueryClient();
  const { open } = useJobDrawer();
  const [notes, setNotes] = useState(app.notes);
  const toast = useToast();
  const patch = useMutation({
    mutationFn: (body: { status?: AppStatus; notes?: string }) => api.patchApplication(app.id, body),
    onSuccess: (_, body) => {
      toast(body.status ? `Status changed to ${body.status}` : "Notes saved");
      return qc.invalidateQueries({ queryKey: ["applications"] });
    },
  });
  return (
    <li>
      <Card className="flex flex-col gap-2" >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <button type="button" className="text-left font-semibold underline" onClick={() => open(app.posting_id)}>
              {app.posting.title}
            </button>
            <p className="text-sm text-ink-muted">
              {app.posting.company} · {placeLine(app.posting)} · updated {formatDate(app.updated_at)}
            </p>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <span>Status</span>
            <select
              className={inputClass}
              value={app.status}
              onChange={(e) => patch.mutate({ status: e.target.value as AppStatus })}
              aria-label={`Status for ${app.posting.title}`}
            >
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
        </div>
        <label className="flex flex-col gap-1 text-sm">
          <span>Notes</span>
          <textarea className={inputClass} rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </label>
        <div>
          <Button onClick={() => patch.mutate({ notes })} disabled={notes === app.notes || patch.isPending}>
            Save notes
          </Button>
        </div>
        <ErrorBox error={patch.error} />
      </Card>
    </li>
  );
}
