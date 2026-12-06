/**
 * Profile: CV upload (facts come back unconfirmed), fact review (confirm / edit / remove),
 * preferences (which of the user's own wishes are hard or nice to have), and skill gaps across the
 * user's saved jobs. Only confirmed, unexpired facts are used for matching.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { Fact, Preferences, WorkMode } from "../api/types";
import { useToast } from "../components/toast";
import { Button, Card, ErrorBox, Field, Loading, PageTitle, inputClass } from "../components/ui";

const MODES: WorkMode[] = ["onsite", "hybrid", "remote"];
const MAX_CV_BYTES = 10 * 1024 * 1024;
const CV_EXTENSIONS = [".pdf", ".docx"];
/** The only wishes the matcher lets the user choose as hard (ml/gates.py). Job requirements such as
 * education or licences always gate, so they are not offered as toggles. */
const USER_GATES = [
  { key: "location", label: "Location (your cities)" },
  { key: "work_mode", label: "Work mode" },
];
const PICKS_KEY = "autocv.skillPicks";

export function Profile() {
  const profile = useQuery({ queryKey: ["profile"], queryFn: api.profile });
  return (
    <>
      <PageTitle title="Profile" subtitle="Only facts you confirm are used for matching." />
      {profile.isPending && <Loading label="Loading your profile…" />}
      <ErrorBox error={profile.error} onRetry={() => void profile.refetch()} />
      {profile.data && (
        <div className="flex flex-col gap-6">
          <CvUpload />
          <FactsSection facts={profile.data.facts} />
          <PreferencesForm key={profile.data.preferences.updated_at ?? "p"} prefs={profile.data.preferences} />
          <SkillGaps />
        </div>
      )}
    </>
  );
}

/** Refresh everything that depends on the user's facts. */
function useInvalidateFacts() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["profile"] });
    qc.invalidateQueries({ queryKey: ["feed"] });
    qc.invalidateQueries({ queryKey: ["skill-gaps"] });
  };
}

/** Plain-words reason a file cannot be uploaded, or null when it looks fine. */
function checkCv(file: File): string | null {
  const name = file.name.toLowerCase();
  if (!CV_EXTENSIONS.some((ext) => name.endsWith(ext))) return "Please choose a PDF or DOCX file.";
  if (file.size === 0) return "That file is empty.";
  if (file.size > MAX_CV_BYTES) return "That file is larger than 10 MB.";
  return null;
}

function CvUpload() {
  const invalidate = useInvalidateFacts();
  const [problem, setProblem] = useState<string | null>(null);
  const [inputKey, setInputKey] = useState(0);
  const [seconds, setSeconds] = useState(0);
  const upload = useMutation({ mutationFn: api.uploadCv, onSuccess: invalidate });

  // Show the real elapsed time while the server reads the CV (no fake percentages).
  useEffect(() => {
    if (!upload.isPending) return;
    setSeconds(0);
    const timer = window.setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => window.clearInterval(timer);
  }, [upload.isPending]);

  const send = (file: File) => {
    const reason = checkCv(file);
    setProblem(reason);
    if (reason) upload.reset();
    else upload.mutate(file);
    setInputKey((k) => k + 1); // lets the same file be chosen again
  };

  return (
    <Card>
      <h2 className="mb-2 text-lg font-semibold">Upload your CV</h2>
      <p className="mb-2 text-sm text-ink-muted">
        PDF or DOCX, up to 10 MB and 20 pages. Emails, phone numbers and street addresses are removed before any AI
        model reads it.
      </p>
      <label className="flex flex-col gap-1 text-sm">
        <span className="font-semibold">CV file</span>
        <input
          key={inputKey}
          type="file"
          className="max-w-full file:mr-3 file:min-h-11 file:cursor-pointer file:rounded-lg file:border file:border-line file:bg-surface file:px-4 file:font-semibold file:text-ink hover:file:bg-bg"
          accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          onChange={(e) => e.target.files?.[0] && send(e.target.files[0])}
          disabled={upload.isPending}
        />
      </label>
      {upload.isPending && <Loading label={`Uploading and reading your CV… ${seconds} s`} />}
      {problem && (
        <p role="alert" className="mt-2 text-sm text-danger">
          <span aria-hidden>⚠ </span>
          {problem}
        </p>
      )}
      <ErrorBox error={upload.error} onRetry={upload.variables ? () => upload.mutate(upload.variables) : undefined} />
      {upload.data && (
        <p role="status" className="mt-2 text-sm">
          <span aria-hidden>✓ </span>Read {upload.data.document.filename}. Found {upload.data.facts.length} facts to
          review below. Removed before AI:{" "}
          {Object.entries(upload.data.redactions)
            .filter(([, v]) => v > 0)
            .map(([k, v]) => `${v} ${k}`)
            .join(", ") || "nothing"}
          .
        </p>
      )}
    </Card>
  );
}

function FactsSection({ facts }: { facts: Fact[] }) {
  const pending = facts.filter((f) => !f.confirmed);
  const confirmed = facts.filter((f) => f.confirmed);
  return (
    <Card>
      <h2 className="mb-2 text-lg font-semibold">Your facts</h2>
      {pending.length > 0 && (
        <>
          <h3 className="mt-2 font-semibold">
            <span aria-hidden>? </span>Needs your answer ({pending.length})
          </h3>
          <p className="text-sm text-ink-muted">Read each quote from your CV, then confirm, fix or remove the fact.</p>
          <ul className="flex flex-col">{pending.map((f) => <FactRow key={f.id} fact={f} />)}</ul>
        </>
      )}
      <h3 className="mt-4 font-semibold">
        <span aria-hidden>✓ </span>Confirmed ({confirmed.length})
      </h3>
      {confirmed.length === 0 ? (
        <p className="text-sm text-ink-muted">No confirmed facts yet. Upload your CV or add a fact below.</p>
      ) : (
        <ul className="flex flex-col">{confirmed.map((f) => <FactRow key={f.id} fact={f} />)}</ul>
      )}
      <AddFact />
    </Card>
  );
}

function FactRow({ fact }: { fact: Fact }) {
  const invalidate = useInvalidateFacts();
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(fact.value);
  const patch = useMutation({
    mutationFn: (body: Parameters<typeof api.patchFact>[1]) => api.patchFact(fact.id, body),
    onSuccess: (_, body) => {
      setEditing(false);
      toast(body.value !== undefined ? `Saved “${body.value}”` : `Confirmed “${fact.value}”`);
      invalidate();
    },
  });
  const remove = useMutation({
    mutationFn: () => api.deleteFact(fact.id),
    onSuccess: () => {
      toast(`Removed “${fact.value}”`);
      invalidate();
    },
  });
  const expired = fact.valid_until && new Date(fact.valid_until) < new Date();
  const busy = patch.isPending || remove.isPending;
  const cancel = () => {
    setValue(fact.value);
    setEditing(false);
  };

  return (
    <li className="flex flex-col gap-1 border-b border-line py-2 last:border-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-full border border-line px-2 py-0.5 text-xs">{fact.kind}</span>
        {editing ? (
          <input
            className={inputClass}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && cancel()}
            aria-label={`New value for ${fact.value}`}
            autoFocus
          />
        ) : (
          <span className="font-semibold">{fact.value}</span>
        )}
        {fact.years != null && <span className="text-sm text-ink-muted">{fact.years} yrs</span>}
        {expired && <span className="text-xs text-blocked">⊘ expired {fact.valid_until}</span>}
      </div>
      {fact.evidence_quote ? (
        <blockquote className="border-l-4 border-line pl-2 text-sm italic text-ink-muted">
          <span className="sr-only">From your CV: </span>“{fact.evidence_quote}”
        </blockquote>
      ) : (
        <p className="text-xs text-ink-muted">{fact.source === "user" ? "Added by you" : "No quote from your CV"}</p>
      )}
      <div className="flex flex-wrap gap-2">
        {editing ? (
          <>
            <Button onClick={() => patch.mutate({ value: value.trim(), confirmed: true })} disabled={busy || !value.trim()}>
              Save
            </Button>
            <Button variant="ghost" onClick={cancel}>
              Cancel
            </Button>
          </>
        ) : (
          <>
            {!fact.confirmed && (
              <Button onClick={() => patch.mutate({ confirmed: true })} disabled={busy} aria-label={`Confirm ${fact.value}`}>
                Confirm
              </Button>
            )}
            <Button variant="ghost" onClick={() => setEditing(true)} aria-label={`Edit ${fact.value}`}>
              Edit
            </Button>
          </>
        )}
        <Button variant="danger" onClick={() => remove.mutate()} disabled={busy} aria-label={`Remove ${fact.value}`}>
          Remove
        </Button>
      </div>
      <ErrorBox error={patch.error ?? remove.error} />
    </li>
  );
}

function AddFact() {
  const invalidate = useInvalidateFacts();
  const toast = useToast();
  const [kind, setKind] = useState("skill");
  const [value, setValue] = useState("");
  const add = useMutation({
    mutationFn: (fact: { kind: string; value: string }) => api.updateProfile({ new_facts: [fact] }),
    onSuccess: (_, fact) => {
      toast(`Added “${fact.value}”`);
      setValue("");
      invalidate();
    },
  });
  return (
    <form
      className="mt-4 flex flex-wrap items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) add.mutate({ kind, value: value.trim() });
      }}
    >
      <Field label="Kind">
        <select className={inputClass} value={kind} onChange={(e) => setKind(e.target.value)}>
          {["skill", "education", "experience", "domain", "language", "authorization", "licence"].map((k) => (
            <option key={k}>{k}</option>
          ))}
        </select>
      </Field>
      <Field label="Add a fact">
        <input className={inputClass} value={value} onChange={(e) => setValue(e.target.value)} />
      </Field>
      <Button type="submit" disabled={!value.trim() || add.isPending}>
        Add
      </Button>
      <ErrorBox error={add.error} />
    </form>
  );
}

const split = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);

function PreferencesForm({ prefs }: { prefs: Preferences }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [titles, setTitles] = useState(prefs.target_titles.join(", "));
  const [locations, setLocations] = useState(prefs.locations.join(", "));
  const [modes, setModes] = useState<WorkMode[]>(prefs.work_modes);
  const [salary, setSalary] = useState(prefs.min_salary_cad?.toString() ?? "");
  const [education, setEducation] = useState(prefs.education_level ?? "");
  const [hard, setHard] = useState<string[]>(prefs.hard_constraints);
  const [cap, setCap] = useState(prefs.feed_cap);
  const [days, setDays] = useState(prefs.posted_within_days);

  const save = useMutation({
    mutationFn: () =>
      api.updateProfile({
        preferences: {
          target_titles: split(titles),
          locations: split(locations),
          work_modes: modes,
          min_salary_cad: salary ? Number(salary) : null,
          education_level: (education || null) as Preferences["education_level"],
          hard_constraints: hard,
          feed_cap: cap,
          posted_within_days: days,
        },
      }),
    onSuccess: () => {
      toast("Preferences saved. The Radar will use them.");
      qc.invalidateQueries({ queryKey: ["profile"] });
      qc.invalidateQueries({ queryKey: ["feed"] });
    },
  });
  const toggle = <V,>(list: V[], v: V) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const setGate = (key: string, isHard: boolean) =>
    setHard((list) => (isHard ? [...list.filter((x) => x !== key), key] : list.filter((x) => x !== key)));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };

  return (
    <Card>
      <h2 className="mb-2 text-lg font-semibold">Preferences</h2>
      <form onSubmit={submit} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Target titles" hint="Comma separated">
          <input className={inputClass} value={titles} onChange={(e) => setTitles(e.target.value)} />
        </Field>
        <Field label="Cities" hint="Comma separated, e.g. Ottawa, Toronto">
          <input className={inputClass} value={locations} onChange={(e) => setLocations(e.target.value)} />
        </Field>
        <fieldset className="flex flex-col gap-1 text-sm">
          <legend className="font-semibold">Work mode</legend>
          {MODES.map((m) => (
            <label key={m} className="flex items-center gap-2">
              <input type="checkbox" checked={modes.includes(m)} onChange={() => setModes(toggle(modes, m))} />
              {m}
            </label>
          ))}
        </fieldset>
        <fieldset className="flex flex-col gap-2 text-sm">
          <legend className="font-semibold">How strict?</legend>
          <p className="text-ink-muted">Must match: a job that fails is hidden. Nice to have: it stays, with a lower fit.</p>
          {USER_GATES.map((g) => (
            <div key={g.key} role="radiogroup" aria-label={g.label} className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="w-full">{g.label}</span>
              <label className="flex items-center gap-1">
                <input type="radio" name={`gate-${g.key}`} checked={hard.includes(g.key)} onChange={() => setGate(g.key, true)} />
                Must match
              </label>
              <label className="flex items-center gap-1">
                <input type="radio" name={`gate-${g.key}`} checked={!hard.includes(g.key)} onChange={() => setGate(g.key, false)} />
                Nice to have
              </label>
            </div>
          ))}
          <p className="text-xs text-ink-muted">Job requirements such as education, licences and languages always count.</p>
        </fieldset>
        <Field label="Minimum salary (CAD per year)">
          <input className={inputClass} type="number" min={0} value={salary} onChange={(e) => setSalary(e.target.value)} />
        </Field>
        <Field label="Highest education">
          <select className={inputClass} value={education} onChange={(e) => setEducation(e.target.value)}>
            <option value="">Not set</option>
            <option value="none">None</option>
            <option value="diploma">Diploma</option>
            <option value="bachelor">Bachelor</option>
            <option value="master">Master</option>
            <option value="phd">PhD</option>
          </select>
        </Field>
        <Field label="Jobs per day (feed cap)">
          <input className={inputClass} type="number" min={1} max={50} value={cap} onChange={(e) => setCap(Number(e.target.value))} />
        </Field>
        <Field label="Posted within (days)">
          <input className={inputClass} type="number" min={1} max={365} value={days} onChange={(e) => setDays(Number(e.target.value))} />
        </Field>
        <div className="sm:col-span-2">
          <Button variant="primary" type="submit" disabled={save.isPending}>
            {save.isPending ? "Saving…" : "Save preferences"}
          </Button>
          <ErrorBox error={save.error} onRetry={() => save.mutate()} />
        </div>
      </form>
    </Card>
  );
}

function loadPicks(): string[] {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(PICKS_KEY) ?? "[]");
    return Array.isArray(raw) ? raw.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

function SkillGaps() {
  const gaps = useQuery({ queryKey: ["skill-gaps"], queryFn: () => api.skillGaps() });
  // Job titles let each gap cite the saved jobs it came from.
  const apps = useQuery({ queryKey: ["applications"], queryFn: api.applications });
  const [picks, setPicks] = useState<string[]>(loadPicks);
  useEffect(() => localStorage.setItem(PICKS_KEY, JSON.stringify(picks)), [picks]);

  const titleOf = (id: number) => apps.data?.find((a) => a.posting_id === id)?.posting.title ?? `Job #${id}`;
  const items = gaps.data?.items ?? [];
  const picked = items.filter((g) => picks.includes(g.skill));
  const togglePick = (skill: string) => setPicks((p) => (p.includes(skill) ? p.filter((s) => s !== skill) : [...p, skill]));

  return (
    <Card>
      <h2 className="mb-1 text-lg font-semibold">Skill gaps across your saved jobs</h2>
      <p className="mb-2 text-sm text-ink-muted">
        Skills your saved jobs ask for that are not in your confirmed facts. Tick the ones you want to work on.
      </p>
      {gaps.isPending && <Loading label="Comparing your facts with your saved jobs…" />}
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
          <p role="status" className="mb-2 text-sm">
            {picked.length === 0 ? "Nothing picked yet." : `You picked ${picked.length}: ${picked.map((g) => g.skill).join(", ")}.`}
          </p>
          <ul className="flex flex-col">
            {items.map((g) => (
              <li key={g.skill} className="border-b border-line py-2 last:border-0">
                <label className="flex items-start gap-2">
                  <input type="checkbox" className="mt-1" checked={picks.includes(g.skill)} onChange={() => togglePick(g.skill)} />
                  <span className="flex min-w-0 flex-col">
                    <span className="font-semibold">{g.skill}</span>
                    <span className="text-sm text-ink-muted">
                      {g.job_count} {g.job_count === 1 ? "job" : "jobs"}: {g.required_count} required, {g.nice_count} nice to
                      have
                    </span>
                    <span className="text-sm break-words text-ink-muted">From: {g.posting_ids.map(titleOf).join(" · ")}</span>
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
