/**
 * Tiny UI primitives styled with Tailwind + design tokens. Use <Button variant="primary"> at most
 * once per screen (the marigold action); everything else is "secondary" or "ghost".
 */
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { ApiError } from "../api/client";

type Variant = "primary" | "secondary" | "ghost" | "danger";

const variants: Record<Variant, string> = {
  primary: "bg-accent text-ink font-semibold hover:brightness-95",
  secondary: "bg-surface text-ink border border-line hover:bg-bg",
  ghost: "bg-transparent text-ink hover:bg-line/50",
  danger: "bg-surface text-danger border border-danger/40 hover:bg-danger/5",
};

export function Button({
  variant = "secondary",
  className = "",
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      className={`inline-flex min-h-10 items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm disabled:opacity-50 ${variants[variant]} ${className}`}
      {...rest}
    />
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-xl border border-line bg-surface p-4 ${className}`}>{children}</div>;
}

export function PageTitle({ title, subtitle }: { title: string; subtitle?: ReactNode }) {
  return (
    <header className="mb-4">
      <h1 className="text-2xl font-semibold">{title}</h1>
      {subtitle && <p className="mt-1 text-sm text-ink-muted">{subtitle}</p>}
    </header>
  );
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <p role="status" className="py-4 text-ink-muted">
      {label}
    </p>
  );
}

/** Shows an API error with its trace id (to match the server log) and, if given, a retry button. */
export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (!error) return null;
  const msg = error instanceof Error ? error.message : String(error);
  const trace = error instanceof ApiError ? error.traceId : undefined;
  return (
    <div role="alert" className="my-2 rounded-lg border border-danger/40 bg-danger/5 p-3 text-sm text-danger">
      <span aria-hidden>⚠ </span>
      {msg}
      {trace && <span className="ml-2 text-xs opacity-70">(trace {trace})</span>}
      {onRetry && (
        <Button className="mt-2 flex" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      <span className="font-semibold">{label}</span>
      {children}
      {hint && <span className="text-xs text-ink-muted">{hint}</span>}
    </label>
  );
}

export const inputClass = "min-h-10 rounded-lg border border-line bg-surface px-3 py-2 text-base text-ink";
