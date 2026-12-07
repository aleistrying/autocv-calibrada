/**
 * Dev mode (DEV_MODE on the server, `dev_mode` in GET /v1/auth/config). When it is off the API does not
 * even send the developer data (per-scorer numbers, raw posting text) and the Lab endpoints answer 404, so
 * these pieces only decide what to draw:
 * - useDevMode(): true when the server runs in dev mode. Shares the "auth-config" query with the Login page.
 * - DevBadge: the small "Dev" tag on anything only developers see.
 * - DevPanel: a dashed, tinted, collapsed box for developer data, so it never reads as product content.
 */
import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { api } from "../api/client";
import { Icon } from "./Icon";

export function useDevMode(): { devMode: boolean; known: boolean } {
  const config = useQuery({ queryKey: ["auth-config"], queryFn: api.authConfig, staleTime: Infinity });
  return { devMode: config.data?.dev_mode === true, known: config.isSuccess || config.isError };
}

export function DevBadge({ className = "" }: { className?: string }) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border border-dashed border-line-strong px-1.5 py-0.5 font-mono text-[0.75rem] font-semibold leading-none text-ink-muted ${className}`}
      data-testid="dev-badge"
    >
      <Icon name="terminal" size={12} />
      Dev
    </span>
  );
}

/** Collapsed by default, like the Disclosure in ui.tsx; the body is only rendered while open. */
export function DevPanel({ title, children, testId }: { title: string; children: ReactNode; testId?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="group rounded-lg border border-dashed border-line-strong bg-sunken"
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
      data-testid={testId}
    >
      <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 px-3 text-sm font-semibold">
        <Icon name="chevronRight" size={16} className="transition-transform duration-[var(--dur-2)] group-open:rotate-90" />
        {title}
        <DevBadge className="ml-auto" />
      </summary>
      {open && <div className="px-3 pb-3 text-sm">{children}</div>}
    </details>
  );
}
