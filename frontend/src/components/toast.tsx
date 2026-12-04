/**
 * Toasts: short confirmations ("Saved") that disappear on their own. `useToast()` returns
 * `toast(message)`. The list is a polite live region so screen readers announce it. Toasts have no
 * buttons and ignore the pointer, so they never block the page or close an open drawer.
 * Errors do not belong here: they stay next to what failed (see ErrorBox).
 */
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";

const TOAST_MS = 4000;

const ToastContext = createContext<((message: string) => void) | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<{ id: number; message: string }[]>([]);
  const nextId = useRef(0);

  const toast = useCallback((message: string) => {
    const id = nextId.current++;
    setToasts((list) => [...list, { id, message }]);
    window.setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), TOAST_MS);
  }, []);

  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-4 z-[60] flex flex-col items-center gap-2 px-4">
        {toasts.map((t) => (
          <p key={t.id} data-testid="toast" className="rounded-lg bg-ink px-4 py-2 text-sm text-surface shadow-lg">
            <span aria-hidden>✓ </span>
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
