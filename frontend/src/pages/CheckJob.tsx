/**
 * Check a job: paste any job description and get a private score. The posting is stored with
 * scope=private for this user only; it never enters the shared catalog or other users' feeds.
 */
import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api/client";
import { MatchDetails } from "../components/MatchDetails";
import { Button, Card, ErrorBox, Field, PageTitle, inputClass } from "../components/ui";

export function CheckJob() {
  const [text, setText] = useState("");
  const [title, setTitle] = useState("");
  const [company, setCompany] = useState("");
  const analyze = useMutation({ mutationFn: () => api.analyze(text, title, company) });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    analyze.mutate();
  };

  return (
    <>
      <PageTitle title="Check a job" subtitle="Your pasted job stays private: it never enters the shared catalog." />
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
          <Field label="Job description" hint={`${text.length} / 20,000 characters (at least 50)`}>
            <textarea className={inputClass} rows={10} value={text} maxLength={20000} onChange={(e) => setText(e.target.value)} />
          </Field>
          <Button variant="primary" type="submit" disabled={text.trim().length < 50 || analyze.isPending}>
            {analyze.isPending ? "Scoring…" : "Score this job"}
          </Button>
        </form>
        <ErrorBox error={analyze.error} />
      </Card>
      {analyze.data && (
        <Card className="mt-4">
          <h2 className="mb-2 text-lg font-semibold">
            {analyze.data.posting.title} · {analyze.data.posting.company}
          </h2>
          <MatchDetails match={analyze.data.match} />
        </Card>
      )}
    </>
  );
}
