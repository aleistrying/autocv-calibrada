/**
 * Preferences onboarding (/welcome): one question per screen, every answer already filled in.
 *
 * Before the questions, a real user with no confirmed CV facts (or some still waiting) gets the CV step:
 * upload the CV, review and confirm what was read (the Profile page's own CvUpload and FactsSection), then the
 * questions open by themselves. The guess below is built from those confirmed facts. Editing (?edit=1) skips this step.
 *
 * Flow:   welcome ─┬─ "Guess for me" ─────────────────────────────► summary ─► Save
 *                  └─ "I'll choose" ─► work ► focus ► place ► pay ► pace ► degree ─┘
 * - Prefill: GET /v1/preferences/suggest (saved preferences first, then confirmed facts, then the jobs
 *   that use the user's skills), each with a one-line "why" that the screens show.
 * - "Change" on a summary row opens that one question and comes back to the summary.
 * - Profile's "Edit preferences" opens /welcome?edit=1: it starts on the summary with the SAVED values.
 * - Skip (or Cancel when editing) leaves without saving; Skip and Save both mark it seen (seen.ts).
 * - Motion: each step slides in from the side it comes from; reduced motion shows it at once
 *   (onboarding.css). Number keys 1-4 pick on the big-button screens.
 * The welcome screen carries the two trust notes: fit is not a hiring probability, and only
 * confirmed facts are used.
 *
 * The page sits outside the main Layout (no nav), so a first-time user has one thing to do.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import type { DegreeStrictness, FitFocus, Preferences, PreferencesSuggest, WorkMode } from "../../api/types";
import { useAuth } from "../../auth";
import { Icon, type IconName } from "../../components/Icon";
import { CvUpload, FactsSection } from "../Profile";
import { useToast } from "../../components/toast";
import { Button, ErrorBox, Loading } from "../../components/ui";
import "./onboarding.css";
import { DEGREE, DEGREE_TITLE, FOCUS, MODES, money, RELOCATE, RELOCATE_TITLE, relocateLine, relocateMode, type Relocate } from "./choices";
import { markOnboardingSeen } from "../../lib/onboardingSeen";

const STEPS = ["welcome", "work", "focus", "place", "pay", "pace", "degree", "summary"] as const;
type Step = (typeof STEPS)[number];

interface Answers {
  titles: string[];
  focus: FitFocus;
  locations: string[];
  modes: WorkMode[];
  hard: string[];
  salary: number | null;
  cap: number;
  degree: DegreeStrictness;
  /** "Open to relocating?": no / anywhere in Canada / only to `relocateTo`. */
  relocate: Relocate;
  relocateTo: string[];
}

const PACE: { value: number; label: string; sub: string }[] = [
  { value: 5, label: "5 a day", sub: "A quick look." },
  { value: 10, label: "10 a day", sub: "A short list." },
  { value: 20, label: "20 a day", sub: "A wide net." },
];

// The suggest endpoint has no degree or relocation answer: the saved choices (default "strict", "no") are the prefill.
function fromSuggest(s: PreferencesSuggest, saved: Preferences): Answers {
  return {
    degree: saved.degree_strictness ?? "strict",
    relocate: relocateMode(saved.open_to_relocate, saved.relocate_to),
    relocateTo: saved.relocate_to ?? [],
    titles: s.target_titles.value,
    focus: s.fit_focus.value,
    locations: s.locations.value,
    modes: s.work_modes.value as WorkMode[],
    hard: s.hard_constraints.value,
    salary: s.min_salary_cad.value,
    cap: s.feed_cap.value ?? 10,
  };
}

function fromSaved(p: Preferences): Answers {
  return {
    degree: p.degree_strictness ?? "strict",
    relocate: relocateMode(p.open_to_relocate, p.relocate_to),
    relocateTo: p.relocate_to ?? [],
    titles: p.target_titles,
    focus: p.fit_focus ?? "skills",
    locations: p.locations,
    modes: p.work_modes,
    hard: p.hard_constraints,
    salary: p.min_salary_cad,
    cap: p.feed_cap,
  };
}

const toggle = <V,>(list: V[], v: V) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
const sameText = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

export function Onboarding() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const editing = params.get("edit") === "1";
  // Editing returns to where it was opened (Profile). Saving the first run goes to the Radar ("Save and see
  // jobs"); skipping it goes back to where the user was.
  const from = (location.state as { from?: string } | null)?.from ?? (editing ? "/profile" : "/");

  const profile = useQuery({ queryKey: ["profile"], queryFn: api.profile });
  const suggest = useQuery({ queryKey: ["preferences-suggest"], queryFn: api.suggestPreferences, staleTime: 0 });

  if (profile.error || suggest.error)
    return (
      <Shell>
        <ErrorBox
          error={profile.error ?? suggest.error}
          onRetry={() => {
            void profile.refetch();
            void suggest.refetch();
          }}
        />
      </Shell>
    );
  if (!profile.data || !suggest.data || !user)
    return (
      <Shell>
        <Loading label="Filling in your answers…" />
      </Shell>
    );
  const facts = profile.data.facts;
  const needsCv = !editing && !(facts.some((f) => f.confirmed) && !facts.some((f) => !f.confirmed));
  if (needsCv)
    return (
      <main className="mx-auto flex min-h-dvh max-w-2xl flex-col gap-4 px-4 py-6" data-testid="onboarding" data-step="cv">
        <h1 className="text-2xl font-semibold" tabIndex={-1}>Start with your CV</h1>
        <p className="text-ink-muted">Upload it, then confirm what we read. Your job preferences are guessed from it.</p>
        <CvUpload />
        <FactsSection facts={facts} />
        <div className="flex items-center justify-between gap-2">
          <span className="text-sm text-ink-muted">The questions start once every fact has an answer.</span>
          <Button variant="ghost" size="sm" onClick={() => { markOnboardingSeen(user.id); navigate(from, { replace: true }); }} data-testid="onboarding-skip">
            Skip
          </Button>
        </div>
      </main>
    );
  // The guess is read once when the questions open, so wait for the answers' refresh after the last confirm.
  if (!editing && suggest.isFetching)
    return (
      <Shell>
        <Loading label="Filling in your answers…" />
      </Shell>
    );
  return (
    <Wizard
      saved={profile.data.preferences}
      suggest={suggest.data}
      editing={editing}
      onLeave={(saved) => {
        markOnboardingSeen(user.id);
        navigate(saved && !editing ? "/" : from, { replace: true });
      }}
    />
  );
}

function Shell({ children }: { children: ReactNode }) {
  return <main className="mx-auto flex min-h-dvh max-w-xl flex-col justify-center px-4 py-6">{children}</main>;
}

function Wizard({
  saved,
  suggest,
  editing,
  onLeave,
}: {
  saved: Preferences;
  suggest: PreferencesSuggest;
  editing: boolean;
  onLeave: (saved: boolean) => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const [answers, setAnswers] = useState<Answers>(() => (editing ? fromSaved(saved) : fromSuggest(suggest, saved)));
  const [step, setStep] = useState<Step>(editing ? "summary" : "welcome");
  const [dir, setDir] = useState<"fwd" | "back">("fwd");
  // After "Change" on the summary, Next goes back to the summary instead of the next question.
  const [returnToSummary, setReturnToSummary] = useState(editing);
  // "Guess for me" jumps from the welcome screen straight to the summary, so Back there returns to the welcome
  // screen (where the user came from), not to the last question they never saw.
  const [guessed, setGuessed] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const index = STEPS.indexOf(step);

  const set = (patch: Partial<Answers>) => setAnswers((a) => ({ ...a, ...patch }));
  const go = (next: Step, direction: "fwd" | "back") => {
    setDir(direction);
    setStep(next);
  };
  const next = () => go(returnToSummary || step === "degree" ? "summary" : STEPS[index + 1], "fwd");
  const back = () => {
    if (step === "summary" && guessed) return go("welcome", "back");
    go(returnToSummary && step !== "summary" ? "summary" : STEPS[Math.max(index - 1, 0)], "back");
  };

  // Move focus to the new question so keyboard and screen-reader users start at the top of it.
  useEffect(() => heading.current?.focus(), [step]);

  const save = useMutation({
    mutationFn: () =>
      api.updateProfile({
        preferences: {
          ...saved,
          target_titles: answers.titles,
          locations: answers.locations,
          work_modes: answers.modes,
          hard_constraints: answers.hard,
          min_salary_cad: answers.salary,
          feed_cap: answers.cap,
          fit_focus: answers.focus,
          degree_strictness: answers.degree,
          // "Only to…" with no place left saves as "No": an empty list would mean "anywhere".
          open_to_relocate: answers.relocate === "anywhere" || (answers.relocate === "only" && answers.relocateTo.length > 0),
          relocate_to: answers.relocate === "only" ? answers.relocateTo : [],
        },
      }),
    // Optimistic: the page moves on as soon as Save is pressed (see `saveAndLeave`); the server only stores the
    // answers and ranks in the background. These callbacks live on the mutation, so they still run after this
    // screen is gone. A failed save rolls back with a toast on the page the user is now on.
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["profile"] });
      qc.invalidateQueries({ queryKey: ["feed"] });
      qc.invalidateQueries({ queryKey: ["ranking-status"] });
      qc.invalidateQueries({ queryKey: ["preferences-suggest"] });
    },
    onError: () => toast("We could not save your preferences. Open Profile and choose Edit preferences to try again."),
  });
  const saveAndLeave = () => {
    save.mutate();
    toast("Preferences saved. Your Radar uses them now.");
    onLeave(true);
  };

  /** A big-button choice auto-advances a moment later, so the tap visibly lands first. */
  const pickAndGo = (patch: Partial<Answers>) => {
    set(patch);
    window.setTimeout(next, 220);
  };

  const body: Record<Step, ReactNode> = {
    welcome: (
      <>
        <Question refEl={heading} title="Let's set up your Radar" hint="Two minutes. Change it any time in Profile." />
        <ul className="mb-6 flex flex-col gap-2">
          <Note icon="circleCheck">A match shows how well a job fits you. It is not your chance of being hired.</Note>
          <Note icon="shield">We only use the facts you confirmed.</Note>
        </ul>
        <div className="flex flex-col gap-3">
          <Choice
            big
            primary
            icon="sparkles"
            label="Guess for me"
            sub="We fill it in. You check one screen."
            onClick={() => {
              setGuessed(true);
              go("summary", "fwd");
            }}
            testId="onboarding-guess"
          />
          <Choice
            big
            icon="sliders"
            label="I'll choose"
            sub="6 quick questions, already filled in."
            onClick={() => {
              setGuessed(false);
              setReturnToSummary(false);
              go("work", "fwd");
            }}
            testId="onboarding-choose"
          />
        </div>
      </>
    ),
    work: <WorkStep refEl={heading} answers={answers} set={set} suggest={suggest} />,
    focus: (
      <>
        <Question refEl={heading} title="What should rank first?" hint={suggest.fit_focus.why} />
        <Options
          options={FOCUS.map((f) => ({ ...f, key: f.value, suggested: f.value === suggest.fit_focus.value }))}
          selected={answers.focus}
          onPick={(v) => pickAndGo({ focus: v as FitFocus })}
        />
        <p className="mt-3 text-sm text-ink-muted">Used with your target titles: jobs off your path rank lower.</p>
      </>
    ),
    place: <PlaceStep refEl={heading} answers={answers} set={set} suggest={suggest} />,
    pay: <PayStep refEl={heading} answers={answers} set={set} suggest={suggest} pick={pickAndGo} />,
    pace: (
      <>
        <Question refEl={heading} title="How many jobs a day?" hint={suggest.feed_cap.why} />
        <Options
          options={PACE.map((p) => ({ ...p, key: String(p.value), suggested: p.value === suggest.feed_cap.value }))}
          selected={String(answers.cap)}
          onPick={(v) => pickAndGo({ cap: Number(v) })}
        />
      </>
    ),
    degree: (
      <>
        <Question refEl={heading} title={DEGREE_TITLE} hint="Say a job asks for a master's and you have a bachelor's." />
        <Options
          options={DEGREE.map((d) => ({ ...d, key: d.value }))}
          selected={answers.degree}
          onPick={(v) => pickAndGo({ degree: v as DegreeStrictness })}
        />
        <p className="mt-3 text-sm text-ink-muted">A PhD gap and licensed titles (nurse, lawyer, P.Eng.) stay blocked.</p>
      </>
    ),
    summary: (
      <Summary
        refEl={heading}
        answers={answers}
        suggest={suggest}
        editing={editing}
        guessed={guessed}
        onChange={(s) => {
          setReturnToSummary(true);
          go(s, "back");
        }}
      />
    ),
  };

  return (
    <main className="mx-auto flex min-h-dvh max-w-2xl flex-col px-4 pt-3 pb-4 sm:pt-6 sm:pb-6" data-testid="onboarding" data-step={step}>
      <header className="mb-4 flex items-center gap-3 sm:mb-6">
        <span className="flex items-center gap-2 font-bold">
          <span className="grid h-8 w-8 place-items-center rounded-lg bg-acc text-acc-ink">
            <Icon name="radar" size={18} />
          </span>
          AutoCV
        </span>
        <Dots index={index} />
        <Button variant="ghost" size="sm" onClick={() => onLeave(false)} data-testid="onboarding-skip">
          {editing ? "Cancel" : "Skip"}
        </Button>
      </header>

      {/* Phones: the step fills the screen so Back/Next sit at the bottom, under the thumb. Wider screens:
          Back/Next follow the content, close to the options (Fitts). */}
      <section key={step} className={`flex-1 sm:flex-none ${dir === "fwd" ? "ob-step-fwd" : "ob-step-back"}`} aria-live="polite">
        {body[step]}
      </section>

      {step !== "welcome" && (
        <footer className="mt-6 flex items-center justify-between gap-3">
          {step === "summary" && editing ? (
            <span />
          ) : (
            <Button variant="ghost" size="lg" onClick={back} data-testid="onboarding-back">
              <Icon name="chevronRight" size={18} className="rotate-180" />
              Back
            </Button>
          )}
          {step === "summary" ? (
            <Button variant="primary" size="lg" onClick={saveAndLeave} disabled={save.isPending} data-testid="onboarding-save">
              <Icon name="check" size={18} />
              {save.isPending ? "Saving…" : editing ? "Save" : "Save and see jobs"}
            </Button>
          ) : (
            <Button variant="primary" size="lg" onClick={next} data-testid="onboarding-next">
              {returnToSummary ? "Done" : "Next"}
              <Icon name="chevronRight" size={18} />
            </Button>
          )}
        </footer>
      )}
      <ErrorBox error={save.error} onRetry={saveAndLeave} />
    </main>
  );
}

/** Progress: one dot per screen, the current one wide. */
function Dots({ index }: { index: number }) {
  return (
    <div
      className="flex flex-1 items-center justify-center gap-1.5"
      role="progressbar"
      aria-label="Progress"
      aria-valuemin={1}
      aria-valuemax={STEPS.length}
      aria-valuenow={index + 1}
      aria-valuetext={`Step ${index + 1} of ${STEPS.length}`}
      data-testid="onboarding-progress"
    >
      {STEPS.map((s, i) => (
        <span
          key={s}
          className={`ob-dot h-2 rounded-full ${i === index ? "w-6 bg-acc" : i < index ? "w-2 bg-ink-muted" : "w-2 bg-line-strong/50"}`}
        />
      ))}
    </div>
  );
}

function Question({ title, hint, refEl }: { title: string; hint?: string; refEl: RefObject<HTMLHeadingElement | null> }) {
  return (
    <div className="mb-5">
      {/* Focused by script on each step for screen readers; it is not a control, so no focus ring (the "!" beats the
          unlayered global :focus-visible rule in index.css). */}
      <h1 ref={refEl} tabIndex={-1} className="text-[1.75rem] leading-tight font-bold tracking-tight outline-none focus-visible:outline-none!">
        {title}
      </h1>
      {hint && <p className="mt-1.5 text-base text-ink-muted">{hint}</p>}
    </div>
  );
}

function Note({ icon, children }: { icon: IconName; children: ReactNode }) {
  return (
    <li className="flex items-start gap-2 text-base">
      <Icon name={icon} size={20} className="mt-0.5 text-ok" />
      <span>{children}</span>
    </li>
  );
}

/** A chosen option: marigold border on the warm amber tint (a theme token, so ink and muted text keep their
 * measured contrast in light and dark: see src/design/tokens.ts), plus a check icon so it is not colour alone. */
const PICKED = "border-acc bg-warn-bg";

function Choice({
  label,
  sub,
  icon,
  onClick,
  selected,
  suggested,
  primary,
  big,
  shortcut,
  testId,
}: {
  label: string;
  sub?: string;
  icon?: IconName;
  onClick: () => void;
  selected?: boolean;
  suggested?: boolean;
  primary?: boolean;
  big?: boolean;
  shortcut?: number;
  testId?: string;
}) {
  const tint = primary ? "border-acc bg-acc text-acc-ink" : selected ? PICKED : "border-line bg-card hover:bg-sunken";
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={selected}
      data-testid={testId}
      className={`flex w-full items-center gap-3 rounded-2xl border-2 px-4 text-left transition-[background-color,border-color,transform] duration-[var(--dur-1)] active:scale-[0.98] ${
        big ? "min-h-[4.5rem] py-3" : "min-h-14 py-2"
      } ${tint} ${selected ? "ob-picked" : ""}`}
    >
      {icon && <Icon name={icon} size={24} />}
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="text-lg font-semibold">{label}</span>
        {sub && <span className={`text-sm ${primary ? "" : "text-ink-muted"}`}>{sub}</span>}
      </span>
      {suggested && !selected && (
        <span className="rounded-full border border-dashed border-line-strong px-2 py-0.5 text-xs font-semibold text-ink-muted">
          Suggested
        </span>
      )}
      {selected && <Icon name="circleCheck" size={22} className="text-ok" />}
      {shortcut !== undefined && (
        <kbd className="hidden rounded border border-line px-1.5 text-xs text-ink-muted sm:inline">{shortcut}</kbd>
      )}
    </button>
  );
}

/** Up to four big buttons, one answer; number keys 1-4 pick too. */
function Options({
  options,
  selected,
  onPick,
}: {
  options: { key: string; label: string; sub?: string; suggested?: boolean }[];
  selected: string;
  onPick: (key: string) => void;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (target.tagName === "INPUT") return;
      const n = Number(e.key);
      if (n >= 1 && n <= options.length) onPick(options[n - 1].key);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [options, onPick]);
  return (
    <div className="flex flex-col gap-3" role="group">
      {options.map((o, i) => (
        <Choice
          key={o.key}
          label={o.label}
          sub={o.sub}
          selected={o.key === selected}
          suggested={o.suggested}
          shortcut={i + 1}
          onClick={() => onPick(o.key)}
          testId={`option-${o.key}`}
        />
      ))}
    </div>
  );
}

/**
 * A tap-to-toggle chip with a check when chosen. `nowrap` is for chips in a fixed grid cell (work mode): the label
 * stays on one line ("On-site" wrapped to "On-/site" at 360 px), with less side padding on phones to fit.
 */
function Chip({
  label,
  on,
  onClick,
  title,
  nowrap = false,
}: {
  label: string;
  on: boolean;
  onClick: () => void;
  title?: string;
  nowrap?: boolean;
}) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onClick}
      title={title}
      className={`inline-flex min-h-11 items-center gap-1.5 rounded-full border-2 ${nowrap ? "justify-center whitespace-nowrap px-2 sm:px-4" : "px-4"} text-base font-medium transition-[background-color,border-color] duration-[var(--dur-1)] ${
        on ? PICKED : "border-line bg-card hover:bg-sunken"
      }`}
    >
      {on ? <Icon name="check" size={16} className="text-ok" /> : <Icon name="plus" size={16} className="text-ink-muted" />}
      {label}
    </button>
  );
}

/** Free-text add for a chip list ("Add a title"). Enter adds. */
function AddChip({ label, onAdd }: { label: string; onAdd: (v: string) => void }) {
  const [value, setValue] = useState("");
  const add = () => {
    if (value.trim()) onAdd(value.trim());
    setValue("");
  };
  return (
    <div className="mt-3 flex gap-2">
      <input
        className="min-h-11 min-w-0 flex-1 rounded-lg border border-line-strong bg-card px-3 text-base text-ink placeholder:text-ink-muted"
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            add();
          }
        }}
        placeholder={label}
        aria-label={label}
      />
      <Button size="lg" onClick={add} disabled={!value.trim()}>
        <Icon name="plus" size={16} />
        Add
      </Button>
    </div>
  );
}

/** Chips from the suggestions plus anything the user picked or added, without duplicates. */
function useChips(options: { value: string; why: string }[], picked: string[]) {
  return useMemo(() => {
    const out = [...options];
    for (const p of picked) if (!out.some((o) => sameText(o.value, p))) out.push({ value: p, why: "Added by you." });
    return out;
  }, [options, picked]);
}

interface StepProps {
  refEl: RefObject<HTMLHeadingElement | null>;
  answers: Answers;
  set: (patch: Partial<Answers>) => void;
  suggest: PreferencesSuggest;
}

function WorkStep({ refEl, answers, set, suggest }: StepProps) {
  const chips = useChips(suggest.target_titles.options, answers.titles);
  return (
    <>
      <Question refEl={refEl} title="What work do you want next?" hint={suggest.target_titles.why} />
      <div className="flex flex-wrap gap-2" role="group" aria-label="Job titles">
        {chips.map((c) => (
          <Chip
            key={c.value}
            label={c.value}
            title={c.why}
            on={answers.titles.some((t) => sameText(t, c.value))}
            onClick={() => set({ titles: answers.titles.some((t) => sameText(t, c.value)) ? answers.titles.filter((t) => !sameText(t, c.value)) : [...answers.titles, c.value] })}
          />
        ))}
      </div>
      <AddChip label="Add a title" onAdd={(v) => !answers.titles.some((t) => sameText(t, v)) && set({ titles: [...answers.titles, v] })} />
    </>
  );
}

function PlaceStep({ refEl, answers, set, suggest }: StepProps) {
  const chips = useChips(suggest.locations.options, answers.locations);
  const strict = (key: string, on: boolean) => set({ hard: on ? [...answers.hard.filter((h) => h !== key), key] : answers.hard.filter((h) => h !== key) });
  return (
    <>
      <Question refEl={refEl} title="Where can you work?" hint={suggest.locations.why} />
      <div className="flex flex-wrap gap-2" role="group" aria-label="Cities">
        {chips.map((c) => (
          <Chip
            key={c.value}
            label={c.value}
            title={c.why}
            on={answers.locations.some((t) => sameText(t, c.value))}
            onClick={() => set({ locations: answers.locations.some((t) => sameText(t, c.value)) ? answers.locations.filter((t) => !sameText(t, c.value)) : [...answers.locations, c.value] })}
          />
        ))}
      </div>
      <AddChip label="Add a city" onAdd={(v) => !answers.locations.some((t) => sameText(t, v)) && set({ locations: [...answers.locations, v] })} />
      <div className="mt-5 grid grid-cols-3 gap-2" role="group" aria-label="Work mode">
        {MODES.map((m) => (
          <Chip key={m.value} label={m.label} nowrap on={answers.modes.includes(m.value)} onClick={() => set({ modes: toggle(answers.modes, m.value) })} />
        ))}
      </div>
      <div className="mt-5 flex flex-col gap-1">
        <Switch label="Only these cities" checked={answers.hard.includes("location")} onChange={(on) => strict("location", on)} />
        <Switch label="Only these work modes" checked={answers.hard.includes("work_mode")} onChange={(on) => strict("work_mode", on)} />
        <p className="text-sm text-ink-muted">Off: other jobs still show, lower in the list.</p>
      </div>
      <RelocateControl answers={answers} set={set} />
    </>
  );
}

/** "Open to relocating?": three segments (No / Anywhere in Canada / Only to…); "Only to…" opens a chip list of
 * cities or provinces. Chips stay after being unticked, like the city chips, so a mis-tap is one tap to undo. */
function RelocateControl({ answers, set }: Pick<StepProps, "answers" | "set">) {
  const [shown, setShown] = useState<string[]>(answers.relocateTo);
  const has = (v: string) => answers.relocateTo.some((t) => sameText(t, v));
  const add = (v: string) => {
    if (!shown.some((t) => sameText(t, v))) setShown([...shown, v]);
    if (!has(v)) set({ relocateTo: [...answers.relocateTo, v] });
  };
  // One muted line only where it adds something: what "anywhere" does, or asking for a first place. "No" keeps the
  // switches above in charge, and picked chips say it all.
  const hint: Record<Relocate, string | null> = {
    no: null,
    anywhere: "Other cities show, lower in the list.",
    only: answers.relocateTo.length ? null : "Add a city or province, e.g. Calgary or BC.",
  };
  return (
    <div className="mt-4" data-testid="relocate">
      {/* Wider screens: the question sits left of its three answers, so the step still fits 1366x768. */}
      <div className="sm:flex sm:items-center sm:gap-3">
        <p id="relocate-title" className="mb-2 text-base font-medium sm:mb-0 sm:shrink-0">{RELOCATE_TITLE}</p>
        <div className="grid flex-1 grid-cols-3 gap-2" role="radiogroup" aria-labelledby="relocate-title">
          {RELOCATE.map((r) => {
            const on = answers.relocate === r.value;
            return (
              <button
                key={r.value}
                type="button"
                role="radio"
                aria-checked={on}
                onClick={() => set({ relocate: r.value })}
                data-testid={`relocate-${r.value}`}
                className={`inline-flex min-h-11 items-center justify-center gap-1.5 rounded-2xl border-2 px-2 py-1 text-center text-base leading-tight font-medium transition-[background-color,border-color] duration-[var(--dur-1)] ${
                  on ? PICKED : "border-line bg-card hover:bg-sunken"
                }`}
              >
                {on && <Icon name="check" size={16} className="shrink-0 text-ok" />}
                {r.label}
              </button>
            );
          })}
        </div>
      </div>
      {hint[answers.relocate] && (
        <p className="mt-1.5 text-sm text-ink-muted" data-testid="relocate-hint">{hint[answers.relocate]}</p>
      )}
      {answers.relocate === "only" && (
        <>
          {shown.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-2" role="group" aria-label="Places you'd move to">
              {shown.map((v) => (
                <Chip
                  key={v}
                  label={v}
                  on={has(v)}
                  onClick={() => set({ relocateTo: has(v) ? answers.relocateTo.filter((t) => !sameText(t, v)) : [...answers.relocateTo, v] })}
                />
              ))}
            </div>
          )}
          <AddChip label="Add a city or province" onAdd={add} />
        </>
      )}
    </div>
  );
}

function Switch({ label, checked, onChange }: { label: string; checked: boolean; onChange: (on: boolean) => void }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className="flex min-h-11 items-center justify-between gap-3 rounded-lg px-1 text-left text-base font-medium hover:bg-sunken"
    >
      {label}
      <span className={`relative h-7 w-12 shrink-0 rounded-full border-2 transition-colors duration-[var(--dur-2)] ${checked ? "border-acc bg-acc" : "border-line-strong bg-sunken"}`}>
        <span
          className={`absolute top-0.5 h-5 w-5 rounded-full shadow transition-[left] duration-[var(--dur-2)] ${checked ? "left-[1.35rem] bg-acc-ink" : "left-0.5 bg-ink-muted"}`}
        />
      </span>
    </button>
  );
}

function PayStep({ refEl, answers, set, suggest, pick }: StepProps & { pick: (patch: Partial<Answers>) => void }) {
  const s = suggest.min_salary_cad;
  // The median sits in the middle of the three options (see services/preferences_suggest.py).
  const median = s.options.length === 3 ? s.options[1] : s.options[0];
  const options = [
    ...s.options.map((v) => ({ key: String(v), label: `${money(v)} a year`, suggested: v === median })),
    { key: "none", label: "Any pay", sub: "Don't filter by pay." },
  ];
  const custom = answers.salary != null && !s.options.includes(answers.salary);
  return (
    <>
      <Question refEl={refEl} title="Lowest pay you'd take?" hint={s.why} />
      <Options
        options={options}
        selected={answers.salary == null ? "none" : String(answers.salary)}
        onPick={(k) => pick({ salary: k === "none" ? null : Number(k) })}
      />
      <label className="mt-4 flex items-center gap-2 text-base">
        <span className="text-ink-muted">Other amount</span>
        <span className="relative">
          <span className="absolute top-1/2 left-3 -translate-y-1/2 text-ink-muted">$</span>
          <input
            type="number"
            inputMode="numeric"
            min={0}
            step={1000}
            className={`min-h-11 w-36 rounded-lg border bg-card pr-3 pl-7 text-base text-ink ${custom ? "border-acc" : "border-line-strong"}`}
            value={custom ? String(answers.salary) : ""}
            onChange={(e) => set({ salary: e.target.value ? Math.max(0, Number(e.target.value)) : null })}
            aria-label="Other amount, CAD a year"
            placeholder="e.g. 72000"
          />
        </span>
      </label>
    </>
  );
}

function Summary({
  refEl,
  answers,
  suggest,
  editing,
  guessed,
  onChange,
}: {
  refEl: RefObject<HTMLHeadingElement | null>;
  answers: Answers;
  suggest: PreferencesSuggest;
  editing: boolean;
  /** True after "Guess for me": the rows are our guesses, each with the reason. After "I'll choose" they are the user's answers. */
  guessed: boolean;
  onChange: (s: Step) => void;
}) {
  const modes = MODES.filter((m) => answers.modes.includes(m.value)).map((m) => m.label);
  // ask: we had nothing to fill it with (no city on the CV), so the row asks instead of showing a guess.
  const rows: { step: Step; label: string; value: string; why: string; strict?: boolean; ask?: boolean; extra?: string }[] = [
    { step: "work", label: "Work", value: answers.titles.join(", ") || "Any title", why: suggest.target_titles.why },
    { step: "focus", label: "Ranks first", value: FOCUS.find((f) => f.value === answers.focus)!.label, why: suggest.fit_focus.why },
    {
      step: "place",
      label: "Where",
      value: [answers.locations.join(", ") || "Anywhere", modes.join(", ") || "Any mode"].join(" · "),
      why: suggest.locations.why,
      strict: answers.hard.length > 0,
      ask: answers.locations.length === 0,
      extra: relocateLine(answers.relocate, answers.relocateTo),
    },
    { step: "pay", label: "Pay from", value: answers.salary ? `${money(answers.salary)} a year` : "Any pay", why: suggest.min_salary_cad.why },
    { step: "pace", label: "Jobs a day", value: String(answers.cap), why: suggest.feed_cap.why },
    {
      step: "degree",
      label: "Degree above mine",
      value: DEGREE.find((d) => d.value === answers.degree)!.label,
      why: "Hidden unless you choose otherwise.",
    },
  ];
  return (
    <>
      <Question
        refEl={refEl}
        title={editing ? "Your preferences" : guessed ? "Here's our guess" : "Check your answers"}
        hint={guessed && !editing ? "Built from your CV and the jobs we found. Change any line." : "Change any line, then save."}
      />
      <ul className="flex flex-col divide-y divide-line rounded-2xl border border-line bg-card" data-testid="onboarding-summary">
        {rows.map((r) => (
          <li key={r.step} className="flex items-center gap-3 px-4 py-2.5" data-testid={`summary-${r.step}`}>
            {/* Wider screens: the label sits left of the value, so the six rows and Save fit 1366x768. */}
            <div className="min-w-0 flex-1 sm:grid sm:grid-cols-[8.5rem_1fr] sm:gap-x-3">
              <p className="text-sm text-ink-muted sm:pt-0.5">{r.label}</p>
              <div className="min-w-0">
                <p className="text-[1.0625rem] font-semibold break-words">
                  {r.value}
                  {r.strict && <span className="ml-2 text-sm font-medium text-ink-muted">(must match)</span>}
                </p>
                {r.extra && (
                  <p className="text-base font-medium break-words" data-testid={`summary-${r.step}-extra`}>
                    {r.extra}
                  </p>
                )}
                {/* The reasons explain a guess; they would be stale next to answers the user picked (e.g. another pay). */}
                {guessed && !editing && (
                  <p className={`mt-0.5 flex items-center gap-1 text-sm ${r.ask ? "font-medium text-warn" : "text-ink-muted"}`}>
                    <Icon name={r.ask ? "help" : "sparkles"} size={14} />
                    {r.why}
                  </p>
                )}
              </div>
            </div>
            <Button variant="ghost" size="sm" onClick={() => onChange(r.step)} aria-label={`Change ${r.label.toLowerCase()}`}>
              <Icon name={r.ask ? "plus" : "pencil"} size={16} />
              {r.ask ? "Pick" : "Change"}
            </Button>
          </li>
        ))}
      </ul>
    </>
  );
}
