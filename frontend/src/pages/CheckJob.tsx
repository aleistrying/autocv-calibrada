/**
 * Check a job: paste any job description and get a private score. The posting is stored with
 * scope=private for this user only; it never enters the shared catalog or other users' feeds.
 */
import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "../api/client";
import { Icon } from "../components/Icon";
import { JobCard } from "../components/JobCard";
import { Button, Card, ErrorBox, Field, Loading, PageTitle, inputClass } from "../components/ui";

const MIN_CHARS = 50;
const MAX_CHARS = 20_000;

export function CheckJob() {
  const [text, setText] = useState("");
  const [title, setTitle] = useState("");
  const [company, setCompany] = useState("");
  const analyze = useMutation({ mutationFn: () => api.analyze(text, title, company) });
  const resultRef = useRef<HTMLElement>(null);
  // On a phone the result lands below the fold, so a first-time user saw nothing happen: bring it into view.
  useEffect(() => {
    if (!analyze.data) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    resultRef.current?.scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" });
  }, [analyze.data]);

  const missing = Math.max(0, MIN_CHARS - text.trim().length);
  const count = `${text.length.toLocaleString("en-CA")} / ${MAX_CHARS.toLocaleString("en-CA")} characters`;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    analyze.mutate();
  };

  return (
    <>
      <PageTitle title="Check a job" subtitle="Paste a posting. It stays private." />
      <Card>
        <form onSubmit={submit} className="flex flex-col gap-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Job title (optional)">
              <input className={inputClass} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} />
            </Field>
            <Field label="Company (optional)">
              <input className={inputClass} value={company} onChange={(e) => setCompany(e.target.value)} maxLength={300} />
            </Field>
          </div>
          <Field label="Job description" hint={missing ? `${count} · ${missing} more needed` : count}>
            <textarea
              className={inputClass}
              rows={8}
              value={text}
              maxLength={MAX_CHARS}
              placeholder="Paste the full job posting here"
              onChange={(e) => setText(e.target.value)}
            />
          </Field>
          <Button variant="primary" size="lg" type="submit" disabled={missing > 0 || analyze.isPending} className="self-start">
            <Icon name="search" size={18} />
            {analyze.isPending ? "Scoring…" : "Score this job"}
          </Button>
        </form>
        <ErrorBox error={analyze.error} onRetry={() => analyze.mutate()} />
      </Card>
      {analyze.isPending && <Loading label="Reading the posting and checking requirements…" />}
      {analyze.data && (
        <section ref={resultRef} className="mt-4 scroll-mt-20" aria-labelledby="result-heading">
          <h2 id="result-heading" className="mb-1 text-lg font-semibold">
            Result
          </h2>
          <p className="mb-2 flex items-center gap-2 text-sm text-ink-muted">
            <Icon name="lock" size={16} />
            <span>
              <span className="font-semibold text-ink">Private, source not verified.</span> Open the card for details.
            </span>
          </p>
          <ul>
            <JobCard item={{ posting: analyze.data.posting, match: analyze.data.match, application_status: null }} />
          </ul>
        </section>
      )}
    </>
  );
}
