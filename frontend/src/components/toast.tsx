/**
 * Toasts: short confirmations ("Saved") that disappear on their own. `useToast()` returns
 * `toast(message)`. The list is a polite live region so screen readers announce it. Toasts have no
 * buttons and ignore the pointer, so they never block the page or close an open drawer.
 * Errors do not belong here: they stay next to what failed (see ErrorBox).
 * Not on the onboarding (/welcome): it fills the screen with its own Back/Next bar at the bottom, and a toast
 * about the page before it ("Welcome Ana", "Confirmed 16 facts") sat over those buttons on a phone.
 */
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { Icon } from "./Icon";

const TOAST_MS = 4000;
const MAX_TOASTS = 3;

const ToastContext = createContext<((message: string) => void) | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<{ id: number; message: string }[]>([]);
  const nextId = useRef(0);
  const onboarding = useLocation().pathname.startsWith("/welcome");

  const toast = useCallback((message: string) => {
    const id = nextId.current++;
    // Keep the newest three: a burst of actions (confirming facts one by one) must not stack a column of
    // toasts over the page.
    setToasts((list) => [...list, { id, message }].slice(-MAX_TOASTS));
    window.setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), TOAST_MS);
  }, []);

  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-20 z-[60] sm:bottom-6 flex flex-col items-center gap-2 px-4">
        {!onboarding && toasts.map((t) => (
          <p key={t.id} data-testid="toast" className="anim-rise flex items-center gap-2 rounded-lg bg-ink px-4 py-2.5 text-sm font-medium text-bg shadow-lg">
            <Icon name="circleCheck" size={18} />
            {t.message}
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
