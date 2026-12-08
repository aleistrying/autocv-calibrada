/**
 * Toasts: short confirmations ("Saved") that disappear on their own. `useToast()` returns
 * `toast(message, options?)`. The list is a polite live region so screen readers announce it. A plain toast
 * has no button and ignores the pointer, so it never blocks the page or closes an open drawer. A toast with an
 * `action` (only "Undo" today) shows that one button, takes the pointer on the button only, and stays for `ms`.
 * Errors do not belong here: they stay next to what failed (see ErrorBox).
 * Not on the onboarding (/welcome): it fills the screen with its own Back/Next bar at the bottom, and a toast
 * about the page before it ("Welcome Ana", "Confirmed 16 facts") sat over those buttons on a phone.
 */
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { Icon } from "./Icon";

const TOAST_MS = 4000;
/** At most two on screen: three stacked over the job drawer hid its buttons on a laptop. */
const MAX_TOASTS = 2;


export interface ToastOptions {
  action?: { label: string; onClick: () => void };
  ms?: number;
}
type Toast = { id: number; message: string } & ToastOptions;

const ToastContext = createContext<((message: string, options?: ToastOptions) => void) | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const nextId = useRef(0);
  const onboarding = useLocation().pathname.startsWith("/welcome");

  const dismiss = useCallback((id: number) => setToasts((list) => list.filter((t) => t.id !== id)), []);
  const toast = useCallback((message: string, options: ToastOptions = {}) => {
    const id = nextId.current++;
    // Keep the newest two: a burst of actions (confirming facts one by one) must not stack a column of
    // toasts over the page. An "Undo" toast outlives the plain ones: the oldest plain toast goes first.
    setToasts((list) => {
      const next = [...list, { id, message, ...options }];
      while (next.length > MAX_TOASTS) {
        const plain = next.findIndex((t) => !t.action);
        next.splice(plain === -1 ? 0 : plain, 1);
      }
      return next;
    });
    window.setTimeout(() => dismiss(id), options.ms ?? TOAST_MS);
  }, [dismiss]);

  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-20 z-[60] sm:bottom-6 flex flex-col items-center gap-2 px-4">
        {!onboarding && toasts.map((t) => (
          <p key={t.id} data-testid="toast" className="anim-rise flex items-center gap-2 rounded-lg bg-ink px-4 py-2.5 text-sm font-medium text-bg shadow-lg">
            <Icon name="circleCheck" size={18} />
            {t.message}
            {t.action && (
              <button
                type="button"
                className="pointer-events-auto -my-1 ml-2 min-h-8 rounded px-2 font-semibold text-bg underline underline-offset-4 hover:bg-bg/15"
                onClick={() => {
                  t.action!.onClick();
                  dismiss(t.id);
                }}
                data-testid="toast-action"
              >
                {t.action.label}
              </button>
            )}
          </p>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast must be used inside <ToastProvider>");
  return ctx;
}
