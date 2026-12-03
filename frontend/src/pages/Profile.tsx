/**
 * Profile: CV upload (facts come back unconfirmed), fact review (confirm / edit / remove),
 * preferences (which constraints are hard), and skill gaps across the user's saved jobs.
 * Only confirmed, unexpired facts are used for matching.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { Fact, Preferences, WorkMode } from "../api/types";
import { Button, Card, ErrorBox, Field, Loading, PageTitle, inputClass } from "../components/ui";

const HARD_GATES = ["location", "work_mode", "education", "licence", "language", "authorization"];
const MODES: WorkMode[] = ["onsite", "hybrid", "remote"];

export function Profile() {
  const profile = useQuery({ queryKey: ["profile"], queryFn: api.profile });
  return (
    <>
      <PageTitle title="Profile" subtitle="Only facts you confirm are used for matching." />
      {profile.isPending && <Loading />}
      <ErrorBox error={profile.error} />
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

function CvUpload() {
  const qc = useQueryClient();
  const upload = useMutation({
    mutationFn: api.uploadCv,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["profile"] }),
  });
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
          type="file"
          accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          onChange={(e) => e.target.files?.[0] && upload.mutate(e.target.files[0])}
          disabled={upload.isPending}
        />
      </label>
      {upload.isPending && <Loading label="Reading your CV…" />}
      <ErrorBox error={upload.error} />
      {upload.data && (
        <p role="status" className="mt-2 text-sm">
          <span aria-hidden>✓ </span>Found {upload.data.facts.length} facts to review below. Removed before AI:{" "}
          {Object.entries(upload.data.redactions)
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
          <ul className="flex flex-col">{pending.map((f) => <FactRow key={f.id} fact={f} />)}</ul>
        </>
      )}
      <h3 className="mt-4 font-semibold">
        <span aria-hidden>✓ </span>Confirmed ({confirmed.length})
      </h3>
      {confirmed.length === 0 ? (
        <p className="text-sm text-ink-muted">No confirmed facts yet.</p>
      ) : (
        <ul className="flex flex-col">{confirmed.map((f) => <FactRow key={f.id} fact={f} />)}</ul>
      )}
      <AddFact />
    </Card>
  );
}

function FactRow({ fact }: { fact: Fact }) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(fact.value);
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["profile"] });
    qc.invalidateQueries({ queryKey: ["feed"] });
  };
  const patch = useMutation({
    mutationFn: (body: Parameters<typeof api.patchFact>[1]) => api.patchFact(fact.id, body),
    onSuccess: () => {
      setEditing(false);
      invalidate();
    },
  });
  const remove = useMutation({ mutationFn: () => api.deleteFact(fact.id), onSuccess: invalidate });
  const expired = fact.valid_until && new Date(fact.valid_until) < new Date();

  return (
    <li className="flex flex-col gap-1 border-b border-line py-2 last:border-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-full border border-line px-2 py-0.5 text-xs">{fact.kind}</span>
        {editing ? (
          <input className={inputClass} value={value} onChange={(e) => setValue(e.target.value)} aria-label="Fact value" />
        ) : (
          <span className="font-semibold">{fact.value}</span>
        )}
        {fact.years != null && <span className="text-sm text-ink-muted">{fact.years} yrs</span>}
        {expired && <span className="text-xs text-blocked">⊘ expired {fact.valid_until}</span>}
      </div>
      {fact.evidence_quote && <blockquote className="border-l-4 border-line pl-2 text-sm italic text-ink-muted">“{fact.evidence_quote}”</blockquote>}
      <div className="flex flex-wrap gap-2">
        {!fact.confirmed && (
          <Button onClick={() => patch.mutate({ confirmed: true })} disabled={patch.isPending}>
            Confirm
          </Button>
        )}
        {editing ? (
          <Button onClick={() => patch.mutate({ value, confirmed: true })} disabled={patch.isPending}>
            Save
          </Button>
        ) : (
          <Button variant="ghost" onClick={() => setEditing(true)}>
            Edit
          </Button>
        )}
        <Button variant="danger" onClick={() => remove.mutate()} disabled={remove.isPending} aria-label={`Remove ${fact.value}`}>
          Remove
        </Button>
      </div>
      <ErrorBox error={patch.error ?? remove.error} />
    </li>
  );
}

function AddFact() {
  const qc = useQueryClient();
  const [kind, setKind] = useState("skill");
  const [value, setValue] = useState("");
  const add = useMutation({
    mutationFn: () => api.updateProfile({ new_facts: [{ kind, value }] }),
    onSuccess: () => {
      setValue("");
      qc.invalidateQueries({ queryKey: ["profile"] });
    },
  });
  return (
    <form
      className="mt-4 flex flex-wrap items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) add.mutate();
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
      qc.invalidateQueries({ queryKey: ["profile"] });
      qc.invalidateQueries({ queryKey: ["feed"] });
    },
  });
  const toggle = <V,>(list: V[], v: V) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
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
        <fieldset className="flex flex-col gap-1 text-sm">
          <legend className="font-semibold">Hard constraints (a fail hides the job)</legend>
          {HARD_GATES.map((g) => (
            <label key={g} className="flex items-center gap-2">
              <input type="checkbox" checked={hard.includes(g)} onChange={() => setHard(toggle(hard, g))} />
              {g.replace("_", " ")}
            </label>
          ))}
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
            Save preferences
          </Button>
          {save.isSuccess && (
            <span role="status" className="ml-2 text-sm">
              ✓ Saved
            </span>
          )}
          <ErrorBox error={save.error} />
        </div>
      </form>
    </Card>
  );
}

function SkillGaps() {
  const gaps = useQuery({ queryKey: ["skill-gaps"], queryFn: () => api.skillGaps() });
  return (
    <Card>
      <h2 className="mb-2 text-lg font-semibold">Skill gaps across your saved jobs</h2>
      {gaps.isPending && <Loading />}
      <ErrorBox error={gaps.error} />
      {gaps.data && gaps.data.items.length === 0 && <p className="text-sm text-ink-muted">Save some jobs to see which skills they share.</p>}
      {gaps.data && gaps.data.items.length > 0 && (
        <table className="w-full text-left text-sm">
          <caption className="sr-only">Skills missing from your profile, by number of saved jobs asking for them</caption>
          <thead>
            <tr className="border-b border-line">
              <th className="py-1">Skill</th>
              <th className="py-1">Jobs</th>
              <th className="py-1">Required</th>
              <th className="py-1">Nice to have</th>
            </tr>
          </thead>
          <tbody>
            {gaps.data.items.map((g) => (
              <tr key={g.skill} className="border-b border-line last:border-0">
                <td className="py-1">{g.skill}</td>
                <td className="py-1">{g.job_count}</td>
                <td className="py-1">{g.required_count}</td>
                <td className="py-1">{g.nice_count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}
