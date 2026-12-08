/**
 * Removing a fact waits a few seconds before it reaches the server, so the toast's "Undo" can cancel it.
 * Until then the fact is hidden on the page. The timer and the hidden ids live here, outside any component, so
 * leaving the Profile in those seconds still removes the fact. Closing the tab before the timer fires keeps
 * the fact: the safe direction.
 */
import { useSyncExternalStore } from "react";

export const UNDO_MS = 6000;

let hidden = new Set<number>();
const listeners = new Set<() => void>();
const timers = new Map<number, number>();

function emit(next: Set<number>) {
  hidden = next;
  listeners.forEach((l) => l());
}

/** Hide the fact now; run `commit` (the real delete) after UNDO_MS unless undo() is called first. */
export function scheduleRemoval(id: number, commit: () => Promise<unknown>) {
  emit(new Set(hidden).add(id));
  timers.set(
    id,
    window.setTimeout(() => {
      timers.delete(id);
      // The fact stays hidden until the refetch after the delete drops it; if the delete fails, it shows again.
      void commit().catch(() => undefined).finally(() => {
        const next = new Set(hidden);
        next.delete(id);
        emit(next);
      });
    }, UNDO_MS),
  );
}

export function undoRemoval(id: number) {
  window.clearTimeout(timers.get(id));
  timers.delete(id);
  const next = new Set(hidden);
  next.delete(id);
  emit(next);
}

export function useHiddenFacts(): Set<number> {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => hidden,
  );
}
