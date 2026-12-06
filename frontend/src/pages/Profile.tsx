/**
 * Profile: CV upload (facts come back unconfirmed), fact review (confirm / edit / remove),
 * preferences (which of the user's own wishes are hard or nice to have), and skill gaps across the
 * user's saved jobs. Only confirmed, unexpired facts are used for matching.
 * Layout: facts are the main column (pending first); CV, preferences and gaps sit in a side column.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { Fact, Preferences, WorkMode } from "../api/types";
import { Icon } from "../components/Icon";
import { useToast } from "../components/toast";
import { Button, Card, ErrorBox, Field, Loading, PageTitle, Pill, SectionTitle, inputClass } from "../components/ui";

const MODES: WorkMode[] = ["onsite", "hybrid", "remote"];
const MODE_LABELS: Record<string, string> = { onsite: "On-site", hybrid: "Hybrid", remote: "Remote" };
const MAX_CV_BYTES = 10 * 1024 * 1024;
const CV_EXTENSIONS = [".pdf", ".docx"];
/** The only wishes the matcher lets the user choose as hard (ml/gates.py). Job requirements such as
 * education or licences always gate, so they are not offered as toggles. */
const USER_GATES = [
  { key: "location", label: "Location (your cities)" },
  { key: "work_mode", label: "Work mode" },
];
const PICKS_KEY = "autocv.skillPicks";
const FACT_KINDS = ["skill", "education", "experience", "domain", "language", "authorization", "licence"];

export function Profile() {
  const profile = useQuery({ queryKey: ["profile"], queryFn: api.profile });
  const facts = profile.data?.facts ?? [];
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
        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <FactsSection facts={profile.data.facts} />
          <div className="flex flex-col gap-4">
            <CvUpload />
            <PreferencesForm key={profile.data.preferences.updated_at ?? "p"} prefs={profile.data.preferences} />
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
      <SectionTitle icon="upload">Upload CV</SectionTitle>
      <label className="flex flex-col gap-1 text-sm">
        <span className="font-semibold">CV file</span>
        <input
          key={inputKey}
          type="file"
          className="max-w-full text-sm file:mr-3 file:min-h-10 file:cursor-pointer file:rounded-lg file:border file:border-line file:bg-card file:px-4 file:font-semibold file:text-ink hover:file:bg-sunken"
          accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          onChange={(e) => e.target.files?.[0] && send(e.target.files[0])}
          disabled={upload.isPending}
        />
      </label>
      <p className="mt-2 flex items-start gap-2 text-sm text-ink-muted">
        <Icon name="shield" size={16} className="mt-0.5" />
        PDF or DOCX, 10 MB. Contact details are removed before AI.
      </p>
      {upload.isPending && <Loading label={`Reading your CV… ${seconds} s`} />}
      {problem && (
        <p role="alert" className="mt-2 flex items-center gap-2 text-sm text-bad">
          <Icon name="alert" size={16} />
          {problem}
        </p>
      )}
      <ErrorBox error={upload.error} onRetry={upload.variables ? () => upload.mutate(upload.variables) : undefined} />
      {upload.data && (
        <p role="status" className="mt-2 flex items-start gap-2 text-sm">
          <Icon name="circleCheck" size={16} className="mt-0.5 text-ok" />
          <span>
            Read {upload.data.document.filename}: {upload.data.facts.length} facts to review. Removed before AI:{" "}
            {Object.entries(upload.data.redactions)
              .filter(([, v]) => v > 0)
              .map(([k, v]) => `${v} ${k}`)
              .join(", ") || "nothing"}
            .
          </span>
        </p>
      )}
    </Card>
  );
}

function FactsSection({ facts }: { facts: Fact[] }) {
  const pending = facts.filter((f) => !f.confirmed);
  const confirmed = facts.filter((f) => f.confirmed);
  return (
    <Card className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">Your facts</h2>
        <AddFact />
      </div>
      {pending.length > 0 && (
        <section aria-labelledby="pending-heading" className="rounded-xl bg-warn-bg p-3" data-testid="pending-facts">
          <h3 id="pending-heading" className="mb-1 flex items-center gap-2 font-semibold text-warn">
            <Icon name="help" size={18} />
            Needs your answer ({pending.length})
          </h3>
          <p className="mb-2 text-sm text-ink-muted">Check the quote, then confirm.</p>
          <ul className="grid grid-cols-1 gap-2 xl:grid-cols-2">
            {pending.map((f) => (
              <FactRow key={f.id} fact={f} />
            ))}
          </ul>
        </section>
      )}
      <section aria-labelledby="confirmed-heading">
        <h3 id="confirmed-heading" className="mb-2 flex items-center gap-2 font-semibold">
          <Icon name="circleCheck" size={18} className="text-ok" />
          Confirmed ({confirmed.length})
        </h3>
        {confirmed.length === 0 ? (
          <p className="text-sm text-ink-muted">None yet. Upload your CV or add a fact.</p>
        ) : (
          <ul className="grid grid-cols-1 gap-2 xl:grid-cols-2">
            {confirmed.map((f) => (
              <FactRow key={f.id} fact={f} />
            ))}
          </ul>
        )}
      </section>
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
    <li className="flex flex-col gap-1 rounded-lg border border-line bg-card p-3" data-testid="fact-row" data-fact-id={fact.id}>
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold uppercase tracking-wide text-ink-muted">{fact.kind}</p>
          {editing ? (
            <input
              className={`${inputClass} mt-1 w-full`}
              value={value}
              onChange={(e) => setValue(e.target.value)}
              onKeyDown={(e) => e.key === "Escape" && cancel()}
              aria-label={`New value for ${fact.value}`}
              autoFocus
            />
          ) : (
            <p className="flex flex-wrap items-baseline gap-x-2">
              <span className="text-base font-semibold">{fact.value}</span>
              {/* Singular for one year ("1 yr", not "1 yrs"). */}
              {fact.years != null && (
                <span className="text-sm text-ink-muted">
                  {fact.years} {fact.years === 1 ? "yr" : "yrs"}
                </span>
              )}
            </p>
          )}
        </div>
        {!editing && (
          <div className="flex shrink-0 gap-1">
            {!fact.confirmed && (
              <Button size="sm" onClick={() => patch.mutate({ confirmed: true })} disabled={busy} aria-label={`Confirm ${fact.value}`}>
                <Icon name="check" size={16} />
                Confirm
              </Button>
            )}
            <Button
              variant="ghost"
              size="icon"
              className="h-9 w-9"
              onClick={() => setEditing(true)}
              aria-label={`Edit ${fact.value}`}
              title="Edit"
            >
              <Icon name="pencil" size={16} />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              className="h-9 w-9 text-bad hover:bg-bad-bg"
              onClick={() => remove.mutate()}
              disabled={busy}
              aria-label={`Remove ${fact.value}`}
              title="Remove"
            >
              <Icon name="trash" size={16} />
            </Button>
          </div>
        )}
      </div>
      {expired && (
        <Pill tone="bad" icon="ban" className="self-start">
          Expired {fact.valid_until}
        </Pill>
      )}
      {fact.evidence_quote ? (
        <p className="text-sm text-ink-muted italic">
          <span className="sr-only">From your CV: </span>“{fact.evidence_quote}”
        </p>
      ) : (
        <p className="text-sm text-ink-muted">{fact.source === "user" ? "Added by you" : "No quote from your CV"}</p>
      )}
      {editing && (
        <div className="flex gap-2">
          <Button size="sm" onClick={() => patch.mutate({ value: value.trim(), confirmed: true })} disabled={busy || !value.trim()}>
            Save
          </Button>
          <Button size="sm" variant="ghost" onClick={cancel}>
            Cancel
          </Button>
        </div>
      )}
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
      className="flex flex-wrap items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) add.mutate({ kind, value: value.trim() });
      }}
      data-testid="add-fact"
    >
      <select className={inputClass} value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Kind">
        {FACT_KINDS.map((k) => (
          <option key={k}>{k}</option>
        ))}
      </select>
      {/* On phones the text box takes its own full-width first row (kind + Add sit below it); squeezed
          next to the select it shrank to ~60 px and cut off its own placeholder. From sm up it sits inline. */}
      <input
        className={`${inputClass} order-first basis-full sm:order-none sm:basis-auto sm:w-44 sm:flex-none`}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        aria-label="Add a fact"
        placeholder="Add a fact"
      />
      <Button type="submit" disabled={!value.trim() || add.isPending}>
        <Icon name="plus" size={16} />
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
      <SectionTitle icon="sliders">Preferences</SectionTitle>
      <form onSubmit={submit} className="grid grid-cols-1 gap-3">
        <Field label="Target titles" hint="Comma separated">
          <input className={inputClass} value={titles} onChange={(e) => setTitles(e.target.value)} />
        </Field>
        <Field label="Cities" hint="e.g. Ottawa, Toronto">
          <input className={inputClass} value={locations} onChange={(e) => setLocations(e.target.value)} />
        </Field>
        <fieldset className="flex flex-col gap-1 text-sm">
          <legend className="mb-1 font-semibold">Work mode</legend>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {MODES.map((m) => (
              <label key={m} className="flex min-h-8 items-center gap-2">
                <input type="checkbox" checked={modes.includes(m)} onChange={() => setModes(toggle(modes, m))} />
                {MODE_LABELS[m]}
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset className="flex flex-col gap-2 text-sm">
          <legend className="mb-1 font-semibold">How strict?</legend>
          {USER_GATES.map((g) => (
            <div key={g.key} role="radiogroup" aria-label={g.label} className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="w-full text-ink-muted">{g.label}</span>
              <label className="flex min-h-8 items-center gap-1">
                <input type="radio" name={`gate-${g.key}`} checked={hard.includes(g.key)} onChange={() => setGate(g.key, true)} />
                Must match
              </label>
              <label className="flex min-h-8 items-center gap-1">
                <input type="radio" name={`gate-${g.key}`} checked={!hard.includes(g.key)} onChange={() => setGate(g.key, false)} />
                Nice to have
              </label>
            </div>
          ))}
          <p className="text-ink-muted">Must match hides jobs that fail it.</p>
        </fieldset>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Min salary (CAD/yr)">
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
          <Field label="Jobs per day">
            <input className={inputClass} type="number" min={1} max={50} value={cap} onChange={(e) => setCap(Number(e.target.value))} />
          </Field>
          <Field label="Posted within (days)">
            <input className={inputClass} type="number" min={1} max={365} value={days} onChange={(e) => setDays(Number(e.target.value))} />
          </Field>
        </div>
        <div>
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
      <SectionTitle icon="briefcase">Skill gaps</SectionTitle>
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
