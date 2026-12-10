/**
 * "Needs your answer" in the job drawer: each UNKNOWN requirement as a question the user answers right there,
 * in one step. An answer adds facts to the profile with the same call as Profile > Add a fact (PUT /v1/profile;
 * the server updates a fact the user already has instead of adding it twice, and rescores the jobs). The
 * question stays busy ("Saving and updating your matches…") until the job has been fetched again, then a line
 * says what the answer changed: met now, one more question, or still a question for the employer.
 *
 * What can be answered here, read from the gate's reason (ml/gates.py writes them):
 * - licence       "do you hold X?"                  Yes saves the licence X (No saves nothing)
 * - language      "what is your X level?"           Basic / Working / Fluent saves X with that level
 * - authorization citizen / authorized to work      Citizen / Permanent resident / Work permit / Not yet
 * - experience    "couldn't find your years"        a number of years
 * - education     "don't know your education"       the highest level finished
 * Everything else (no city, work mode not stated, a clearance, an unclear sentence) only the employer can
 * answer, so it says that instead of sending the user to a Profile page that has no field for it.
 * "Edit in Profile" opens Profile with the add form on that kind, the value filled in and focused.
 */
import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { FactCreate, Gate, MatchResult } from "../api/types";
import { gateName } from "../design/tokens";
import { Icon } from "./Icon";
import { useToast } from "./toast";
import { Button, ErrorBox, Loading, inputClass } from "./ui";
import { useSingleFlight } from "../lib/useSingleFlight";

type AskKind = "licence" | "language" | "authorization" | "experience" | "education" | "conflict" | "employer";

interface Ask {
  kind: AskKind;
  question: string;
  /** The licence or language named in the question. */
  subject?: string;
}

/** The plain question inside a gate reason ("Needs your answer: do you hold P.Eng.?" -> "Do you hold P.Eng.?"). */
function plainQuestion(gate: Gate): string {
  const q = gate.reason.replace(/^needs (your answer|confirmation)[:.]?\s*/i, "").trim();
  return q ? q.charAt(0).toUpperCase() + q.slice(1) : `Can you confirm the ${gateName(gate.name).toLowerCase()} requirement?`;
}

/** Which kind of answer a gate's reason asks for (see the list at the top of this file). */
export function askFor(gate: Gate): Ask {
  const question = plainQuestion(gate);
  const r = gate.reason;
  if (gate.name === "licence") {
    const subject = /do you hold (?:an? )?(.+?)\?$/i.exec(r)?.[1] ?? "";
    // "a"/"an" only before a short licence name; a long sentence the posting gave as the licence reads better bare.
    const article = subject.length > 40 ? "" : /^[aeiou]/i.test(subject) ? "an " : "a ";
    if (subject) return { kind: "licence", question: `Do you hold ${article}${subject}?`, subject };
  }
  if (gate.name === "language") {
    const subject = /what is your (.+?) level\?$/i.exec(r)?.[1];
    if (subject) return { kind: "language", question: `What is your ${subject} level?`, subject };
  }
  if (gate.name === "authorization") {
    if (/conflicting/i.test(r)) return { kind: "conflict", question: "Your profile says two different things about your work permit." };
    if (/canadian citizen\?|authorized to work in canada\?|specific work authorization/i.test(r))
      return { kind: "authorization", question: "Can you work in Canada?" };
  }
  if (gate.name === "experience" && /couldn't find your years/i.test(r))
    return { kind: "experience", question: "How many years of work experience do you have?" };
  if (gate.name === "education" && /don't know your education/i.test(r))
    return { kind: "education", question: "What is the highest level of education you finished?" };
  return { kind: "employer", question };
}

const LEVELS = [
  { level: 1, label: "Basic" },
  { level: 2, label: "Working" },
  { level: 3, label: "Fluent" },
];
/** Each answer saves the words ml/gates.py gate_authorization recognises. */
const AUTH = [
  { label: "Canadian citizen", facts: ["Canadian citizen"] },
  { label: "Permanent resident", facts: ["Permanent resident of Canada", "Not a Canadian citizen"] },
  { label: "Work permit", facts: ["Authorized to work in Canada", "Not a Canadian citizen"] },
  { label: "Not yet", facts: ["Not authorized to work in Canada", "Not a Canadian citizen"] },
];
const EDUCATION = [
  { value: "diploma", label: "Diploma" },
  { value: "bachelor", label: "Bachelor's" },
  { value: "master", label: "Master's" },
  { value: "phd", label: "PhD" },
];

/** Profile deep link: the add form opens on this kind with the value filled in and focused. */
const PROFILE_KIND: Partial<Record<AskKind, string>> = {
  licence: "licence",
  language: "language",
  authorization: "authorization",
  conflict: "authorization",
  experience: "experience",
  education: "education",
};

interface Answered {
  key: string;
  gate: string;
  reason: string;
  saved: string;
}

/** One line on what an answer changed, read from the job as fetched after the answer. */
function outcome(a: Answered, match: MatchResult): string {
  const g = match.gates.find((x) => x.name === a.gate);
  const head = `Saved “${a.saved}”.`;
  if (!g || g.status === "PASS") return `${head} ${gateName(a.gate)}: met now.`;
  if (g.status === "FAIL") return `${head} With that answer this job is blocked: ${g.reason}`;
  if (g.reason !== a.reason) return `${head} One more ${gateName(a.gate).toLowerCase()} question below.`;
  return `${head} This posting's wording still needs a check with the employer.`;
}

export function UnknownQuestions({
  match,
  postingId,
  postingUrl,
  focus,
}: {
  match: MatchResult;
  postingId: number;
  postingUrl?: string | null;
  focus?: string;
}) {
  const [answered, setAnswered] = useState<Answered[]>([]);
  const done = new Set(answered.map((a) => a.key));
  const unknown = match.gates.filter((g) => g.status === "UNKNOWN" && !done.has(`${g.name}:${g.reason}`));
  if (unknown.length === 0 && answered.length === 0) return null;
  return (
    <section aria-labelledby="ask-heading" className="flex flex-col gap-3" data-testid="unknown-questions">
      <h3 id="ask-heading" className="flex items-center gap-2 text-base font-semibold">
        <Icon name="help" size={18} className="text-warn" />
        {unknown.length > 0 ? "Needs your answer" : "Your answers"}
      </h3>
      {answered.length > 0 && (
        <ul role="status" className="flex flex-col gap-1.5" data-testid="unknown-outcomes">
          {answered.map((a) => (
            <li key={a.key} className="flex items-start gap-2 text-sm font-medium" data-testid="unknown-outcome" data-gate={a.gate}>
              <Icon name="circleCheck" size={16} className="mt-0.5 shrink-0 text-ok" />
              {outcome(a, match)}
            </li>
          ))}
        </ul>
      )}
      {unknown.map((g) => (
        <UnknownQuestion
          key={`${g.name}:${g.reason}`}
          gate={g}
          postingId={postingId}
          postingUrl={postingUrl}
          focused={focus === g.name}
          onSaved={(saved) =>
            setAnswered((list) => [...list, { key: `${g.name}:${g.reason}`, gate: g.name, reason: g.reason, saved }])
          }
        />
      ))}
    </section>
  );
}

function UnknownQuestion({
  gate,
  postingId,
  postingUrl,
  focused,
  onSaved,
}: {
  gate: Gate;
  postingId: number;
  postingUrl?: string | null;
  focused: boolean;
  onSaved: (saved: string) => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const ref = useRef<HTMLDivElement>(null);
  const [declined, setDeclined] = useState(false);
  const [years, setYears] = useState("");
  const ask = askFor(gate);

  const save = useMutation({
    // Done only once the job is fetched again, so the busy state lasts until the drawer shows the new result.
    mutationFn: async ({ facts }: { facts: FactCreate[]; saved: string }) => {
      await api.updateProfile({ new_facts: facts });
      // The save only starts a background re-rank; asking for the status again makes the Radar poll until the
      // job ends and then reload the feed, so the answered card updates without a page reload.
      qc.invalidateQueries({ queryKey: ["ranking-status"] });
      qc.invalidateQueries({ queryKey: ["profile"] });
      qc.invalidateQueries({ queryKey: ["feed"] });
      qc.invalidateQueries({ queryKey: ["skill-gaps"] });
      qc.invalidateQueries({ queryKey: ["preferences-suggest"] });
      await qc.invalidateQueries({ queryKey: ["job", postingId] });
    },
    onSuccess: (_, { saved }) => {
      toast(`Added “${saved}” to your profile`);
      onSaved(saved);
    },
  });
  // One save at a time: a double click on "Yes, I hold it" sends one request, not two.
  const answer = useSingleFlight((facts: FactCreate[], saved: string) => save.mutateAsync({ facts, saved }));

  useEffect(() => {
    if (!focused || !ref.current) return;
    ref.current.scrollIntoView({ block: "center" });
    ref.current.focus();
  }, [focused]);

  const busy = save.isPending;
  const profileKind = PROFILE_KIND[ask.kind];
  const no = (label: string) => (
    <Button variant="ghost" onClick={() => setDeclined(true)} disabled={busy} data-testid="unknown-answer-no">
      {label}
    </Button>
  );

  return (
    <div
      ref={ref}
      tabIndex={-1}
      className={`rounded-xl border bg-warn-bg p-4 ${focused ? "border-warn" : "border-transparent"}`}
      data-testid="unknown-question"
      data-gate={gate.name}
      data-ask={ask.kind}
    >
      <p className="text-sm font-semibold text-warn">{gateName(gate.name)}</p>
      <p className="mt-1 text-[1.0625rem] font-semibold" data-testid="unknown-question-text">
        {ask.question}
      </p>
      {gate.posting_quote && <p className="mt-1 line-clamp-3 text-sm text-ink-muted italic">“{gate.posting_quote}”</p>}

      {declined ? (
        <p role="status" className="mt-3 flex items-center gap-2 text-sm font-medium" data-testid="unknown-answer-result">
          <Icon name="circleCheck" size={16} className="text-ok" />
          Okay, nothing saved. It stays unknown.
        </p>
      ) : busy ? (
        <div className="mt-3" data-testid="unknown-answer-busy">
          <Loading label="Saving and updating your matches…" />
        </div>
      ) : (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {ask.kind === "licence" && ask.subject && (
            <>
              <Button onClick={() => answer([{ kind: "licence", value: ask.subject! }], ask.subject!)} data-testid="unknown-answer-yes">
                <Icon name="check" size={16} />
                Yes, I hold it
              </Button>
              {no("No")}
            </>
          )}
          {ask.kind === "language" && ask.subject && (
            <>
              {LEVELS.map((l) => (
                <Button
                  key={l.level}
                  onClick={() => answer([{ kind: "language", value: ask.subject!, level: l.level }], `${ask.subject} (${l.label.toLowerCase()})`)}
                  data-testid={`unknown-answer-level-${l.level}`}
                >
                  {l.label}
                </Button>
              ))}
              {no("Not now")}
            </>
          )}
          {ask.kind === "authorization" && (
            <>
              {AUTH.map((a) => (
                <Button
                  key={a.label}
                  onClick={() => answer(a.facts.map((value) => ({ kind: "authorization", value })), a.label)}
                  data-testid={`unknown-answer-auth-${a.label.toLowerCase().replace(/\s+/g, "-")}`}
                >
                  {a.label}
                </Button>
              ))}
              {no("Not now")}
            </>
          )}
          {ask.kind === "experience" && (
            <form
              className="flex flex-wrap items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                const n = Number(years);
                if (years.trim() && n >= 0 && n <= 60)
                  answer([{ kind: "experience", value: "Work experience", years: n }], `${n} years of experience`);
              }}
            >
              <input
                className={`${inputClass} w-24`}
                type="number"
                min={0}
                max={60}
                step={0.5}
                value={years}
                onChange={(e) => setYears(e.target.value)}
                aria-label="Years of work experience"
                data-testid="unknown-answer-years"
              />
              <Button type="submit" disabled={!years.trim()} data-testid="unknown-answer-save">
                Save
              </Button>
              {no("Not now")}
            </form>
          )}
          {ask.kind === "education" && (
            <>
              {EDUCATION.map((e) => (
                <Button
                  key={e.value}
                  onClick={() => answer([{ kind: "education", value: e.value }], e.label)}
                  data-testid={`unknown-answer-education-${e.value}`}
                >
                  {e.label}
                </Button>
              ))}
              {no("Not now")}
            </>
          )}
          {(ask.kind === "employer" || ask.kind === "conflict") && (
            <p className="flex items-start gap-2 text-sm text-ink-muted" data-testid="unknown-employer-note">
              <Icon name="info" size={16} className="mt-0.5 shrink-0" />
              {ask.kind === "conflict"
                ? "Remove the one that is wrong in Profile."
                : "Nothing in your profile answers this: the posting doesn't say. Ask the employer."}
              {ask.kind === "employer" && postingUrl && (
                <a href={postingUrl} target="_blank" rel="noreferrer" className="whitespace-nowrap font-medium text-ink underline underline-offset-4">
                  Original posting
                </a>
              )}
            </p>
          )}
          {profileKind && (
            // Closing the drawer first, so the Profile page is not hidden behind it.
            <Dialog.Close asChild>
              <Link
                to={`/profile?add=${profileKind}${ask.subject ? `&value=${encodeURIComponent(ask.subject)}` : ""}`}
                className="inline-flex min-h-10 items-center gap-1.5 rounded-lg px-2 text-sm font-medium underline underline-offset-4 hover:bg-sunken"
                data-testid="unknown-answer-profile"
              >
                <Icon name="pencil" size={14} />
                Edit in Profile
              </Link>
            </Dialog.Close>
          )}
        </div>
      )}
      <ErrorBox error={save.error} />
    </div>
  );
}
