/**
 * Tiny UI primitives styled with Tailwind + the theme tokens (src/index.css). Use <Button
 * variant="primary"> at most once per screen (the marigold action); everything else is "secondary",
 * "ghost" or "danger". <Pill> is the one badge shape: a tinted tag with an icon and a word.
 */
import { useState, type ButtonHTMLAttributes, type HTMLAttributes, type ReactNode } from "react";
import { ApiError } from "../api/client";
import { toneClass, type Tone } from "../design/tokens";
import { Icon, type IconName } from "./Icon";

type Variant = "primary" | "secondary" | "ghost" | "danger";

const variants: Record<Variant, string> = {
  primary: "bg-acc text-acc-ink font-semibold shadow-sm hover:brightness-95",
  secondary: "bg-card text-ink font-medium border border-line hover:bg-sunken",
  ghost: "bg-transparent text-ink font-medium hover:bg-sunken",
  danger: "bg-card text-bad font-medium border border-line hover:bg-bad-bg",
};

export function Button({
  variant = "secondary",
  size = "md",
  className = "",
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" | "lg" | "icon" }) {
  const sizes = {
    sm: "min-h-9 px-3 text-sm",
    md: "min-h-10 px-4 text-[0.9375rem]",
    lg: "min-h-12 px-5 text-base",
    icon: "h-10 w-10 p-0",
  };
  return (
    <button
      className={`inline-flex items-center justify-center gap-2 rounded-lg transition-[background-color,filter,transform] duration-[var(--dur-1)] active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-50 ${sizes[size]} ${variants[variant]} ${className}`}
      {...rest}
    />
  );
}

export function Card({ children, className = "", ...rest }: HTMLAttributes<HTMLDivElement> & { "data-testid"?: string }) {
  return (
    <div {...rest} className={`rounded-md border border-line bg-card p-4 shadow-card ${className}`}>
      {children}
    </div>
  );
}

/** A status tag: tinted background, toned text, an icon and a word (never colour alone). Square-cornered, not a pill. */
export function Pill({
  tone,
  icon,
  children,
  className = "",
  testId,
}: { tone: Tone; icon?: IconName; children: ReactNode; className?: string; testId?: string }) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded px-2 py-1 text-[0.8125rem] font-semibold leading-none ${toneClass[tone]} ${className}`}
      data-testid={testId}
    >
      {icon && <Icon name={icon} size={14} />}
      {children}
    </span>
  );
}

export function PageTitle({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-4 flex flex-wrap items-end justify-between gap-x-4 gap-y-2">
      <div className="min-w-0">
        <h1 className="text-[2rem] font-semibold leading-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-ink-muted">{subtitle}</p>}
      </div>
      {actions}
    </header>
  );
}

/** Section heading with an optional count, used inside cards. */
/** `tile` (optional) puts the icon on a small tinted tile, e.g. "bg-... text-..." classes; without it the icon is muted. */
export function SectionTitle({ id, icon, tile, children }: { id?: string; icon?: IconName; tile?: string; children: ReactNode }) {
  return (
    <h2 id={id} className="mb-2 flex items-center gap-2 text-lg font-semibold">
      {icon && tile && (
        <span className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${tile}`}>
          <Icon name={icon} size={18} />
        </span>
      )}
      {icon && !tile && <Icon name={icon} size={18} className="text-ink-muted" />}
      {children}
    </h2>
  );
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <p role="status" className="flex items-center gap-2 py-4 text-ink-muted">
      <Icon name="loader" size={18} className="animate-spin" />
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
    <div role="alert" className="my-2 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg bg-bad-bg p-3 text-sm text-bad">
      <Icon name="alert" size={18} />
      <span className="min-w-0 flex-1">
        {msg}
        {trace && <span className="ml-2 text-xs">(trace {trace})</span>}
      </span>
      {onRetry && (
        <Button size="sm" onClick={onRetry}>
          <Icon name="refresh" size={16} />
          Try again
        </Button>
      )}
    </div>
  );
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="flex min-w-0 flex-col gap-1 text-sm">
      <span className="font-semibold">{label}</span>
      {children}
      {hint && <span className="text-xs text-ink-muted">{hint}</span>}
    </label>
  );
}

export const inputClass =
  "min-h-10 min-w-0 rounded-lg border border-line-strong bg-card px-3 py-2 text-base text-ink placeholder:text-ink-muted";

/** One level of progressive disclosure. The body is only rendered while open, so closed content costs nothing. */
export function Disclosure({ title, children, className = "" }: { title: ReactNode; children: ReactNode; className?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className={`group rounded-lg border border-line bg-card ${className}`}
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 px-3 font-semibold">
        <Icon name="chevronRight" size={16} className="transition-transform duration-[var(--dur-2)] group-open:rotate-90" />
        {title}
      </summary>
      {open && <div className="px-3 pb-3">{children}</div>}
    </details>
  );
}
