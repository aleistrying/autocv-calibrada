/**
 * Radar sort and filters, without native <select> boxes (in dark mode those render as grey OS widgets).
 * - SortControl: a segmented control (Best fit · Newest · Salary).
 * - FiltersButton: opens a small popover with one row of choice chips per filter; a choice applies at once.
 * - ActiveFilters: every applied filter stays visible under the header as a removable chip, plus "Clear all".
 *
 * Accessibility: each set of options is a radiogroup (role="radio" + aria-checked) with a roving tab stop, so
 * Tab enters the group once and the arrow keys move and select, the same as native radio buttons. The popover
 * is a non-modal dialog: Escape or a click outside closes it and focus returns to the Filters button.
 */
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import type { FeedParams } from "../api/types";
import { Icon } from "./Icon";
import { Button, inputClass } from "./ui";

type Option<V> = { value: V; label: string };

// The filter values map 1:1 to the /v1/jobs/feed query parameters; `undefined` means "any".
export const SORTS: Option<NonNullable<FeedParams["sort"]>>[] = [
  { value: "fit", label: "Best fit" },
  { value: "date", label: "Newest" },
  { value: "salary", label: "Salary" },
];
const WORK_MODES: Option<string | undefined>[] = [
  { value: undefined, label: "Any" },
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "onsite", label: "On-site" },
];
const EDUCATION: Option<string | undefined>[] = [
  { value: undefined, label: "Any" },
  { value: "none", label: "None required" },
  { value: "diploma", label: "Diploma" },
  { value: "bachelor", label: "Bachelor" },
  { value: "master", label: "Master" },
];
const POSTED: Option<number | undefined>[] = [
  { value: undefined, label: "Default" },
  { value: 7, label: "7 days" },
  { value: 14, label: "14 days" },
  { value: 30, label: "30 days" },
];

/** How many filters are applied (sort is not a filter). */
export const activeCount = (p: FeedParams) =>
  [p.city, p.work_mode, p.education, p.posted_within_days, p.include_blocked].filter(Boolean).length;

/** Arrow keys / Home / End move the selection inside a radiogroup, like native radios. */
function onRadioKeys<V>(e: KeyboardEvent<HTMLElement>, options: Option<V>[], current: V, pick: (v: V) => void) {
  const i = Math.max(0, options.findIndex((o) => o.value === current));
  const next = { ArrowRight: i + 1, ArrowDown: i + 1, ArrowLeft: i - 1, ArrowUp: i - 1, Home: 0, End: options.length - 1 }[e.key];
  if (next === undefined) return;
  e.preventDefault();
  const j = (next + options.length) % options.length;
  pick(options[j].value);
  // Focus follows the selection (the roving tab stop moves with it).
  const radios = e.currentTarget.querySelectorAll<HTMLElement>('[role="radio"]');
  radios[j]?.focus();
}

/** Segmented control for the sort order. The selected segment is raised (card colour + shadow + bold). */
export function SortControl({ value, onChange }: { value: FeedParams["sort"]; onChange: (v: NonNullable<FeedParams["sort"]>) => void }) {
  const current = value ?? "fit";
  return (
    <div
      role="radiogroup"
      aria-label="Sort by"
      className="inline-flex rounded-lg border border-line bg-sunken p-0.5"
      onKeyDown={(e) => onRadioKeys(e, SORTS, current, onChange)}
      data-testid="sort-control"
    >
      {SORTS.map((o) => {
        const on = o.value === current;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={on}
            tabIndex={on ? 0 : -1}
            onClick={() => onChange(o.value)}
            className={`min-h-9 whitespace-nowrap rounded-md px-2.5 text-sm transition-colors sm:px-3 duration-[var(--dur-1)] ${
              on ? "bg-card font-semibold text-ink shadow-card" : "font-medium text-ink-muted hover:text-ink"
            }`}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

/** A row of choice chips (one radiogroup). The selected chip is solid ink with a check, the rest outlined. */
function ChoiceChips<V>({ label, options, value, onChange }: { label: string; options: Option<V>[]; value: V; onChange: (v: V) => void }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1.5">
      <span id={id} className="text-sm font-semibold">
        {label}
      </span>
      <div role="radiogroup" aria-labelledby={id} className="flex flex-wrap gap-1.5" onKeyDown={(e) => onRadioKeys(e, options, value, onChange)}>
        {options.map((o) => {
          const on = o.value === value;
          return (
            <button
              key={o.label}
              type="button"
              role="radio"
              aria-checked={on}
              tabIndex={on ? 0 : -1}
              onClick={() => onChange(o.value)}
              className={`inline-flex min-h-9 items-center gap-1 rounded-full border px-3 text-sm transition-colors duration-[var(--dur-1)] ${
                on ? "border-ink bg-ink font-semibold text-bg" : "border-line-strong bg-card font-medium text-ink hover:bg-sunken"
              }`}
            >
              {on && <Icon name="check" size={14} />}
              {o.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/** On/off switch (role="switch"), used for "Show blocked". */
function Switch({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className="flex min-h-10 items-center justify-between gap-3 text-sm font-semibold"
    >
      {label}
      <span className={`relative inline-flex h-6 w-10 shrink-0 rounded-full transition-colors duration-[var(--dur-2)] ${checked ? "bg-ink" : "bg-line-strong"}`}>
        <span
          className={`absolute top-0.5 h-5 w-5 rounded-full bg-card shadow transition-[left] duration-[var(--dur-2)] ${checked ? "left-[1.125rem]" : "left-0.5"}`}
        />
      </span>
    </button>
  );
}

/**
 * The Filters button and its popover. The panel is only mounted while open, so the city field starts from the
 * applied value each time. Typing applies after a short pause (300 ms) instead of one request per key.
 */
export function FiltersButton({ params, set, onClear }: { params: FeedParams; set: (patch: Partial<FeedParams>) => void; onClear: () => void }) {
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const count = activeCount(params);

  const close = (refocus = true) => {
    setOpen(false);
    if (refocus) wrap.current?.querySelector<HTMLElement>('[data-testid="filters-toggle"]')?.focus();
  };

  // A pointer press outside the button + panel closes it (without stealing focus from where the user clicked).
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [open]);

  return (
    <div ref={wrap} className="sm:relative">
      <Button
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-controls="feed-filters"
        aria-haspopup="dialog"
        data-testid="filters-toggle"
        className={open ? "bg-sunken" : ""}
      >
        <Icon name="sliders" size={16} />
        Filters
        {count > 0 && (
          <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-acc px-1 text-xs font-bold text-acc-ink" aria-label={`${count} applied`}>
            {count}
          </span>
        )}
      </Button>
      {open && <FiltersPanel params={params} set={set} onClear={onClear} onClose={close} />}
    </div>
  );
}

function FiltersPanel({
  params,
  set,
  onClear,
  onClose,
}: {
  params: FeedParams;
  set: (patch: Partial<FeedParams>) => void;
  onClear: () => void;
  onClose: (refocus?: boolean) => void;
}) {
  const [city, setCity] = useState(params.city ?? "");
  const panel = useRef<HTMLDivElement>(null);

  const applyCity = (value: string) => set({ city: value.trim() || undefined });
  const pending = city.trim() !== (params.city ?? "");

  // Debounced city: apply 300 ms after the last key.
  useEffect(() => {
    if (!pending) return;
    const t = setTimeout(() => set({ city: city.trim() || undefined }), 300);
    return () => clearTimeout(t);
  }, [city, pending, set]);

  // Closing the panel (Done, Escape, a click outside) within those 300 ms must not lose what was typed:
  // the latest value is kept in a ref and applied when the panel unmounts.
  const latest = useRef({ city, pending, set });
  useEffect(() => {
    latest.current = { city, pending, set };
  });
  useEffect(
    () => () => {
      const l = latest.current;
      if (l.pending) l.set({ city: l.city.trim() || undefined });
    },
    [],
  );

  // Focus the first field when the panel opens, so keyboard users land inside it.
  useEffect(() => {
    panel.current?.querySelector<HTMLElement>("input, button")?.focus();
  }, []);

  return (
    <div
      ref={panel}
      id="feed-filters"
      role="dialog"
      aria-label="Filters"
      // Phones: full width under the header row. Larger screens: anchored under the button, right-aligned.
      className="anim-rise absolute inset-x-4 z-30 mt-2 flex flex-col gap-4 rounded-xl border border-line bg-card p-4 shadow-xl sm:inset-x-auto sm:right-0 sm:w-[24rem]"
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          onClose();
        }
      }}
      data-testid="filters-panel"
    >
      <label className="flex flex-col gap-1.5 text-sm">
        <span className="font-semibold">City</span>
        <span className="relative">
          <Icon name="mapPin" size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-muted" />
          <input
            className={`${inputClass} w-full pl-9`}
            value={city}
            onChange={(e) => setCity(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && applyCity(city)} // Enter applies at once
            placeholder="Any city"
          />
        </span>
      </label>
      <ChoiceChips label="Work mode" options={WORK_MODES} value={params.work_mode} onChange={(v) => set({ work_mode: v })} />
      <ChoiceChips label="Education" options={EDUCATION} value={params.education} onChange={(v) => set({ education: v })} />
      <ChoiceChips label="Posted within" options={POSTED} value={params.posted_within_days} onChange={(v) => set({ posted_within_days: v })} />
      <Switch label="Show blocked" checked={!!params.include_blocked} onChange={(v) => set({ include_blocked: v || undefined })} />
      <div className="flex items-center justify-between border-t border-line pt-3">
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            setCity("");
            onClear();
          }}
          disabled={activeCount(params) === 0 && !city}
        >
          Clear all
        </Button>
        <Button size="sm" onClick={() => onClose()} data-testid="filters-done">
          Done
        </Button>
      </div>
    </div>
  );
}

/** Applied filters as removable chips, shown under the header whether or not the popover is open. */
export function ActiveFilters({ params, set, onClear }: { params: FeedParams; set: (patch: Partial<FeedParams>) => void; onClear: () => void }) {
  const label = <V,>(opts: Option<V>[], v: V) => opts.find((o) => o.value === v)?.label ?? String(v);
  const chips: { key: string; text: string; remove: Partial<FeedParams> }[] = [];
  if (params.city) chips.push({ key: "city", text: params.city, remove: { city: undefined } });
  if (params.work_mode) chips.push({ key: "work_mode", text: label(WORK_MODES, params.work_mode), remove: { work_mode: undefined } });
  if (params.education) chips.push({ key: "education", text: label(EDUCATION, params.education), remove: { education: undefined } });
  if (params.posted_within_days)
    chips.push({ key: "posted", text: `Last ${params.posted_within_days} days`, remove: { posted_within_days: undefined } });
  if (params.include_blocked) chips.push({ key: "blocked", text: "Blocked shown", remove: { include_blocked: undefined } });
  if (chips.length === 0) return null;
  return (
    <div className="anim-rise mb-4 flex flex-wrap items-center gap-2" aria-label="Applied filters" role="group" data-testid="active-filters">
      {chips.map((c) => (
        <button
          key={c.key}
          type="button"
          onClick={() => set(c.remove)}
          className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-line-strong bg-card pl-3 pr-2 text-sm font-medium hover:bg-sunken"
          aria-label={`Remove filter: ${c.text}`}
          data-testid="active-filter"
          data-filter={c.key}
        >
          {c.text}
          <Icon name="x" size={14} className="text-ink-muted" />
        </button>
      ))}
      <button
        type="button"
        onClick={onClear}
        className="inline-flex min-h-8 items-center rounded-lg px-2 text-sm font-semibold underline underline-offset-4 hover:bg-sunken"
        data-testid="filters-clear-all"
      >
        Clear all
      </button>
    </div>
  );
}
