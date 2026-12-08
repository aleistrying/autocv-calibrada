import { useRef } from "react";

/**
 * Wraps an async action so it runs once at a time: a call made while the previous one is still in flight is
 * ignored. A mutation's `isPending` disables its button only after React re-renders, so the second click of a fast
 * double-click still lands (QA review 2026-12-07: "Yes, I hold it" saved "PMP, PMP"; Approve gave a 409). The ref
 * here is set in the click handler itself, before any re-render. Errors stay on the mutation (`mutation.error`).
 */
export function useSingleFlight<A extends unknown[]>(action: (...args: A) => Promise<unknown>) {
  const inFlight = useRef(false);
  return (...args: A) => {
    if (inFlight.current) return;
    inFlight.current = true;
    action(...args)
      .catch(() => undefined)
      .finally(() => {
        inFlight.current = false;
      });
  };
}
