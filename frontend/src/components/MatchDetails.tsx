/**
 * Everything the user needs to judge a match: the three reasons in plain words, skills not shown
 * yet, the hard requirements with posting quotes, and (one click deep) how the score was computed.
 * Used by the job drawer and Check a job.
 *
 * UnknownQuestions turns each UNKNOWN requirement into a question the user can answer in place.
 * An answer adds a fact to the profile with the same call as Profile > Add a fact (PUT /v1/profile),
 * so the next feed load rescores with it. "No" saves nothing: unknown never blocks a job.
 */
import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { FactCreate, Gate, MatchResult } from "../api/types";
import { gateName } from "../design/tokens";
import { isOpenQuestion, pct } from "../format";
import { Icon } from "./Icon";
import { GateRow } from "./StatusBadges";
import { useToast } from "./toast";
import { Button, Disclosure, ErrorBox } from "./ui";

const sourceLabel = { cv: "Your CV", posting: "Posting", preference: "Your preferences" };

export function MatchDetails({ match }: { match: MatchResult }) {
  return (
    <div className="flex flex-col gap-5">
      <p className="flex items-center gap-2 rounded-lg bg-sunken px-3 py-2 text-sm" data-testid="fit-disclaimer">
        <Icon name="info" size={16} className="text-ink-muted" />
        This is fit, not a hiring probability.
      </p>

      <section aria-labelledby="why-heading">
        <h3 id="why-heading" className="mb-2 text-base font-semibold">
          Why it fits
        </h3>
        {match.reasons.length === 0 ? (
          <p className="text-sm text-ink-muted">No reasons available yet.</p>
        ) : (
          <ol className="flex flex-col gap-3">
            {match.reasons.slice(0, 3).map((r, i) => (
              <li key={i} className="flex gap-3" data-testid="reason-chip">
                {/* An open question listed as a reason gets the unknown's look, not a green check (see isOpenQuestion). */}
                {isOpenQuestion(r.text) ? (
                  <span className="mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-warn-bg text-warn">
                    <Icon name="help" size={14} />
                  </span>
                ) : (
                  <span className="mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-ok-bg text-ok">
                    <Icon name="check" size={14} />
                  </span>
                )}
                <div className="min-w-0">
                  <p className="text-[0.9375rem] font-medium">{r.text}</p>
                  <p className="mt-0.5 text-sm text-ink-muted">
                    <span className="font-semibold">{sourceLabel[r.source]}</span>
                    {r.quote && <span className="italic"> · “{r.quote}”</span>}
                  </p>
                </div>
              </li>
            ))}
          </ol>
        )}
      </section>

      {match.missing_skills.length > 0 && (
        <section aria-labelledby="missing-heading">
          <h3 id="missing-heading" className="mb-2 text-base font-semibold">
            Skills not shown yet
          </h3>
          <ul className="flex flex-wrap gap-2">
            {match.missing_skills.map((s) => (
              <li key={s} className="rounded-full border border-line bg-card px-3 py-1 text-sm" data-testid="missing-skill">
                {s}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section aria-labelledby="gates-heading">
        <h3 id="gates-heading" className="text-base font-semibold">
          Requirements
        </h3>
        <p className="mb-1 text-sm text-ink-muted">Unknown never blocks a job.</p>
        <ul className="divide-y divide-line">
          {match.gates.map((g) => (
            <GateRow key={g.name} gate={g} />
          ))}
        </ul>
      </section>

      <Disclosure title="How it was scored" className="text-sm">
        <p className="text-ink-muted">
          Fit {pct(match.fit)} · based on {pct(match.coverage)} of the criteria we could check · {match.active_scorer}
        </p>
        <ul className="mt-2 flex flex-col gap-1">
          {match.explanations.map((e) => (
            <li key={e.feature}>
              {e.plain}{" "}
              <span className="text-ink-muted">
                ({e.contribution >= 0 ? "+" : ""}
                {e.contribution.toFixed(2)})
              </span>
            </li>
          ))}
        </ul>
        <table className="mt-2 w-full text-left">
          <caption className="sr-only">All scorer values for comparison</caption>
          <thead>
            <tr className="border-b border-line text-ink-muted">
              <th className="py-1 font-semibold">Scorer</th>
              <th className="py-1 font-semibold">Value</th>
            </tr>
          </thead>
          <tbody>
            {match.scorers.map((s) => (
              <tr key={s.name} className={s.name === match.active_scorer ? "font-semibold" : ""}>
                <td className="py-0.5">{s.name}</td>
                <td className="py-0.5">{s.value.toFixed(3)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Disclosure>
    </div>
  );
}

export function UnknownQuestions({ match, postingId, focus }: { match: MatchResult; postingId: number; focus?: string }) {
  const unknown = match.gates.filter((g) => g.status === "UNKNOWN");
  if (unknown.length === 0) return null;
  return (
    <section aria-labelledby="ask-heading" className="flex flex-col gap-3">
      <h3 id="ask-heading" className="flex items-center gap-2 text-base font-semibold">
        <Icon name="help" size={18} className="text-warn" />
        Needs your answer
      </h3>
      {unknown.map((g) => (
        <UnknownQuestion key={g.name} gate={g} postingId={postingId} focused={focus === g.name} />
      ))}
    </section>
  );
}

/** The plain question inside a gate reason ("Needs your answer: do you hold P.Eng.?" -> "Do you hold P.Eng.?"). */
function questionOf(gate: Gate): string {
  const q = gate.reason.replace(/^needs your answer[:.]?\s*/i, "").trim();
  return q ? q.charAt(0).toUpperCase() + q.slice(1) : `Can you confirm the ${gateName(gate.name).toLowerCase()} requirement?`;
}

const LEVELS = [
  { level: 1, label: "Basic" },
  { level: 2, label: "Working" },
  { level: 3, label: "Fluent" },
];

function UnknownQuestion({ gate, postingId, focused }: { gate: Gate; postingId: number; focused: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const ref = useRef<HTMLDivElement>(null);
  const [said, setSaid] = useState<"saved" | "no" | null>(null);
  const licence = gate.name === "licence" ? /do you hold (.+?)\?$/i.exec(gate.reason)?.[1] : undefined;
  const language = gate.name === "language" ? /what is your (.+?) level\?$/i.exec(gate.reason)?.[1] : undefined;

  const save = useMutation({
    mutationFn: (fact: FactCreate) => api.updateProfile({ new_facts: [fact] }),
    onSuccess: (_, fact) => {
      setSaid("saved");
      toast(`Added “${fact.value}” to your profile`);
      qc.invalidateQueries({ queryKey: ["profile"] });
      qc.invalidateQueries({ queryKey: ["feed"] });
      qc.invalidateQueries({ queryKey: ["job", postingId] });
    },
  });

  useEffect(() => {
    if (!focused || !ref.current) return;
    ref.current.scrollIntoView({ block: "center" });
    ref.current.focus();
  }, [focused]);

  return (
    <div
      ref={ref}
      tabIndex={-1}
      className={`rounded-xl border bg-warn-bg p-4 ${focused ? "border-warn" : "border-transparent"}`}
      data-testid="unknown-question"
      data-gate={gate.name}
    >
      <p className="text-sm font-semibold text-warn">{gateName(gate.name)}</p>
      <p className="mt-1 text-[1.0625rem] font-semibold">{questionOf(gate)}</p>
      {gate.posting_quote && <p className="mt-1 text-sm text-ink-muted italic">“{gate.posting_quote}”</p>}

      {said ? (
        <p role="status" className="mt-3 flex items-center gap-2 text-sm font-medium" data-testid="unknown-answer-result">
          <Icon name="circleCheck" size={16} className="text-ok" />
          {said === "saved" ? "Added to your profile. Matches update." : "Okay, nothing saved. It stays unknown."}
        </p>
      ) : (
        <div className="mt-3 flex flex-wrap gap-2">
          {licence && (
            <>
              <Button
                onClick={() => save.mutate({ kind: "licence", value: licence })}
                disabled={save.isPending}
                data-testid="unknown-answer-yes"
              >
                <Icon name="check" size={16} />
                Yes, I hold it
              </Button>
              <Button variant="ghost" onClick={() => setSaid("no")} data-testid="unknown-answer-no">
                No
              </Button>
            </>
          )}
          {language &&
            LEVELS.map((l) => (
              <Button
                key={l.level}
                onClick={() => save.mutate({ kind: "language", value: language, level: l.level })}
                disabled={save.isPending}
                data-testid={`unknown-answer-level-${l.level}`}
              >
                {l.label}
              </Button>
            ))}
          {language && (
            <Button variant="ghost" onClick={() => setSaid("no")} data-testid="unknown-answer-no">
              Not now
            </Button>
          )}
          {!licence && !language && (
            <>
              {/* Closing the drawer first, so the Profile page is not hidden behind it. */}
              <Dialog.Close asChild>
                <Link
                  to="/profile"
                  className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-line bg-card px-4 text-[0.9375rem] font-medium hover:bg-sunken"
                  data-testid="unknown-answer-profile"
                >
                  <Icon name="user" size={16} />
                  Answer in Profile
                </Link>
              </Dialog.Close>
              <Button variant="ghost" onClick={() => setSaid("no")} data-testid="unknown-answer-no">
                Not now
              </Button>
            </>
          )}
        </div>
      )}
      <ErrorBox error={save.error} />
    </div>
  );
}
