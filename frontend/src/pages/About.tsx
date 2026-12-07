/**
 * About page (/about): what AutoCV does, how matching works, privacy, the team and the course. Public, so the
 * login footer can link to it; signed-in users reach it from the header's help menu. Short and scannable: three
 * steps, three matching rows, two privacy rows, five names. Copy lives in pages/about/copy.ts.
 */
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth";
import { Icon, type IconName } from "../components/Icon";
import { Logo } from "../components/Layout";
import { Pill } from "../components/ui";
import { ABOUT, MATCHING, PRIVACY, STEPS, TEAM } from "./about/copy";

export function About() {
  const { user } = useAuth();
  return (
    <div className="min-h-screen">
      <header className="border-b border-line bg-card">
        <div className="mx-auto flex h-14 max-w-4xl items-center justify-between gap-3 px-4">
          <Link to={user ? "/" : "/login"} aria-label="AutoCV home" className="rounded-lg">
            <Logo />
          </Link>
          <Link
            to={user ? "/" : "/login"}
            className="inline-flex min-h-11 items-center gap-1.5 rounded-lg px-3 font-medium hover:bg-sunken"
            data-testid="about-back"
          >
            <Icon name="chevronRight" size={16} className="rotate-180" />
            {user ? ABOUT.backToApp : ABOUT.backToSignIn}
          </Link>
        </div>
      </header>

      <main id="main" className="anim-rise mx-auto flex max-w-4xl flex-col gap-10 px-4 py-8 sm:py-10" data-testid="about">
        <div className="flex flex-col gap-2">
          <h1 className="text-[2rem] font-bold leading-tight tracking-tight">{ABOUT.title}</h1>
          <p className="max-w-2xl text-[1.0625rem] text-ink-muted">{ABOUT.lead}</p>
        </div>

        <Section title={ABOUT.stepsTitle}>
          <ol className="grid gap-3 sm:grid-cols-3">
            {STEPS.map((s, i) => (
              <li key={s.title} className="flex flex-col gap-2 rounded-xl border border-line bg-card p-4 shadow-card">
                <span className="flex items-center gap-2">
                  <span className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-acc text-acc-ink">
                    <Icon name={s.icon} size={18} />
                  </span>
                  <span className="text-sm font-semibold text-ink-muted">Step {i + 1}</span>
                </span>
                <span className="text-[1.0625rem] font-semibold">{s.title}</span>
                <span className="text-ink-muted">{s.text}</span>
              </li>
            ))}
          </ol>
        </Section>

        <Section title={ABOUT.matchingTitle}>
          <Rows
            items={MATCHING.map((m) => ({
              ...m,
              extra: m.beta ? (
                <Pill tone="neutral" icon="flask">
                  {ABOUT.beta}
                </Pill>
              ) : undefined,
            }))}
          />
        </Section>

        <Section title={ABOUT.privacyTitle}>
          <Rows items={PRIVACY} />
        </Section>

        <Section title={ABOUT.teamTitle}>
          <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3" data-testid="about-team">
            {TEAM.map((t) => (
              <li key={t.name} className="flex items-center gap-3 rounded-lg border border-line bg-card p-3">
                <span
                  className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-sunken font-semibold"
                  aria-hidden="true"
                >
                  {t.name.charAt(0)}
                </span>
                <span className="flex min-w-0 flex-col">
                  <span className="font-semibold">{t.name}</span>
                  <span className="text-sm text-ink-muted">{t.role}</span>
                </span>
              </li>
            ))}
          </ul>
        </Section>

        <footer className="flex flex-col gap-1 border-t border-line pt-5 text-sm text-ink-muted">
          <p className="flex items-center gap-2">
            <Icon name="graduationCap" size={16} />
            {ABOUT.course}
          </p>
          <p className="flex items-center gap-2">
            <Icon name="shield" size={16} />
            {ABOUT.demoNote}
          </p>
        </footer>
      </main>
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3" aria-label={title}>
      <h2 className="text-xl font-semibold tracking-tight">{title}</h2>
      {children}
    </section>
  );
}

function Rows({ items }: { items: { icon: IconName; title: string; text: string; extra?: ReactNode }[] }) {
  return (
    <ul className="flex flex-col divide-y divide-line rounded-xl border border-line bg-card shadow-card">
      {items.map((r) => (
        <li key={r.title} className="flex items-start gap-3 p-4">
          <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-sunken">
            <Icon name={r.icon} size={18} />
          </span>
          <span className="flex min-w-0 flex-col gap-0.5">
            <span className="flex flex-wrap items-center gap-2 font-semibold">
              <span>{r.title}</span>
              {r.extra}
            </span>
            <span className="text-ink-muted">{r.text}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}
