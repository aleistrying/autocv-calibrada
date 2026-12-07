/**
 * Kind picker: a button that opens a small list of the seven fact kinds, each with its icon.
 * It replaces a native <select>, whose popup is drawn by the OS and ignores the dark theme.
 *
 * Accessibility follows the WAI-ARIA "select-only combobox" pattern, kept small:
 * - the button says the current choice ("Kind: Skill") and has aria-haspopup / aria-expanded;
 * - opening moves focus to the listbox; arrows, Home/End move; Enter or Space picks; Escape or Tab
 *   closes and gives focus back to the button; a click outside closes it;
 * - the active option is announced through aria-activedescendant and has a visible ring.
 */
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { Icon } from "../../components/Icon";
import { KIND_META, KIND_ORDER, KindIcon, type FactKind } from "./kinds";

export function KindPicker({ value, onChange }: { value: FactKind; onChange: (k: FactKind) => void }) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(KIND_ORDER.indexOf(value));
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const root = useRef<HTMLDivElement>(null);
  const id = useId();

  useEffect(() => {
    if (!open) return;
    list.current?.focus();
    const outside = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);

  const show = () => {
    setActive(KIND_ORDER.indexOf(value));
    setOpen(true);
  };
  const close = (refocus = true) => {
    setOpen(false);
    if (refocus) button.current?.focus();
  };
  const pick = (i: number) => {
    onChange(KIND_ORDER[i]);
    close();
  };

  const onListKey = (e: KeyboardEvent) => {
    const last = KIND_ORDER.length - 1;
    const moves: Record<string, number> = {
      ArrowDown: Math.min(active + 1, last),
      ArrowUp: Math.max(active - 1, 0),
      Home: 0,
      End: last,
    };
    if (e.key in moves) {
      e.preventDefault();
      setActive(moves[e.key]);
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      pick(active);
    } else if (e.key === "Escape") {
      e.preventDefault();
      close();
    } else if (e.key === "Tab") {
      close(false);
    }
  };

  return (
    <div ref={root} className="relative">
      <button
        ref={button}
        type="button"
        className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-line-strong bg-card px-3 text-[0.9375rem] font-medium text-ink hover:bg-sunken"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? `${id}-list` : undefined}
        aria-label={`Kind: ${KIND_META[value].one}`}
        onClick={() => (open ? close() : show())}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            show();
          }
        }}
        data-testid="kind-picker"
      >
        <KindIcon kind={value} size={16} className="text-ink-muted" />
        {KIND_META[value].one}
        <Icon name="chevronDown" size={16} className="text-ink-muted" />
      </button>
      {open && (
        <ul
          ref={list}
          id={`${id}-list`}
          role="listbox"
          tabIndex={-1}
          aria-label="Kind"
          aria-activedescendant={`${id}-${active}`}
          onKeyDown={onListKey}
          className="anim-rise absolute left-0 z-30 mt-1 w-52 rounded-xl border border-line bg-card p-1 shadow-card outline-none"
        >
          {KIND_ORDER.map((k, i) => (
            <li
              key={k}
              id={`${id}-${i}`}
              role="option"
              aria-selected={k === value}
              onPointerEnter={() => setActive(i)}
              onClick={() => pick(i)}
              className={`flex min-h-10 cursor-pointer items-center gap-2 rounded-lg px-3 text-[0.9375rem] ${
                i === active ? "bg-sunken ring-2 ring-focus" : ""
              }`}
            >
              <KindIcon kind={k} size={16} className="text-ink-muted" />
              <span className="flex-1">{KIND_META[k].one}</span>
              {k === value && <Icon name="check" size={16} className="text-ok" />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
